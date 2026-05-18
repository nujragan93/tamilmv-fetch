from pathlib import Path

import pytest

from alldebrid_downloader.downloader import download_file


class FakeStreamResponse:
    def __init__(self, headers: dict[str, str] | None = None) -> None:
        self.headers = headers if headers is not None else {"content-length": "11"}

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size=1024 * 1024):
        yield b"hello "
        yield b"world"


class FakeSession:
    def __init__(self, response: FakeStreamResponse | None = None) -> None:
        self.response = response or FakeStreamResponse()

    def get(self, url, stream=False, timeout=None):
        self.url = url
        self.stream = stream
        self.timeout = timeout
        return self.response


def test_download_file_streams_to_part_file_then_finalizes(tmp_path: Path):
    session = FakeSession()

    result = download_file(
        "https://download.example/file.txt",
        tmp_path,
        "file.txt",
        session=session,
    )

    assert result == tmp_path / "file.txt"
    assert result.read_text() == "hello world"
    assert not (tmp_path / "file.txt.part").exists()
    assert session.stream is True


def test_download_file_avoids_overwriting_existing_file(tmp_path: Path):
    (tmp_path / "file.txt").write_text("existing")

    result = download_file(
        "https://download.example/file.txt",
        tmp_path,
        "file.txt",
        session=FakeSession(),
    )

    assert result == tmp_path / "file (1).txt"
    assert result.read_text() == "hello world"
    assert (tmp_path / "file.txt").read_text() == "existing"


def test_download_file_rejects_unexpected_size_and_removes_part_file(tmp_path: Path):
    with pytest.raises(RuntimeError, match="Downloaded size mismatch"):
        download_file(
            "https://download.example/file.mkv",
            tmp_path,
            "file.mkv",
            expected_size=2048,
            session=FakeSession(),
        )

    assert not (tmp_path / "file.mkv").exists()
    assert not (tmp_path / "file.mkv.part").exists()


def test_download_file_reports_progress_with_content_length(tmp_path: Path):
    progress: list[tuple[int, int | None]] = []

    download_file(
        "https://download.example/file.txt",
        tmp_path,
        "file.txt",
        session=FakeSession(),
        progress=lambda downloaded, total: progress.append((downloaded, total)),
    )

    assert progress == [(6, 11), (11, 11)]


def test_download_file_reports_expected_size_when_content_length_is_missing(tmp_path: Path):
    progress: list[tuple[int, int | None]] = []

    download_file(
        "https://download.example/file.txt",
        tmp_path,
        "file.txt",
        session=FakeSession(FakeStreamResponse(headers={})),
        progress=lambda downloaded, total: progress.append((downloaded, total)),
        expected_size=11,
    )

    assert progress == [(6, 11), (11, 11)]
