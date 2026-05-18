from __future__ import annotations

from pathlib import Path
from typing import Callable

import requests

from .core import safe_destination


ProgressCallback = Callable[[int, int | None], None]


def download_file(
    url: str,
    download_dir: Path,
    filename: str,
    *,
    session: requests.Session | None = None,
    timeout: int = 30,
    progress: ProgressCallback | None = None,
    expected_size: int | None = None,
) -> Path:
    http = session or requests.Session()
    destination = safe_destination(download_dir, filename)
    part = destination.with_name(f"{destination.name}.part")

    response = http.get(url, stream=True, timeout=timeout)
    response.raise_for_status()
    total = _content_length(response.headers.get("content-length")) or expected_size
    downloaded = 0

    try:
        with part.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                handle.write(chunk)
                downloaded += len(chunk)
                if progress:
                    progress(downloaded, total)
        if expected_size is not None and downloaded != expected_size:
            raise RuntimeError(
                f"Downloaded size mismatch for {filename}: expected {expected_size} bytes, got {downloaded} bytes."
            )
        part.replace(destination)
    except Exception:
        part.unlink(missing_ok=True)
        raise

    return destination


def _content_length(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None
