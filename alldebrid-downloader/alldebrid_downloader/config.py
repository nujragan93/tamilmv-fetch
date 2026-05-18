from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    api_key: str
    download_dir: Path
    poll_interval_seconds: int = 10
    request_timeout_seconds: int = 30
    plex_url: str | None = None
    plex_token: str | None = None
    plex_library_section_id: str | None = None
    jellyfin_url: str | None = None
    jellyfin_api_key: str | None = None


def load_settings() -> Settings:
    load_dotenv()
    api_key = os.getenv("ALLDEBRID_API_KEY", "").strip()
    if not api_key:
        raise ValueError("ALLDEBRID_API_KEY must be set in the environment or .env.")

    return Settings(
        api_key=api_key,
        download_dir=Path(os.getenv("DOWNLOAD_DIR", "downloads")).expanduser(),
        poll_interval_seconds=_int_env("POLL_INTERVAL_SECONDS", 10),
        request_timeout_seconds=_int_env("REQUEST_TIMEOUT_SECONDS", 30),
        plex_url=_optional_env("PLEX_URL"),
        plex_token=_optional_env("PLEX_TOKEN"),
        plex_library_section_id=_optional_env("PLEX_LIBRARY_SECTION_ID"),
        jellyfin_url=_optional_env("JELLYFIN_URL"),
        jellyfin_api_key=_optional_env("JELLYFIN_API_KEY"),
    )


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc


def _optional_env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return None
    return value.strip()
