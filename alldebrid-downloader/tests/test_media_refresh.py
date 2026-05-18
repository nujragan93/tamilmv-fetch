from __future__ import annotations

from pathlib import Path
from io import StringIO

import pytest

from alldebrid_downloader.config import Settings
from alldebrid_downloader import media_refresh


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None


def test_refresh_media_servers_calls_plex_and_jellyfin_endpoints(monkeypatch):
    calls: list[tuple[str, str | None, int]] = []
    settings = Settings(
        api_key="secret",
        download_dir=Path("downloads"),
        request_timeout_seconds=45,
        plex_url="http://plex.local:32400/",
        plex_token="plex token",
        plex_library_section_id="1",
        jellyfin_url="http://jellyfin.local:8096/",
        jellyfin_api_key="jellyfin token",
    )

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, request.get_method(), timeout))
        return FakeResponse()

    monkeypatch.setattr(media_refresh, "urlopen", fake_urlopen)

    out = StringIO()
    media_refresh.refresh_media_servers(["plex", "jellyfin"], settings, stdout=out)

    assert calls == [
        (
            "http://plex.local:32400/library/sections/1/refresh?X-Plex-Token=plex%20token",
            "GET",
            45,
        ),
        (
            "http://jellyfin.local:8096/Library/Refresh?api_key=jellyfin%20token",
            "POST",
            45,
        ),
    ]
    assert out.getvalue().splitlines() == [
        "INFO: Refreshing Plex library",
        "INFO: Plex library refresh requested",
        "INFO: Refreshing Jellyfin library",
        "INFO: Jellyfin library refresh requested",
    ]


def test_refresh_media_servers_requires_plex_configuration():
    settings = Settings(api_key="secret", download_dir=Path("downloads"))

    with pytest.raises(RuntimeError, match="PLEX_URL"):
        media_refresh.refresh_media_servers(["plex"], settings)
