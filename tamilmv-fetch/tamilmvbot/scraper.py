from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import sys
from collections.abc import Iterable
from html.parser import HTMLParser
from typing import TextIO
from urllib.parse import parse_qs, quote_plus, unquote_plus, urljoin, urlsplit, urlunsplit

import requests


DEFAULT_URL = "https://www.1tamilmv.fi"
DEFAULT_LIMIT = 15
DEFAULT_TIMEOUT = 15.0
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)
MAGNET_PATTERN = re.compile(r"magnet:\?[^\"'<>\s]+")
EXCLUDED_QUALITY_PATTERN = re.compile(r"(?<![A-Z0-9])(?:PREDVD|HQ)(?![A-Z0-9])", re.IGNORECASE)
QUALITY_DESCRIPTION_PATTERN = re.compile(r"(?<![A-Z0-9])(?:4K|2160P|1080P|720P|480P|UHD|HD)(?![A-Z0-9])", re.IGNORECASE)

logger = logging.getLogger(__name__)


def parse_listing(
    html: str,
    base_url: str,
    *,
    limit: int = DEFAULT_LIMIT,
    title_filter: str | None = None,
) -> list[dict[str, str]]:
    parsed = _ParsedHtml.from_html(html)
    candidates = _listing_candidates(parsed)
    entries: list[dict[str, str]] = []
    seen: set[str] = set()

    for anchor in candidates:
        href = anchor.get("href")
        title = anchor.get_text(" ", strip=True)
        if not href or not title or href.startswith("magnet:"):
            continue
        if not _title_matches(title, title_filter):
            continue
        page_url = _clean_topic_url(urljoin(base_url, href))
        if page_url in seen:
            continue
        seen.add(page_url)
        entries.append({"title": title, "page_url": page_url})
        if title_filter is None and len(entries) >= limit:
            break

    return entries


def parse_movie_details(page_html: str, title: str) -> list[dict[str, object]]:
    parsed = _ParsedHtml.from_html(page_html)
    magnet_links = _dedupe(_magnet_links(parsed, page_html))
    if not magnet_links:
        return None
    return [
        {
            "title": title,
            "quality": _quality_description(_magnet_display_name(magnet_link) or title),
            "magnet_link": magnet_link,
        }
        for magnet_link in magnet_links
    ]


def fetch_listing(
    base_url: str,
    *,
    limit: int = DEFAULT_LIMIT,
    timeout: float = DEFAULT_TIMEOUT,
    title_filter: str | None = None,
    session: requests.Session | None = None,
) -> list[dict[str, str]]:
    http = session or requests.Session()
    response = http.get(_listing_url(base_url, title_filter), headers=_headers(), timeout=timeout)
    response.raise_for_status()
    return parse_listing(response.text, base_url, limit=limit, title_filter=title_filter)


