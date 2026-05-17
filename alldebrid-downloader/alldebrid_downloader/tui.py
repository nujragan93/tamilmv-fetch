from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Callable

from textual import on, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    Log,
    Static,
)

from .api import AllDebridAPI, AllDebridError, MagnetFile
from .config import Settings, load_settings
from .core import DownloadItem, classify_link
from .downloader import download_file


class JobState(StrEnum):
    QUEUED = "queued"
    UPLOADING = "uploading"
    PROCESSING = "processing"
    READY = "ready"
    DOWNLOADING = "downloading"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class Job:
    id: int
    source: str
    link_type: str
    state: JobState = JobState.QUEUED
    message: str = ""
    magnet_id: int | None = None
    files: list[MagnetFile] = field(default_factory=list)
    selected: set[int] = field(default_factory=set)


class AllDebridDownloaderApp(App[None]):
    CSS = """
    Screen {
        layout: vertical;
    }

    #entry {
        height: auto;
        padding: 1 2;
    }

    #link_input {
        width: 1fr;
    }

    #jobs {
        height: 12;
        margin: 0 2;
    }

    #files {
        height: auto;
        max-height: 12;
        margin: 1 2;
        border: round $surface;
        padding: 1;
    }

    #log {
        height: 1fr;
        margin: 0 2 1 2;
        border: round $surface;
    }

    Button {
        margin-left: 1;
    }
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("r", "retry_failed", "Retry failed"),
    ]

    def __init__(
        self,
        settings: Settings,
        *,
        api_factory: Callable[[Settings], AllDebridAPI] | None = None,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.api = api_factory(settings) if api_factory else AllDebridAPI(
            settings.api_key,
            timeout=settings.request_timeout_seconds,
        )
        self.jobs: list[Job] = []
        self._next_job_id = 1

    def compose(self) -> ComposeResult:
        yield Header()
        yield Vertical(
            Label(f"Download directory: {self.settings.download_dir}", id="destination"),
            Horizontal(
                Input(placeholder="Paste authorized magnet or direct link", id="link_input"),
                Button("Add", id="add_link", variant="primary"),
                Button("Download selected files", id="download_selected"),
                id="entry",
            ),
        )
        table = DataTable(id="jobs")
        table.add_columns("ID", "Type", "State", "Message")
        yield table
        yield Vertical(Label("Magnet files appear here after a job is ready."), id="files")
        yield Log(id="log")
        yield Footer()

    def on_mount(self) -> None:
        self.title = "AllDebrid Downloader"
        self._log("Ready. Paste an authorized magnet or direct link.")

    @on(Button.Pressed, "#add_link")
    def add_link(self) -> None:
        link_input = self.query_one("#link_input", Input)
        link = link_input.value.strip()
        if not link:
            return
        try:
            link_type = classify_link(link)
        except ValueError as exc:
            self._log(str(exc))
            return

        job = Job(id=self._next_job_id, source=link, link_type=link_type)
        self._next_job_id += 1
        self.jobs.append(job)
        link_input.value = ""
        self._refresh_jobs()
        self.process_job(job)

    @on(Button.Pressed, "#download_selected")
    def download_selected(self) -> None:
        ready_jobs = [job for job in self.jobs if job.state is JobState.READY and job.selected]
        if not ready_jobs:
            self._log("No selected files to download.")
            return
        for job in ready_jobs:
            self.download_selected_files(job)

    @on(Checkbox.Changed)
    def file_checkbox_changed(self, event: Checkbox.Changed) -> None:
        checkbox = event.checkbox
        job_id, index = checkbox.id.removeprefix("file_").split("_", 1)
        job = self._job_by_id(int(job_id))
        if not job:
            return
        file_index = int(index)
        if checkbox.value:
            job.selected.add(file_index)
        else:
            job.selected.discard(file_index)

    @work(thread=True)
    def process_job(self, job: Job) -> None:
        try:
            if job.link_type == "magnet":
                self._process_magnet(job)
            else:
                self._process_direct(job)
        except Exception as exc:
            job.state = JobState.FAILED
            job.message = str(exc)
            self.call_from_thread(self._log, f"Job {job.id} failed: {exc}")
            self.call_from_thread(self._refresh_jobs)

    def _process_magnet(self, job: Job) -> None:
        job.state = JobState.UPLOADING
        job.message = "Submitting magnet"
        self.call_from_thread(self._refresh_jobs)

        uploaded = self.api.upload_magnet(job.source)
        job.magnet_id = uploaded.id
        job.state = JobState.PROCESSING
        job.message = uploaded.name
        self.call_from_thread(self._refresh_jobs)

        while True:
            status = self.api.magnet_status(uploaded.id)
            job.message = f"{status.name}: {status.status}"
            self.call_from_thread(self._refresh_jobs)
            if status.is_ready:
                break
            if status.is_failed:
                raise AllDebridError(f"Magnet failed: {status.status}")
            time.sleep(self.settings.poll_interval_seconds)

        job.files = self.api.magnet_files(uploaded.id)
        job.selected = set(range(len(job.files)))
        job.state = JobState.READY
        job.message = f"{len(job.files)} file(s) ready"
        self.call_from_thread(self._refresh_jobs)
        self.call_from_thread(self._refresh_files, job)

    def _process_direct(self, job: Job) -> None:
        job.state = JobState.PROCESSING
        job.message = "Unlocking direct link"
        self.call_from_thread(self._refresh_jobs)

        unlock = self.api.unlock_link(job.source)
        while unlock.delayed_id and not unlock.link:
            job.message = f"Waiting for delayed link {unlock.delayed_id}"
            self.call_from_thread(self._refresh_jobs)
            time.sleep(self.settings.poll_interval_seconds)
            unlock = self.api.delayed_link(unlock.delayed_id)

        if not unlock.link:
            raise AllDebridError("AllDebrid did not return a download link.")

        item = DownloadItem(unlock.link, unlock.filename, unlock.filesize)
        job.state = JobState.DOWNLOADING
        job.message = item.filename
        self.call_from_thread(self._refresh_jobs)

        destination = download_file(
            item.url,
            self.settings.download_dir,
            item.filename,
            timeout=self.settings.request_timeout_seconds,
            expected_size=item.size,
            progress=lambda done, total: self._progress_from_thread(job, done, total),
        )
        job.state = JobState.COMPLETED
        job.message = str(destination)
        self.call_from_thread(self._refresh_jobs)
        self.call_from_thread(self._log, f"Job {job.id} downloaded to {destination}")

    @work(thread=True)
    def download_selected_files(self, job: Job) -> None:
        try:
            job.state = JobState.DOWNLOADING
            self.call_from_thread(self._refresh_jobs)
            selected_files = [job.files[index] for index in sorted(job.selected)]
            for file in selected_files:
                item = self._unlock_magnet_file(file, job)
                job.message = item.filename
                self.call_from_thread(self._refresh_jobs)
                destination = download_file(
                    item.url,
                    self.settings.download_dir,
                    item.filename,
                    timeout=self.settings.request_timeout_seconds,
                    expected_size=item.size,
                    progress=lambda done, total: self._progress_from_thread(job, done, total),
                )
                self.call_from_thread(self._log, f"Downloaded {destination}")
            job.state = JobState.COMPLETED
            job.message = f"{len(selected_files)} file(s) downloaded"
        except Exception as exc:
            job.state = JobState.FAILED
            job.message = str(exc)
            self.call_from_thread(self._log, f"Job {job.id} failed: {exc}")
        finally:
            self.call_from_thread(self._refresh_jobs)

    def _unlock_magnet_file(self, file: MagnetFile, job: Job) -> DownloadItem:
        unlock = self.api.unlock_link(file.link)
        while unlock.delayed_id and not unlock.link:
            job.message = f"Waiting for delayed link {unlock.delayed_id}"
            self.call_from_thread(self._refresh_jobs)
            time.sleep(self.settings.poll_interval_seconds)
            unlock = self.api.delayed_link(unlock.delayed_id)

        if not unlock.link:
            raise AllDebridError(f"AllDebrid did not return a download link for {file.name}.")

        return DownloadItem(
            unlock.link,
            file.name,
            unlock.filesize if unlock.filesize is not None else file.size,
        )

    def action_retry_failed(self) -> None:
        for job in self.jobs:
            if job.state is JobState.FAILED:
                job.state = JobState.QUEUED
                job.message = "Retrying"
                self.process_job(job)
        self._refresh_jobs()

    def _progress_from_thread(self, job: Job, done: int, total: int | None) -> None:
        if total:
            percent = done / total * 100
            job.message = f"{_format_bytes(done)} / {_format_bytes(total)} ({percent:.1f}%)"
        else:
            job.message = _format_bytes(done)
        self.call_from_thread(self._refresh_jobs)

    def _refresh_jobs(self) -> None:
        table = self.query_one("#jobs", DataTable)
        table.clear()
        for job in self.jobs:
            table.add_row(str(job.id), job.link_type, job.state.value, job.message)

    def _refresh_files(self, job: Job) -> None:
        files = self.query_one("#files", Vertical)
        files.remove_children()
        files.mount(Label(f"Job {job.id}: select files to download"))
        for index, file in enumerate(job.files):
            size = f" ({_format_bytes(file.size)})" if file.size else ""
            files.mount(
                Checkbox(
                    f"{file.path}{size}",
                    value=index in job.selected,
                    id=f"file_{job.id}_{index}",
                )
            )

    def _job_by_id(self, job_id: int) -> Job | None:
        return next((job for job in self.jobs if job.id == job_id), None)

    def _log(self, message: str) -> None:
        self.query_one("#log", Log).write_line(message)


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "unknown size"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def main() -> None:
    try:
        settings = load_settings()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    AllDebridDownloaderApp(settings).run()


if __name__ == "__main__":
    main()
