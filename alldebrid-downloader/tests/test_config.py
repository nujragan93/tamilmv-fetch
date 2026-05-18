from pathlib import Path

from alldebrid_downloader.config import Settings, load_settings


def test_load_settings_reads_environment(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("ALLDEBRID_API_KEY", "secret")
    monkeypatch.setenv("DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.setenv("POLL_INTERVAL_SECONDS", "3")
    monkeypatch.setenv("REQUEST_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("PLEX_URL", "http://plex.local:32400")
    monkeypatch.setenv("PLEX_TOKEN", "plex-token")
    monkeypatch.setenv("PLEX_LIBRARY_SECTION_ID", "1")
    monkeypatch.setenv("JELLYFIN_URL", "http://jellyfin.local:8096")
    monkeypatch.setenv("JELLYFIN_API_KEY", "jellyfin-token")

    settings = load_settings()

    assert settings == Settings(
        api_key="secret",
        download_dir=tmp_path / "downloads",
        poll_interval_seconds=3,
        request_timeout_seconds=45,
        plex_url="http://plex.local:32400",
        plex_token="plex-token",
        plex_library_section_id="1",
        jellyfin_url="http://jellyfin.local:8096",
        jellyfin_api_key="jellyfin-token",
    )


def test_load_settings_uses_safe_defaults(monkeypatch):
    monkeypatch.setenv("ALLDEBRID_API_KEY", "secret")
    monkeypatch.delenv("DOWNLOAD_DIR", raising=False)
    monkeypatch.delenv("POLL_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("REQUEST_TIMEOUT_SECONDS", raising=False)

    settings = load_settings()

    assert settings.download_dir == Path("downloads")
    assert settings.poll_interval_seconds == 10
    assert settings.request_timeout_seconds == 30
