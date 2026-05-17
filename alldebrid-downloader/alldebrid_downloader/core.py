from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse


def classify_link(link: str) -> str:
    cleaned = link.strip()
    if cleaned.startswith("magnet:"):
        return "magnet"
    if cleaned.startswith(("http://", "https://")):
        return "direct"
    raise ValueError("Link must be a magnet or HTTP/HTTPS URL.")


def safe_destination(directory: Path, filename: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    cleaned_name = Path(filename).name or "download"
    candidate = directory / cleaned_name
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1
    while True:
        next_candidate = directory / f"{stem} ({counter}){suffix}"
        if not next_candidate.exists():
            return next_candidate
        counter += 1


@dataclass(frozen=True)
class DownloadItem:
    url: str
    filename_hint: str | None = None
    size: int | None = None

    @property
    def filename(self) -> str:
        if self.filename_hint:
            return Path(self.filename_hint).name
        parsed = urlparse(self.url)
        name = Path(unquote(parsed.path)).name
        return name or "download"
