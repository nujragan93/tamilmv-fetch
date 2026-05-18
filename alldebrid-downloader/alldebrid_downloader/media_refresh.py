from __future__ import annotations

from collections.abc import Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from typing import TextIO

from .config import Settings


def refresh_media_servers(
    servers: Sequence[str],
    settings: Settings,
    *,
    stdout: TextIO | None = None,
) -> None:
    for server in servers:
        if server == "plex":
            _refresh_plex(settings, stdout=stdout)
        elif server == "jellyfin":
            _refresh_jellyfin(settings, stdout=stdout)
        else:
            raise RuntimeError(f"Unsupported media server refresh target: {server}")


def _refresh_plex(settings: Settings, *, stdout: TextIO | None = None) -> None:
    if not settings.plex_url or not settings.plex_token or not settings.plex_library_section_id:
        raise RuntimeError("PLEX_URL, PLEX_TOKEN, and PLEX_LIBRARY_SECTION_ID are required for --refresh plex.")

    _log(stdout, "Refreshing Plex library")
    url = (
        f"{settings.plex_url.rstrip('/')}/library/sections/"
        f"{quote(settings.plex_library_section_id, safe='')}/refresh"
        f"?X-Plex-Token={quote(settings.plex_token, safe='')}"
    )
    _request_refresh(Request(url), settings.request_timeout_seconds, "Plex")
    _log(stdout, "Plex library refresh requested")


def _refresh_jellyfin(settings: Settings, *, stdout: TextIO | None = None) -> None:
    if not settings.jellyfin_url or not settings.jellyfin_api_key:
        raise RuntimeError("JELLYFIN_URL and JELLYFIN_API_KEY are required for --refresh jellyfin.")

    _log(stdout, "Refreshing Jellyfin library")
    url = f"{settings.jellyfin_url.rstrip('/')}/Library/Refresh?api_key={quote(settings.jellyfin_api_key, safe='')}"
    _request_refresh(Request(url, method="POST"), settings.request_timeout_seconds, "Jellyfin")
    _log(stdout, "Jellyfin library refresh requested")


def _request_refresh(request: Request, timeout: int, label: str) -> None:
    try:
        with urlopen(request, timeout=timeout):
            return
    except HTTPError as exc:
        raise RuntimeError(f"{label} refresh failed with HTTP {exc.code}.") from exc
    except URLError as exc:
        raise RuntimeError(f"{label} refresh failed: {exc.reason}") from exc


def _log(stream: TextIO | None, message: str) -> None:
    if stream is not None:
        print(f"INFO: {message}", file=stream)
