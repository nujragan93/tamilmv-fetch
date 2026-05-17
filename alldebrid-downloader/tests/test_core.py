from pathlib import Path

import pytest

from alldebrid_downloader.core import (
    DownloadItem,
    classify_link,
    safe_destination,
)


def test_classify_link_accepts_magnet_and_http_links():
    assert classify_link(" magnet:?xt=urn:btih:abc ") == "magnet"
    assert classify_link("https://example.com/file.zip") == "direct"
    assert classify_link("http://example.com/file.zip") == "direct"


def test_classify_link_rejects_unsupported_links():
    with pytest.raises(ValueError, match="magnet or HTTP"):
        classify_link("ftp://example.com/file.zip")


def test_safe_destination_avoids_overwriting_existing_files(tmp_path: Path):
    existing = tmp_path / "movie.mkv"
    existing.write_text("existing")

    destination = safe_destination(tmp_path, "movie.mkv")

    assert destination == tmp_path / "movie (1).mkv"


def test_download_item_uses_name_from_url_when_filename_missing():
    item = DownloadItem(url="https://example.com/folder/file.mkv?token=abc")

    assert item.filename == "file.mkv"
