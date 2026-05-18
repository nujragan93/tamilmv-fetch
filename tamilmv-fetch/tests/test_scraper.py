from __future__ import annotations

import json
from io import StringIO

import pytest

from tamilmvbot import scraper


LISTING_HTML = """
<html>
  <body>
    <div class="ipsType_break ipsContained">
      <a href="/topic/1-movie-one/">Movie One HD</a>
    </div>
    <div class="ipsType_break ipsContained">
      <a href="https://example.test/topic/2-movie-two/">Movie Two</a>
    </div>
    <div class="ipsType_break ipsContained">
      <a href="/topic/3-movie-three/">Movie Three UHD</a>
    </div>
    <div class="ipsType_break ipsContained">
      <a href="/topic/3b-movie-three/">Movie Three WEB-DL</a>
    </div>
    <div class="ipsType_break ipsContained">
      <a href="/topic/4-movie-four/">Movie Four PREDVD</a>
    </div>
    <div class="ipsType_break ipsContained">
      <a href="/topic/5-movie-five/">Movie Five HQ</a>
    </div>
    <div class="ipsType_break ipsContained">
      <a href="/topic/6-movie-six/">Movie Six HQueue</a>
    </div>
  </body>
</html>
"""


DETAIL_HTML = """
<html>
  <body>
    <h1>Movie One Full Topic Title</h1>
    <a href="magnet:?xt=urn:btih:abc&dn=Movie%20One%204K.mkv">Magnet 1</a>
    <a href="magnet:?xt=urn:btih:abc&amp;dn=Movie%20One%204K.mkv">Duplicate Magnet</a>
    <a href="magnet:?xt=urn:btih:def&dn=Movie%20One%201080p.mkv">Magnet 2</a>
    <a data-fileext="torrent" href="/download/movie.torrent">Torrent</a>
  </body>
</html>
"""


class FakeResponse:
    def __init__(self, text: str, status_code: int = 200) -> None:
        self.text = text
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, responses: dict[str, FakeResponse]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, float | None]] = []

    def get(self, url: str, *, headers=None, timeout=None):
        self.calls.append((url, timeout))
        response = self.responses[url]
        response.raise_for_status()
        return response


def test_parse_listing_excludes_predvd_and_hq_titles():
    entries = scraper.parse_listing(LISTING_HTML, "https://example.test", limit=15)

    assert entries == [
        {
            "title": "Movie One HD",
            "page_url": "https://example.test/topic/1-movie-one/",
        },
        {
            "title": "Movie Two",
            "page_url": "https://example.test/topic/2-movie-two/",
        },
        {
            "title": "Movie Three UHD",
            "page_url": "https://example.test/topic/3-movie-three/",
        },
        {
            "title": "Movie Three WEB-DL",
            "page_url": "https://example.test/topic/3b-movie-three/",
        },
        {
            "title": "Movie Six HQueue",
            "page_url": "https://example.test/topic/6-movie-six/",
        },
    ]


def test_parse_listing_filters_by_title_contains_match_before_limit():
    entries = scraper.parse_listing(LISTING_HTML, "https://example.test", limit=1, title_filter="three")

    assert entries == [
        {
            "title": "Movie Three UHD",
            "page_url": "https://example.test/topic/3-movie-three/",
        },
        {
            "title": "Movie Three WEB-DL",
            "page_url": "https://example.test/topic/3b-movie-three/",
        }
    ]


def test_parse_movie_details_returns_one_result_per_unique_magnet_and_ignores_torrents():
    details = scraper.parse_movie_details(DETAIL_HTML, "Movie One HD")

    assert details == [
        {
            "title": "Movie One HD",
            "quality": "4K",
            "magnet_link": "magnet:?xt=urn:btih:abc&dn=Movie%20One%204K.mkv",
        },
        {
            "title": "Movie One HD",
            "quality": "1080p",
            "magnet_link": "magnet:?xt=urn:btih:def&dn=Movie%20One%201080p.mkv",
        },
    ]


def test_parse_movie_details_adds_quality_description_from_title():
    details = scraper.parse_movie_details(DETAIL_HTML, "Movie One 4K 2160p 1080p 720p WEB-DL")

    assert details[0] == {
        "title": "Movie One 4K 2160p 1080p 720p WEB-DL",
        "quality": "4K",
        "magnet_link": "magnet:?xt=urn:btih:abc&dn=Movie%20One%204K.mkv",
    }


