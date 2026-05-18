from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TextIO

from . import scraper


Downloader = Callable[[Sequence[str]], int]
DEFAULT_DOWNLOAD_DIR = "~/Movies"

QUALITY_RANKS = {
    "4K": 4000,
    "2160p": 4000,
    "UHD": 2160,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "HD": 720,
}


@dataclass(frozen=True)
class DownloadCandidate:
    title: str
    quality: str
    magnet_link: str
    rank: int


def rank_candidates(rows: Sequence[dict[str, object]]) -> list[DownloadCandidate]:
    candidates = [_candidate_from_row(row) for row in rows]
    ordered = sorted(
        (candidate for candidate in candidates if candidate is not None),
        key=lambda candidate: candidate.rank,
        reverse=True,
    )

    result: list[DownloadCandidate] = []
    seen_quality_ranks: set[int] = set()
    for candidate in ordered:
        if candidate.rank in seen_quality_ranks:
            continue
        seen_quality_ranks.add(candidate.rank)
        result.append(candidate)
    return result


def main(
    argv: Sequence[str] | None = None,
    *,
    downloader: Downloader | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    args = _parser().parse_args(argv)
    validation_error = _validate_args(args)
    if validation_error:
        print(validation_error, file=err)
        return 2

    if args.title:
        _info(err, f"Searching TamilMV for title: {args.title}")
    else:
        _info(err, f"Searching TamilMV top {args.top} listing item(s)")
    _info(err, f"Using TamilMV URL: {args.url}")
    _info(err, f"Download directory: {args.download_dir}")
    requested_quality = _normalize_requested_quality(args.quality) if args.quality else None
    if requested_quality:
        _info(err, f"Requested quality: {requested_quality}")
    try:
        rows = scraper.scrape(
            base_url=args.url,
            limit=args.top if args.top else args.limit,
            timeout=args.timeout,
            title_filter=args.title,
        )
    except Exception as exc:
        print(f"error: {exc}", file=err)
        return 1

    _info(err, f"Scrape returned {len(rows)} magnet row(s)")
    runner = downloader or _run_alldebrid_downloader
    if args.title:
        return _download_one_group(
            rows,
            args=args,
            requested_quality=requested_quality,
            runner=runner,
            stdout=out,
            stderr=err,
            failure_label=f"title: {args.title}",
        )

    groups = list(_group_rows_by_title(rows).items())
    downloaded = 0
    for title, group_rows in groups:
        _info(err, f"Processing top listing: {title}")
        if _download_one_group(
            group_rows,
            args=args,
            requested_quality=requested_quality,
            runner=runner,
            stdout=out,
            stderr=err,
            failure_label=f"title: {title}",
        ) == 0:
            downloaded += 1

    print(f"Downloaded {downloaded} of {len(groups)} top item(s)", file=out)
    return 0 if groups and downloaded == len(groups) else 1


def _download_one_group(
    rows: Sequence[dict[str, object]],
    *,
    args: argparse.Namespace,
    requested_quality: str | None,
    runner: Downloader,
    stdout: TextIO,
    stderr: TextIO,
    failure_label: str,
) -> int:
    candidates = rank_candidates(rows)
    if requested_quality:
        candidates = _filter_candidates_by_quality(candidates, requested_quality)
        if not candidates:
            print(f"Requested quality not found: {requested_quality}", file=stderr)
            return 1
    _info(stderr, f"Ranked {len(candidates)} usable candidate(s): {_candidate_summary(candidates)}")
    if not candidates:
        print(f"No usable magnet candidates found for {failure_label}", file=stderr)
        return 1

    for candidate in candidates:
        _info(stderr, f"Attempting {candidate.quality or 'unknown'} candidate with alldebrid-downloader")
        print(f"Trying {candidate.quality or 'unknown'}: {candidate.title}", file=stdout)
        result = runner(_downloader_args(args, candidate.magnet_link))
        if result == 0:
            _info(stderr, f"Download succeeded for {candidate.quality or 'unknown'} candidate")
            print(f"Downloaded {candidate.quality or 'unknown'}: {candidate.title}", file=stdout)
            return 0
        _info(stderr, f"Download attempt failed or was not cached for {candidate.quality or 'unknown'} candidate")
        print(f"Skipped {candidate.quality or 'unknown'}: {candidate.title}", file=stdout)

    if requested_quality:
        print(f"Requested quality was not cached or failed to download: {requested_quality}", file=stderr)
        return 1
    print(f"No cached magnet downloaded for {failure_label}", file=stderr)
    return 1


def _group_rows_by_title(rows: Sequence[dict[str, object]]) -> OrderedDict[str, list[dict[str, object]]]:
    groups: OrderedDict[str, list[dict[str, object]]] = OrderedDict()
    for row in rows:
        title = str(row.get("title") or "Untitled")
        groups.setdefault(title, []).append(row)
    return groups


def _candidate_from_row(row: dict[str, object]) -> DownloadCandidate | None:
    magnet_link = str(row.get("magnet_link") or "")
    if not magnet_link.startswith("magnet:"):
        return None

    title = str(row.get("title") or "")
    display_name = scraper._magnet_display_name(magnet_link)
    if scraper.EXCLUDED_QUALITY_PATTERN.search(title) or scraper.EXCLUDED_QUALITY_PATTERN.search(display_name):
        return None

    quality = str(row.get("quality") or scraper._quality_description(display_name or title))
    return DownloadCandidate(
        title=title,
        quality=quality,
        magnet_link=magnet_link,
        rank=_quality_rank(quality),
    )


def _quality_rank(quality: str) -> int:
    ranks = [
        QUALITY_RANKS[token.strip()]
        for token in quality.split(",")
        if token.strip() in QUALITY_RANKS
    ]
    return max(ranks, default=0)


def _normalize_requested_quality(value: str) -> str:
    normalized = value.strip().upper()
    if normalized == "4K":
        return "4K"
    if normalized == "UHD":
        return "UHD"
    if normalized == "HD":
        return "HD"
    if normalized.endswith("P"):
        normalized = normalized[:-1]
    if normalized in {"2160", "1080", "720", "480"}:
        return f"{normalized}p"
    return value.strip()


def _filter_candidates_by_quality(
    candidates: Sequence[DownloadCandidate],
    requested_quality: str,
) -> list[DownloadCandidate]:
    requested_rank = _quality_rank(requested_quality)
    return [
        candidate
        for candidate in candidates
        if requested_quality in _quality_tokens(candidate.quality)
        or (requested_rank > 0 and candidate.rank == requested_rank)
    ]


def _quality_tokens(quality: str) -> set[str]:
    return {token.strip() for token in quality.split(",") if token.strip()}


def _candidate_summary(candidates: Sequence[DownloadCandidate]) -> str:
    if not candidates:
        return "none"
    return ", ".join(candidate.quality or "unknown" for candidate in candidates)


def _info(stream: TextIO, message: str) -> None:
    print(f"INFO: {message}", file=stream)


def _downloader_args(args: argparse.Namespace, magnet_link: str) -> list[str]:
    result = ["--download", "--require-ready"]
    for server in args.refresh:
        result.extend(["--refresh", server])
    if args.download_dir:
        result.extend(["--download-dir", args.download_dir])
    if args.poll_interval is not None:
        result.extend(["--poll-interval", str(args.poll_interval)])
    if args.timeout is not None:
        result.extend(["--timeout", str(args.timeout)])
    result.append(magnet_link)
    return result


def _run_alldebrid_downloader(args: Sequence[str]) -> int:
    command = os.getenv("ALLDEBRID_DOWNLOADER_CMD")
    if command:
        base_command = shlex.split(command)
    else:
        base_command = [sys.executable, "-m", "alldebrid_downloader.cli"]
    try:
        completed = subprocess.run([*base_command, *args], check=False)
    except FileNotFoundError:
        return 1
    return completed.returncode


def _validate_args(args: argparse.Namespace) -> str | None:
    if args.title and args.top:
        return "Use either --title or --top, not both."
    if not args.title and not args.top:
        return "Either --title or --top is required."
    if args.top is not None and args.top <= 0:
        return "--top must be greater than 0."
    return None


def _parser() -> argparse.ArgumentParser:
    default_url = os.getenv("TAMILMV_URL", scraper.DEFAULT_URL)
    parser = argparse.ArgumentParser(description="Find the highest quality cached TamilMV magnet and download it.")
    parser.add_argument("--title", help="Movie title to search for.")
    parser.add_argument(
        "--top",
        nargs="?",
        const=5,
        type=int,
        help="Download the top listing items, highest cached quality first. Defaults to 5 when no value is provided.",
    )
    parser.add_argument("--url", default=default_url, help=f"Listing URL to scrape. Defaults to {scraper.DEFAULT_URL}.")
    parser.add_argument("--limit", type=int, default=scraper.DEFAULT_LIMIT, help="Maximum listing items to inspect.")
    parser.add_argument("--timeout", type=float, default=scraper.DEFAULT_TIMEOUT, help="HTTP and AllDebrid wait timeout.")
    parser.add_argument(
        "--download-dir",
        default=DEFAULT_DOWNLOAD_DIR,
        help=f"Override the AllDebrid download directory. Defaults to {DEFAULT_DOWNLOAD_DIR}.",
    )
    parser.add_argument("--quality", help="Only try this quality or resolution, for example 4K, 2160p, 1080p, 720p.")
    parser.add_argument("--poll-interval", type=float, help="Seconds between AllDebrid status checks.")
    parser.add_argument(
        "--refresh",
        action="append",
        choices=("plex", "jellyfin"),
        default=[],
        help="Refresh a media server library after each successful download. May be passed more than once.",
    )
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
