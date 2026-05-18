from __future__ import annotations

from io import StringIO
from pathlib import Path

import pytest

from alldebrid_downloader.api import DirectUnlock, MagnetFile, MagnetStatus, UploadedMagnet
from alldebrid_downloader.config import Settings
from alldebrid_downloader.cli import DownloadProgress, FilenamePatternRenamer, run


class FakeAPI:
    def __init__(self, statuses: list[MagnetStatus] | None = None) -> None:
        self.statuses = list(statuses or [])
        self.uploaded: list[str] = []
        self.downloaded_files_requested: list[int] = []
        self.unlocked_links: list[str] = []
        self.files = [
            MagnetFile("Youth.2026.1080p.WEB-DL.mkv", 100, "https://example.test/youth", "Youth.2026.1080p.WEB-DL.mkv"),
            MagnetFile("sample.txt", 10, "https://example.test/sample", "sample.txt"),
        ]

    def upload_magnet(self, magnet: str) -> UploadedMagnet:
        self.uploaded.append(magnet)
        return UploadedMagnet(id=123, name="Uploaded Movie")

    def magnet_status(self, magnet_id: int) -> MagnetStatus:
        return self.statuses.pop(0)

    def magnet_files(self, magnet_id: int) -> list[MagnetFile]:
        self.downloaded_files_requested.append(magnet_id)
        return self.files

    def unlock_link(self, link: str) -> DirectUnlock:
        self.unlocked_links.append(link)
        return DirectUnlock(
            link=f"https://download.example.test/{Path(link).name}",
            filename=Path(link).name,
            filesize=None,
        )

    def delayed_link(self, delayed_id: int) -> DirectUnlock:
        raise AssertionError("Unexpected delayed link request")


def settings(tmp_path: Path) -> Settings:
    return Settings(
        api_key="secret",
        download_dir=tmp_path,
        poll_interval_seconds=0,
        request_timeout_seconds=30,
    )


