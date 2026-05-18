from __future__ import annotations

import argparse
import re
import sys
import time
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import TextIO

from rich.console import Console
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TaskProgressColumn,
    TextColumn,
    TimeRemainingColumn,
)
from rich.table import Column

from .api import AllDebridAPI, AllDebridError
from .config import Settings, load_settings
from .core import DownloadItem, classify_link, safe_destination
from .downloader import download_file
from .media_refresh import refresh_media_servers


Downloader = Callable[..., Path]
APIFactory = Callable[[Settings], AllDebridAPI]
MediaRenamer = Callable[[Path, Path, str], Path]
MediaRefresher = Callable[[Sequence[str], Settings], None]
Sleep = Callable[[float], None]
ProgressCallback = Callable[[int, int | None], None]

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".m4v", ".wmv"}
STAGING_DIRECTORY = ".alldebrid-staging"
MOVIE_PATTERN = re.compile(r"^(?P<name>.+?)\s*\((?P<year>\d{4})\)")


class FilenamePatternRenamer:
    def __call__(self, source: Path, target_dir: Path, media_type: str) -> Path:
        if media_type != "movie":
            raise ValueError(f"Unsupported media type: {media_type}")

        parsed = _parse_movie_filename(source.stem)
        if not parsed:
            raise RuntimeError(f"Could not parse movie title and year from {source.name}")

        title, year = parsed
        if not title:
            raise RuntimeError(f"Could not parse movie title and year from {source.name}")

        destination = safe_destination(target_dir, f"{title} ({year}){source.suffix}")
        source.replace(destination)
        return destination


class DownloadProgress:
    def __init__(self, stdout: TextIO) -> None:
        console = Console(file=stdout, force_terminal=True)
        self._progress = Progress(
            TextColumn(
                "{task.description}",
                table_column=Column(width=28, overflow="ellipsis", no_wrap=True),
            ),
            BarColumn(bar_width=None, table_column=Column(ratio=1)),
            TaskProgressColumn(),
            DownloadColumn(),
            TimeRemainingColumn(),
            console=console,
            transient=False,
        )

    def __enter__(self) -> DownloadProgress:
        self._progress.__enter__()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self._progress.__exit__(exc_type, exc, traceback)

    def callback_for(self, filename: str, total: int | None) -> ProgressCallback:
        task_id = self._progress.add_task(filename, total=total)

        def update(downloaded: int, reported_total: int | None) -> None:
            if reported_total is not None:
                self._progress.update(task_id, completed=downloaded, total=reported_total)
            else:
                self._progress.update(task_id, completed=downloaded)

        return update


def run(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    api_factory: APIFactory | None = None,
    downloader: Downloader = download_file,
    media_renamer: MediaRenamer | None = None,
    media_refresher: MediaRefresher = refresh_media_servers,
    sleep: Sleep = time.sleep,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    parser = _parser()
    args, unknown_args = parser.parse_known_args(argv)
    if unknown_args:
        print(f"unrecognized arguments: {' '.join(unknown_args)}", file=err)
        return 2

    try:
        classify_link(args.magnet)
    except ValueError:
        print("Input must be a magnet link.", file=err)
        return 2
    if not args.magnet.strip().startswith("magnet:"):
        print("Input must be a magnet link.", file=err)
        return 2

    try:
        active_settings = settings or load_settings()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=err)
        return 2

    download_dir = Path(args.download_dir).expanduser() if args.download_dir else active_settings.download_dir
    poll_interval = args.poll_interval if args.poll_interval is not None else active_settings.poll_interval_seconds
    timeout = args.timeout
    renamer = media_renamer if media_renamer is not None else FilenamePatternRenamer()
    api = api_factory(active_settings) if api_factory else AllDebridAPI(
        active_settings.api_key,
        timeout=active_settings.request_timeout_seconds,
    )

    try:
        uploaded = api.upload_magnet(args.magnet)
        print(f"Added magnet: {uploaded.name} (id: {uploaded.id})", file=out)
        if args.require_ready and uploaded.ready is False:
            raise AllDebridError(f"Magnet is not cached in AllDebrid: {uploaded.name}")

        status = _wait_until_ready(
            api,
            uploaded.id,
            poll_interval=poll_interval,
            timeout=timeout,
            sleep=sleep,
            clock=clock,
            stdout=out,
        )
        print(f"Ready: {status.name}", file=out)

        if not args.download:
            return 0

        files = api.magnet_files(uploaded.id)
        progress_context = nullcontext(None) if args.no_progress else DownloadProgress(out)
        with progress_context as progress:
            for file in files:
                item = _unlock_magnet_file(
                    api,
                    file,
                    poll_interval=poll_interval,
                    sleep=sleep,
                )
                media_type = _rename_media_type(download_dir, item.filename)
                target_dir = download_dir / STAGING_DIRECTORY if media_type else download_dir
                destination = downloader(
                    item.url,
                    target_dir,
                    item.filename,
                    timeout=active_settings.request_timeout_seconds,
                    progress=progress.callback_for(item.filename, item.size) if progress else None,
                    expected_size=item.size,
                )
                if media_type:
                    destination = renamer(destination, download_dir, media_type)
                print(f"Downloaded: {destination}", file=out)
        if args.refresh:
            media_refresher(args.refresh, active_settings, stdout=out)
        return 0
    except (AllDebridError, TimeoutError, OSError, RuntimeError) as exc:
        print(str(exc), file=err)
        return 1