def fetch_movie_details(
    page_url: str,
    title: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> dict[str, object] | None:
    http = session or requests.Session()
    response = http.get(page_url, headers=_headers(), timeout=timeout)
    response.raise_for_status()
    return parse_movie_details(response.text, title)


def scrape(
    base_url: str,
    *,
    limit: int = DEFAULT_LIMIT,
    timeout: float = DEFAULT_TIMEOUT,
    title_filter: str | None = None,
    session: requests.Session | None = None,
) -> list[dict[str, object]]:
    http = session or requests.Session()
    listing = fetch_listing(base_url, limit=limit, timeout=timeout, title_filter=title_filter, session=http)
    results: list[dict[str, object]] = []

    for entry in listing:
        page_url = entry["page_url"]
        try:
            details = fetch_movie_details(page_url, entry["title"], timeout=timeout, session=http)
        except Exception as exc:
            logger.warning("Skipping %s: %s", page_url, exc)
            continue
        if not details:
            if title_filter is None:
                logger.warning("Skipping %s: no magnet links found", page_url)
            continue
        results.extend(details)

    return results


def main(
    argv: list[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    _load_dotenv_if_available()
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    args = _parser().parse_args(argv)

    logging.basicConfig(level=logging.WARNING, stream=err, format="%(levelname)s: %(message)s")

    try:
        results = scrape(args.url, limit=args.limit, timeout=args.timeout, title_filter=args.title)
    except Exception as exc:
        print(f"error: {exc}", file=err)
        return 1

    json.dump(results, out, indent=2 if args.pretty else None)
    out.write("\n")
    return 0


def _parser() -> argparse.ArgumentParser:
    default_url = os.getenv("TAMILMV_URL", DEFAULT_URL)
    parser = argparse.ArgumentParser(description="Scrape movie titles and magnet links as JSON.")
    parser.add_argument("--url", default=default_url, help=f"Listing URL to scrape. Defaults to {DEFAULT_URL}.")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Maximum listing items to inspect.")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="HTTP timeout in seconds.")
    parser.add_argument("--title", help="Only return release titles containing this text.")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output.")
    return parser


def _headers() -> dict[str, str]:
    return {"User-Agent": USER_AGENT}


def _listing_url(base_url: str, title_filter: str | None) -> str:
    if not title_filter:
        return base_url
    search_url = urljoin(base_url, "/index.php?/search/")
    return f"{search_url}&q={quote_plus(title_filter)}&type=forums_topic"


def _clean_topic_url(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path
    query = parts.query
    for marker in ("&do=", "?do="):
        if marker in query:
            query = query.split(marker, 1)[0]
    return urlunsplit((parts.scheme, parts.netloc, path, query, ""))


def _title_matches(title: str, title_filter: str | None) -> bool:
    if EXCLUDED_QUALITY_PATTERN.search(title):
        return False
    if title_filter and title_filter.casefold() not in title.casefold():
        return False
    return True


def _quality_description(title: str) -> str:
    qualities: list[str] = []
    seen: set[str] = set()
    for match in QUALITY_DESCRIPTION_PATTERN.finditer(title):
        quality = _normalize_quality(match.group(0))
        if quality in seen:
            continue
        seen.add(quality)
        qualities.append(quality)
    return ", ".join(qualities)


def _normalize_quality(value: str) -> str:
    upper = value.upper()
    if upper == "4K":
        return "4K"
    if upper in {"HD", "UHD"}:
        return upper
    return upper[:-1] + "p"


def _magnet_display_name(magnet_link: str) -> str:
    query = urlsplit(magnet_link).query
    values = parse_qs(query).get("dn")
    if not values:
        return ""
    return unquote_plus(values[0])


def _listing_candidates(parsed: "_ParsedHtml") -> list["_Anchor"]:
    primary = [anchor for anchor in parsed.anchors if anchor.in_primary_container]
    if primary:
        return primary
    return [
        anchor
        for anchor in parsed.anchors
        if "/topic/" in anchor.href or "topic" in " ".join(anchor.classes)
    ]


def _magnet_links(parsed: "_ParsedHtml", html: str) -> Iterable[str]:
    for anchor in parsed.anchors:
        if anchor.href.startswith("magnet:"):
            yield anchor.href
    yield from MAGNET_PATTERN.findall(html)


def _dedupe(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        value = html.unescape(value)
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _load_dotenv_if_available() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()


class _Anchor:
    def __init__(self, href: str, text: str, classes: list[str], in_primary_container: bool) -> None:
        self.href = href
        self.text = text
        self.classes = classes
        self.in_primary_container = in_primary_container

    def get(self, key: str, default=None):
        if key == "href":
            return self.href
        if key == "class":
            return self.classes
        return default

    def get_text(self, separator: str = " ", strip: bool = False) -> str:
        text = separator.join(self.text.split()) if separator else self.text
        return text.strip() if strip else text


class _ParsedHtml(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[_Anchor] = []
        self.heading = ""
        self.page_title = ""
        self._div_stack: list[bool] = []
        self._primary_depth = 0
        self._current_anchor: dict[str, object] | None = None
        self._current_heading: list[str] | None = None
        self._current_title: list[str] | None = None

    @classmethod
    def from_html(cls, html: str) -> "_ParsedHtml":
        parser = cls()
        parser.feed(html)
        parser.close()
        return parser

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {key: value or "" for key, value in attrs}
        if tag == "div":
            classes = _classes(attr_map.get("class", ""))
            is_primary = "ipsType_break" in classes and "ipsContained" in classes
            self._div_stack.append(is_primary)
            if is_primary:
                self._primary_depth += 1
        elif tag == "a":
            self._current_anchor = {
                "href": attr_map.get("href", ""),
                "classes": _classes(attr_map.get("class", "")),
                "text": [],
                "in_primary": self._primary_depth > 0,
            }
        elif tag == "h1":
            self._current_heading = []
        elif tag == "title":
            self._current_title = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self._div_stack:
            if self._div_stack.pop():
                self._primary_depth -= 1
        elif tag == "a" and self._current_anchor is not None:
            text = " ".join(self._current_anchor["text"]).strip()
            self.anchors.append(
                _Anchor(
                    str(self._current_anchor["href"]),
                    text,
                    list(self._current_anchor["classes"]),
                    bool(self._current_anchor["in_primary"]),
                )
            )
            self._current_anchor = None
        elif tag == "h1" and self._current_heading is not None:
            self.heading = " ".join(self._current_heading).strip()
            self._current_heading = None
        elif tag == "title" and self._current_title is not None:
            self.page_title = " ".join(self._current_title).strip()
            self._current_title = None

    def handle_data(self, data: str) -> None:
        if self._current_anchor is not None:
            self._current_anchor["text"].append(data)
        if self._current_heading is not None:
            self._current_heading.append(data)
        if self._current_title is not None:
            self._current_title.append(data)


def _classes(value: str) -> list[str]:
    return value.split()


if __name__ == "__main__":
    raise SystemExit(main())
