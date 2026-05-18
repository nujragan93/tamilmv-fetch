from __future__ import annotations

from io import StringIO

from tamilmvbot import download


def test_quality_candidates_are_ranked_and_deduplicated_by_quality():
    rows = [
        {"title": "Movie 720p", "quality": "720p", "magnet_link": "magnet:?xt=urn:btih:720"},
        {"title": "Movie 1080p", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:1080a"},
        {"title": "Movie 1080p alt", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:1080b"},
        {"title": "Movie 4K", "quality": "4K", "magnet_link": "magnet:?xt=urn:btih:4k"},
        {"title": "Movie HQ 2160p", "quality": "2160p", "magnet_link": "magnet:?xt=urn:btih:hq"},
    ]

    candidates = download.rank_candidates(rows)

    assert [candidate.magnet_link for candidate in candidates] == [
        "magnet:?xt=urn:btih:4k",
        "magnet:?xt=urn:btih:1080a",
        "magnet:?xt=urn:btih:720",
    ]


def test_main_falls_back_to_lower_quality_when_higher_quality_is_not_cached(monkeypatch, tmp_path):
    rows = [
        {"title": "Movie 4K", "quality": "4K", "magnet_link": "magnet:?xt=urn:btih:4k"},
        {"title": "Movie 1080p", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:1080"},
        {"title": "Movie 720p", "quality": "720p", "magnet_link": "magnet:?xt=urn:btih:720"},
    ]
    attempts: list[list[str]] = []

    def fake_downloader(argv):
        attempts.append(list(argv))
        return 1 if argv[-1].endswith("4k") else 0

    monkeypatch.setattr(download.scraper, "scrape", lambda **kwargs: rows)

    stdout = StringIO()
    stderr = StringIO()
    result = download.main(
        ["--title", "Movie", "--download-dir", str(tmp_path), "--poll-interval", "0"],
        downloader=fake_downloader,
        stdout=stdout,
        stderr=stderr,
    )

    assert result == 0
    assert [attempt[-1] for attempt in attempts] == [
        "magnet:?xt=urn:btih:4k",
        "magnet:?xt=urn:btih:1080",
    ]
    assert "Trying 4K: Movie 4K" in stdout.getvalue()
    assert "Trying 1080p: Movie 1080p" in stdout.getvalue()
    assert "Downloaded 1080p: Movie 1080p" in stdout.getvalue()


def test_main_defaults_download_dir_to_movies(monkeypatch):
    rows = [
        {"title": "Movie 1080p", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:1080"},
    ]
    attempts: list[list[str]] = []
    monkeypatch.setattr(download.scraper, "scrape", lambda **kwargs: rows)

    result = download.main(
        ["--title", "Movie"],
        downloader=lambda argv: attempts.append(list(argv)) or 0,
        stdout=StringIO(),
        stderr=StringIO(),
    )

    assert result == 0
    assert "--download-dir" in attempts[0]
    assert attempts[0][attempts[0].index("--download-dir") + 1] == "~/Movies"


def test_main_writes_info_logs_for_scrape_and_attempts(monkeypatch):
    rows = [
        {"title": "Movie 4K", "quality": "4K", "magnet_link": "magnet:?xt=urn:btih:4k"},
        {"title": "Movie 1080p", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:1080"},
    ]
    monkeypatch.setattr(download.scraper, "scrape", lambda **kwargs: rows)

    stderr = StringIO()
    result = download.main(
        ["--title", "Movie"],
        downloader=lambda argv: 0,
        stdout=StringIO(),
        stderr=stderr,
    )

    assert result == 0
    logs = stderr.getvalue()
    assert "INFO: Searching TamilMV for title: Movie" in logs
    assert "INFO: Scrape returned 2 magnet row(s)" in logs
    assert "INFO: Ranked 2 usable candidate(s): 4K, 1080p" in logs
    assert "INFO: Attempting 4K candidate with alldebrid-downloader" in logs
    assert "INFO: Download succeeded for 4K candidate" in logs


def test_main_downloads_only_requested_quality(monkeypatch):
    rows = [
        {"title": "Movie 4K", "quality": "4K", "magnet_link": "magnet:?xt=urn:btih:4k"},
        {"title": "Movie 1080p", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:1080"},
        {"title": "Movie 720p", "quality": "720p", "magnet_link": "magnet:?xt=urn:btih:720"},
    ]
    attempts: list[list[str]] = []
    monkeypatch.setattr(download.scraper, "scrape", lambda **kwargs: rows)

    result = download.main(
        ["--title", "Movie", "--quality", "1080p"],
        downloader=lambda argv: attempts.append(list(argv)) or 0,
        stdout=StringIO(),
        stderr=StringIO(),
    )

    assert result == 0
    assert [attempt[-1] for attempt in attempts] == ["magnet:?xt=urn:btih:1080"]


def test_main_forwards_media_refresh_options_to_downloader(monkeypatch):
    rows = [
        {"title": "Movie 1080p", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:1080"},
    ]
    attempts: list[list[str]] = []
    monkeypatch.setattr(download.scraper, "scrape", lambda **kwargs: rows)

    result = download.main(
        ["--title", "Movie", "--refresh", "plex", "--refresh", "jellyfin"],
        downloader=lambda argv: attempts.append(list(argv)) or 0,
        stdout=StringIO(),
        stderr=StringIO(),
    )

    assert result == 0
    assert attempts == [
        [
            "--download",
            "--require-ready",
            "--refresh",
            "plex",
            "--refresh",
            "jellyfin",
            "--download-dir",
            "~/Movies",
            "--timeout",
            "15.0",
            "magnet:?xt=urn:btih:1080",
        ]
    ]


def test_main_errors_when_requested_quality_is_missing(monkeypatch):
    rows = [
        {"title": "Movie 4K", "quality": "4K", "magnet_link": "magnet:?xt=urn:btih:4k"},
        {"title": "Movie 720p", "quality": "720p", "magnet_link": "magnet:?xt=urn:btih:720"},
    ]
    attempts: list[list[str]] = []
    monkeypatch.setattr(download.scraper, "scrape", lambda **kwargs: rows)

    stderr = StringIO()
    result = download.main(
        ["--title", "Movie", "--quality", "1080p"],
        downloader=lambda argv: attempts.append(list(argv)) or 0,
        stdout=StringIO(),
        stderr=stderr,
    )

    assert result == 1
    assert attempts == []
    assert "Requested quality not found: 1080p" in stderr.getvalue()


def test_main_errors_when_requested_quality_is_not_cached(monkeypatch):
    rows = [
        {"title": "Movie 1080p", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:1080"},
        {"title": "Movie 720p", "quality": "720p", "magnet_link": "magnet:?xt=urn:btih:720"},
    ]
    attempts: list[list[str]] = []
    monkeypatch.setattr(download.scraper, "scrape", lambda **kwargs: rows)

    stderr = StringIO()
    result = download.main(
        ["--title", "Movie", "--quality", "1080"],
        downloader=lambda argv: attempts.append(list(argv)) or 1,
        stdout=StringIO(),
        stderr=stderr,
    )

    assert result == 1
    assert [attempt[-1] for attempt in attempts] == ["magnet:?xt=urn:btih:1080"]
    assert "Requested quality was not cached or failed to download: 1080p" in stderr.getvalue()


def test_main_downloads_top_items_highest_available_quality(monkeypatch):
    rows = [
        {"title": "Movie One", "quality": "4K", "magnet_link": "magnet:?xt=urn:btih:one4k"},
        {"title": "Movie One", "quality": "1080p", "magnet_link": "magnet:?xt=urn:btih:one1080"},
        {"title": "Movie Two", "quality": "720p", "magnet_link": "magnet:?xt=urn:btih:two720"},
        {"title": "Movie Three", "quality": "4K", "magnet_link": "magnet:?xt=urn:btih:three4k"},
    ]
    scrape_calls: list[dict[str, object]] = []
    attempts: list[list[str]] = []

    def fake_scrape(**kwargs):
        scrape_calls.append(kwargs)
        return rows

    def fake_downloader(argv):
        attempts.append(list(argv))
        return 1 if argv[-1] == "magnet:?xt=urn:btih:one4k" else 0

    monkeypatch.setattr(download.scraper, "scrape", fake_scrape)

    stdout = StringIO()
    stderr = StringIO()
    result = download.main(
        ["--top", "3"],
        downloader=fake_downloader,
        stdout=stdout,
        stderr=stderr,
    )

    assert result == 0
    assert scrape_calls[0]["limit"] == 3
    assert scrape_calls[0]["title_filter"] is None
    assert [attempt[-1] for attempt in attempts] == [
        "magnet:?xt=urn:btih:one4k",
        "magnet:?xt=urn:btih:one1080",
        "magnet:?xt=urn:btih:two720",
        "magnet:?xt=urn:btih:three4k",
    ]
    assert "Downloaded 3 of 3 top item(s)" in stdout.getvalue()
    assert "INFO: Searching TamilMV top 3 listing item(s)" in stderr.getvalue()


def test_main_errors_when_neither_title_nor_top_is_given():
    stderr = StringIO()

    result = download.main([], downloader=lambda argv: 0, stdout=StringIO(), stderr=stderr)

    assert result == 2
    assert "Either --title or --top is required" in stderr.getvalue()


def test_main_exits_nonzero_when_no_candidate_downloads(monkeypatch):
    rows = [
        {"title": "Movie 4K", "quality": "4K", "magnet_link": "magnet:?xt=urn:btih:4k"},
    ]
    monkeypatch.setattr(download.scraper, "scrape", lambda **kwargs: rows)

    stderr = StringIO()
    result = download.main(
        ["--title", "Movie"],
        downloader=lambda argv: 1,
        stdout=StringIO(),
        stderr=stderr,
    )

    assert result == 1
    assert "No cached magnet downloaded" in stderr.getvalue()


def test_alldebrid_runner_uses_current_python_module_by_default(monkeypatch):
    calls: list[list[str]] = []

    class Completed:
        returncode = 0

    def run_command(argv, check):
        calls.append(list(argv))
        return Completed()

    monkeypatch.delenv("ALLDEBRID_DOWNLOADER_CMD", raising=False)
    monkeypatch.setattr(download.subprocess, "run", run_command)

    assert download._run_alldebrid_downloader(["--download", "magnet:?xt=urn:btih:abc"]) == 0
    assert calls == [
        [
            download.sys.executable,
            "-m",
            "alldebrid_downloader.cli",
            "--download",
            "magnet:?xt=urn:btih:abc",
        ]
    ]


def test_alldebrid_runner_returns_failure_when_downloader_command_is_missing(monkeypatch):
    def missing_command(argv, check):
        raise FileNotFoundError("custom-downloader")

    monkeypatch.setenv("ALLDEBRID_DOWNLOADER_CMD", "custom-downloader")
    monkeypatch.setattr(download.subprocess, "run", missing_command)

    assert download._run_alldebrid_downloader(["--download", "magnet:?xt=urn:btih:abc"]) == 1