def test_run_uploads_magnet_and_exits_when_ready_without_download(tmp_path: Path):
    api = FakeAPI([MagnetStatus(123, "Downloading", 2, "Uploaded Movie"), MagnetStatus(123, "Ready", 4, "Uploaded Movie")])
    out = StringIO()

    result = run(
        ["magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        sleep=lambda _: None,
        stdout=out,
    )

    assert result == 0
    assert api.uploaded == ["magnet:?xt=urn:btih:abc"]
    assert api.downloaded_files_requested == []
    assert "Added magnet: Uploaded Movie (id: 123)" in out.getvalue()
    assert "Status: Downloading" in out.getvalue()
    assert "Status: Ready" in out.getvalue()


def test_run_downloads_all_ready_magnet_files(tmp_path: Path):
    api = FakeAPI([MagnetStatus(123, "Ready", 4, "Uploaded Movie")])
    downloaded: list[tuple[str, Path, str, int | None, bool]] = []

    result = run(
        ["--download", "magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        downloader=lambda url, directory, filename, **kwargs: downloaded.append(
            (url, directory, filename, kwargs.get("expected_size"), callable(kwargs.get("progress")))
        ) or directory / filename,
        sleep=lambda _: None,
    )

    assert result == 0
    assert api.downloaded_files_requested == [123]
    assert api.unlocked_links == ["https://example.test/youth", "https://example.test/sample"]
    assert downloaded == [
        ("https://download.example.test/youth", tmp_path, "Youth.2026.1080p.WEB-DL.mkv", 100, True),
        ("https://download.example.test/sample", tmp_path, "sample.txt", 10, True),
    ]


def test_run_refreshes_selected_media_servers_after_successful_download(tmp_path: Path):
    api = FakeAPI([MagnetStatus(123, "Ready", 4, "Uploaded Movie")])
    refreshed: list[str] = []
    out = StringIO()

    result = run(
        ["--download", "--refresh", "plex", "--refresh", "jellyfin", "magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        downloader=lambda url, directory, filename, **kwargs: directory / filename,
        media_refresher=lambda servers, settings, **kwargs: refreshed.extend(servers),
        sleep=lambda _: None,
        stdout=out,
    )

    assert result == 0
    assert refreshed == ["plex", "jellyfin"]


def test_run_no_progress_does_not_pass_progress_callback(tmp_path: Path):
    api = FakeAPI([MagnetStatus(123, "Ready", 4, "Uploaded Movie")])
    progress_callbacks: list[object] = []

    def record_download(url, directory, filename, **kwargs):
        progress_callbacks.append(kwargs.get("progress"))
        return directory / filename

    result = run(
        ["--download", "--no-progress", "magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        downloader=record_download,
        sleep=lambda _: None,
    )

    assert result == 0
    assert progress_callbacks == [None, None]


def test_download_progress_renders_to_non_tty_stdout():
    out = StringIO()

    with DownloadProgress(out) as progress:
        callback = progress.callback_for("file.txt", 100)
        callback(50, 100)

    assert "50%" in out.getvalue()


def test_download_progress_keeps_percent_visible_for_long_filenames():
    out = StringIO()
    filename = (
        "www.1TamilMV.gratis - Kaalidas 2 (2026) Tamil TRUE WEB-DL - 1080p - "
        "AVC - (DD+5.1 - 640Kbps & AAC) - 6.7GB - ESub.mkv"
    )

    with DownloadProgress(out) as progress:
        callback = progress.callback_for(filename, 100)
        callback(50, 100)

    assert "50%" in out.getvalue()


def test_run_require_ready_exits_before_polling_uncached_magnet(tmp_path: Path):
    api = FakeAPI()

    def upload_uncached(magnet: str) -> UploadedMagnet:
        api.uploaded.append(magnet)
        return UploadedMagnet(id=123, name="Uploaded Movie", ready=False)

    api.upload_magnet = upload_uncached
    err = StringIO()

    result = run(
        ["--download", "--require-ready", "magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        sleep=lambda _: None,
        stderr=err,
    )

    assert result == 1
    assert api.uploaded == ["magnet:?xt=urn:btih:abc"]
    assert api.statuses == []
    assert "is not cached" in err.getvalue()


def test_run_downloads_movies_to_staging_then_renames_from_filename_pattern(tmp_path: Path):
    movies = tmp_path / "Movies"
    api = FakeAPI([MagnetStatus(123, "Ready", 4, "Uploaded Movie")])
    api.files = [
        MagnetFile(
            "https-example.test-movie-Youth (2026) Tamil 1080p WEB-DL.mkv",
            100,
            "https://example.test/youth",
            "https-example.test-movie-Youth (2026) Tamil 1080p WEB-DL.mkv",
        ),
        MagnetFile("sample.txt", 10, "https://example.test/sample", "sample.txt"),
    ]
    downloaded: list[tuple[Path, str]] = []
    renamed: list[tuple[Path, Path, str]] = []

    result = run(
        ["--download", "--download-dir", str(movies), "magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        downloader=lambda url, directory, filename, **_: downloaded.append((directory, filename)) or directory / filename,
        media_renamer=lambda path, target_dir, media_type: renamed.append((path, target_dir, media_type)) or path,
        sleep=lambda _: None,
    )

    assert result == 0
    assert downloaded[0] == (movies / ".alldebrid-staging", "https-example.test-movie-Youth (2026) Tamil 1080p WEB-DL.mkv")
    assert downloaded[1] == (movies, "sample.txt")
    assert renamed == [
        (
            movies / ".alldebrid-staging" / "https-example.test-movie-Youth (2026) Tamil 1080p WEB-DL.mkv",
            movies,
            "movie",
        )
    ]


def test_run_rejects_removed_language_override(tmp_path: Path):
    movies = tmp_path / "Movies"
    api = FakeAPI([MagnetStatus(123, "Ready", 4, "Uploaded Movie")])
    err = StringIO()

    result = run(
        ["--download", "--download-dir", str(movies), "--language", "en", "magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        sleep=lambda _: None,
        stderr=err,
    )

    assert result == 2
    assert "unrecognized arguments: --language" in err.getvalue()


def test_run_downloads_tv_without_renaming(tmp_path: Path):
    tv = tmp_path / "TV"
    api = FakeAPI([MagnetStatus(123, "Ready", 4, "Uploaded Show")])
    api.files = [
        MagnetFile("Show.Name.S01E02.1080p.mkv", 100, "https://example.test/show", "Show.Name.S01E02.1080p.mkv")
    ]
    downloaded: list[tuple[Path, str]] = []
    renamed: list[tuple[Path, Path, str]] = []

    result = run(
        ["--download", "--download-dir", str(tv), "magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        downloader=lambda url, directory, filename, **_: downloaded.append((directory, filename)) or directory / filename,
        media_renamer=lambda path, target_dir, media_type: renamed.append((path, target_dir, media_type)) or path,
        sleep=lambda _: None,
    )

    assert result == 0
    assert downloaded == [(tv, "Show.Name.S01E02.1080p.mkv")]
    assert renamed == []


def test_run_rejects_non_magnet_input(tmp_path: Path):
    err = StringIO()

    result = run(["https://example.test/file.mkv"], settings=settings(tmp_path), stderr=err)

    assert result != 0
    assert "magnet link" in err.getvalue()


def test_run_exits_nonzero_when_magnet_fails(tmp_path: Path):
    api = FakeAPI([MagnetStatus(123, "Failed", 7, "Uploaded Movie")])
    err = StringIO()

    result = run(
        ["magnet:?xt=urn:btih:abc"],
        settings=settings(tmp_path),
        api_factory=lambda _: api,
        sleep=lambda _: None,
        stderr=err,
    )

    assert result != 0
    assert "Magnet failed: Failed" in err.getvalue()


def test_filename_pattern_renamer_moves_movie_to_plex_name(tmp_path: Path):
    source = tmp_path / "staging" / "https-example.test-movie-Mr X (2026) Tamil 1080p WEB-DL.mkv"
    target = tmp_path / "Movies"
    source.parent.mkdir()
    source.write_text("movie")
    renamer = FilenamePatternRenamer()

    result = renamer(source, target, "movie")

    assert result == target / "Mr X (2026).mkv"
    assert result.read_text() == "movie"
    assert not source.exists()


def test_filename_pattern_renamer_preserves_hyphenated_titles(tmp_path: Path):
    source = tmp_path / "staging" / "https-example.test-movie-Spider-Man No Way Home (2021) English 2160p.mkv"
    target = tmp_path / "Movies"
    source.parent.mkdir()
    source.write_text("movie")
    renamer = FilenamePatternRenamer()

    result = renamer(source, target, "movie")

    assert result == target / "Spider-Man No Way Home (2021).mkv"


def test_filename_pattern_renamer_avoids_overwriting_existing_movie(tmp_path: Path):
    source = tmp_path / "staging" / "https-example.test-movie-Mr X (2026) Tamil 1080p WEB-DL.mkv"
    target = tmp_path / "Movies"
    source.parent.mkdir()
    target.mkdir()
    (target / "Mr X (2026).mkv").write_text("existing")
    source.write_text("movie")
    renamer = FilenamePatternRenamer()

    result = renamer(source, target, "movie")

    assert result == target / "Mr X (2026) (1).mkv"
    assert result.read_text() == "movie"


def test_filename_pattern_renamer_fails_when_movie_pattern_is_missing(tmp_path: Path):
    renamer = FilenamePatternRenamer()

    with pytest.raises(RuntimeError, match="Could not parse movie title"):
        renamer(tmp_path / "MrX.2026.mkv", tmp_path / "Movies", "movie")