def _unlock_magnet_file(
    api: AllDebridAPI,
    file,
    *,
    poll_interval: float,
    sleep: Sleep,
) -> DownloadItem:
    unlock = api.unlock_link(file.link)
    while unlock.delayed_id and not unlock.link:
        sleep(poll_interval)
        unlock = api.delayed_link(unlock.delayed_id)

    if not unlock.link:
        raise AllDebridError(f"AllDebrid did not return a download link for {file.name}.")

    return DownloadItem(
        unlock.link,
        file.name,
        unlock.filesize if unlock.filesize is not None else file.size,
    )


def _rename_media_type(download_dir: Path, filename: str) -> str | None:
    suffix = Path(filename).suffix
    if suffix.lower() not in VIDEO_EXTENSIONS:
        return None
    if download_dir.name == "Movies":
        return "movie"
    return None


def _clean_movie_title(title: str) -> str:
    return re.sub(r"\s+", " ", title.replace(".", " ")).strip()


def _parse_movie_filename(stem: str) -> tuple[str, str] | None:
    match = MOVIE_PATTERN.search(stem)
    if not match:
        return None

    name = match.group("name").strip()
    year = match.group("year")
    title = _strip_url_prefix(name)
    return _clean_movie_title(title), year


def _strip_url_prefix(name: str) -> str:
    parts = name.split("-")
    for index, part in enumerate(parts[1:], start=1):
        stripped = part.strip()
        if stripped and (stripped[0].isupper() or stripped[0].isdigit()):
            return "-".join(parts[index:])
    return parts[-1].strip()


def _wait_until_ready(
    api: AllDebridAPI,
    magnet_id: int,
    *,
    poll_interval: float,
    timeout: float | None,
    sleep: Sleep,
    clock: Callable[[], float],
    stdout: TextIO,
):
    started = clock()
    last_status: str | None = None

    while True:
        status = api.magnet_status(magnet_id)
        if status.status != last_status:
            print(f"Status: {status.status}", file=stdout)
            last_status = status.status
        if status.is_ready:
            return status
        if status.is_failed:
            raise AllDebridError(f"Magnet failed: {status.status}")
        if timeout is not None and clock() - started >= timeout:
            raise TimeoutError(f"Timed out waiting for magnet {magnet_id} after {timeout:g} seconds.")
        sleep(poll_interval)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Submit a magnet to AllDebrid and optionally download all ready files.")
    parser.add_argument("magnet", help="Magnet link to upload.")
    parser.add_argument("--download", action="store_true", help="Download all files after the magnet is ready.")
    parser.add_argument("--download-dir", help="Override the configured download directory.")
    parser.add_argument("--poll-interval", type=float, help="Seconds between magnet status checks.")
    parser.add_argument("--timeout", type=float, help="Maximum seconds to wait for the magnet to become ready.")
    parser.add_argument(
        "--require-ready",
        action="store_true",
        help="Exit immediately if AllDebrid reports the uploaded magnet is not already cached.",
    )
    parser.add_argument("--no-progress", action="store_true", help="Disable the download progress bar.")
    parser.add_argument(
        "--refresh",
        action="append",
        choices=("plex", "jellyfin"),
        default=[],
        help="Refresh a media server library after a successful download. May be passed more than once.",
    )
    return parser


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