def test_scrape_skips_failed_or_magnetless_detail_pages(caplog):
    session = FakeSession(
        {
            "https://example.test": FakeResponse(LISTING_HTML),
            "https://example.test/topic/1-movie-one/": FakeResponse(DETAIL_HTML),
            "https://example.test/topic/2-movie-two/": FakeResponse("<html><h1>No magnets</h1></html>"),
            "https://example.test/topic/3-movie-three/": FakeResponse("<html><h1>No magnets</h1></html>"),
            "https://example.test/topic/6-movie-six/": FakeResponse("<html><h1>No magnets</h1></html>"),
        }
    )

    results = scraper.scrape("https://example.test", limit=15, timeout=9, session=session)

    assert results == [
        {
            "title": "Movie One HD",
            "quality": "4K",
            "magnet_link": "magnet:?xt=urn:btih:abc&dn=Movie%20One%204K.mkv",
        },
        {
            "title": "Movie One HD",
            "quality": "1080p",
            "magnet_link": "magnet:?xt=urn:btih:def&dn=Movie%20One%201080p.mkv",
        }
    ]
    assert ("https://example.test", 9) in session.calls
    assert ("https://example.test/topic/2-movie-two/", 9) in session.calls
    assert ("https://example.test/topic/4-movie-four/", 9) not in session.calls
    assert ("https://example.test/topic/5-movie-five/", 9) not in session.calls
    assert "Skipping" in caplog.text


def test_scrape_title_filter_fetches_only_matching_listing_entries():
    session = FakeSession(
        {
            "https://example.test/index.php?/search/&q=three&type=forums_topic": FakeResponse(LISTING_HTML),
            "https://example.test/topic/3-movie-three/": FakeResponse(DETAIL_HTML),
            "https://example.test/topic/3b-movie-three/": FakeResponse("<html><h1>No magnets</h1></html>"),
        }
    )

    results = scraper.scrape("https://example.test", limit=15, timeout=9, title_filter="three", session=session)

    assert results == [
        {
            "title": "Movie Three UHD",
            "quality": "4K",
            "magnet_link": "magnet:?xt=urn:btih:abc&dn=Movie%20One%204K.mkv",
        },
        {
            "title": "Movie Three UHD",
            "quality": "1080p",
            "magnet_link": "magnet:?xt=urn:btih:def&dn=Movie%20One%201080p.mkv",
        }
    ]
    assert ("https://example.test/topic/1-movie-one/", 9) not in session.calls
    assert ("https://example.test/topic/2-movie-two/", 9) not in session.calls
    assert ("https://example.test", 9) not in session.calls


def test_scrape_title_filter_silently_skips_magnetless_matches(caplog):
    session = FakeSession(
        {
            "https://example.test/index.php?/search/&q=three&type=forums_topic": FakeResponse(LISTING_HTML),
            "https://example.test/topic/3-movie-three/": FakeResponse("<html><h1>No magnets</h1></html>"),
            "https://example.test/topic/3b-movie-three/": FakeResponse("<html><h1>No magnets</h1></html>"),
        }
    )

    results = scraper.scrape("https://example.test", limit=1, timeout=9, title_filter="three", session=session)

    assert results == []
    assert "no magnet links found" not in caplog.text


def test_main_writes_magnet_only_json(monkeypatch):
    stdout = StringIO()
    stderr = StringIO()

    monkeypatch.setattr(
        scraper,
        "scrape",
        lambda url, limit, timeout, title_filter: [
            {
                "title": "Movie One HD",
                "quality": "HD",
                "magnet_link": "magnet:?xt=urn:btih:abc",
            }
        ],
    )

    result = scraper.main(
        ["--url", "https://example.test", "--limit", "1", "--timeout", "3", "--title", "one", "--pretty"],
        stdout=stdout,
        stderr=stderr,
    )

    assert result == 0
    assert json.loads(stdout.getvalue()) == [
        {
            "title": "Movie One HD",
            "quality": "HD",
            "magnet_link": "magnet:?xt=urn:btih:abc",
        }
    ]
    assert "page_url" not in stdout.getvalue()
    assert "magnet_links" not in stdout.getvalue()
    assert "torrent" not in stdout.getvalue().lower()
    assert stderr.getvalue() == ""
