import pytest

from alldebrid_downloader.api import (
    AllDebridAPI,
    AllDebridError,
    DirectUnlock,
    MagnetFile,
    MagnetStatus,
)


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []
        self.headers = {}

    def post(self, url, data=None, timeout=None):
        self.calls.append(("post", url, data, timeout))
        return FakeResponse(self.payloads.pop(0))


def test_upload_magnet_returns_uploaded_id():
    session = FakeSession(
        [
            {
                "status": "success",
                "data": {
                    "magnets": [
                        {
                            "magnet": "magnet:?xt=urn:btih:abc",
                            "hash": "abc",
                            "name": "Ubuntu ISO",
                            "id": 123,
                        }
                    ]
                },
            }
        ]
    )
    api = AllDebridAPI("secret", session=session)

    result = api.upload_magnet("magnet:?xt=urn:btih:abc")

    assert result.id == 123
    assert result.name == "Ubuntu ISO"
    assert session.headers["Authorization"] == "Bearer secret"


def test_upload_magnet_returns_ready_flag():
    session = FakeSession(
        [
            {
                "status": "success",
                "data": {
                    "magnets": [
                        {
                            "hash": "abc",
                            "name": "Cached Movie",
                            "id": 123,
                            "ready": True,
                        }
                    ]
                },
            }
        ]
    )
    api = AllDebridAPI("secret", session=session)

    result = api.upload_magnet("magnet:?xt=urn:btih:abc")

    assert result.ready is True


def test_status_parser_handles_completed_magnet():
    session = FakeSession(
        [
            {
                "status": "success",
                "data": {
                    "magnets": {
                        "id": 123,
                        "status": "Ready",
                        "statusCode": 4,
                        "filename": "Ubuntu ISO",
                        "size": 1024,
                        "downloaded": 1024,
                    }
                },
            }
        ]
    )
    api = AllDebridAPI("secret", session=session)

    status = api.magnet_status(123)

    assert status == MagnetStatus(
        id=123,
        status="Ready",
        status_code=4,
        name="Ubuntu ISO",
        size=1024,
        downloaded=1024,
    )
    assert status.is_ready


def test_magnet_files_flattens_nested_file_response():
    session = FakeSession(
        [
            {
                "status": "success",
                "data": {
                    "files": [
                        {
                            "n": "Folder",
                            "e": [
                                {
                                    "n": "movie.mkv",
                                    "s": 4096,
                                    "l": "https://alldebrid.example/download",
                                }
                            ],
                        }
                    ]
                },
            }
        ]
    )
    api = AllDebridAPI("secret", session=session)

    files = api.magnet_files(123)

    assert files == [
        MagnetFile(
            name="movie.mkv",
            size=4096,
            link="https://alldebrid.example/download",
            path="Folder/movie.mkv",
        )
    ]


def test_magnet_files_uses_array_id_and_parses_official_response():
    session = FakeSession(
        [
            {
                "status": "success",
                "data": {
                    "magnets": [
                        {
                            "id": 123,
                            "files": [
                                {
                                    "n": "Folder",
                                    "e": [
                                        {
                                            "n": "movie.mkv",
                                            "s": 4096,
                                            "l": "https://alldebrid.example/download",
                                        }
                                    ],
                                }
                            ],
                        }
                    ]
                },
            }
        ]
    )
    api = AllDebridAPI("secret", session=session)

    files = api.magnet_files(123)

    assert session.calls[0][2] == [("id[]", 123)]
    assert files == [
        MagnetFile(
            name="movie.mkv",
            size=4096,
            link="https://alldebrid.example/download",
            path="Folder/movie.mkv",
        )
    ]


def test_unlock_direct_link_returns_download_url():
    session = FakeSession(
        [
            {
                "status": "success",
                "data": {
                    "link": "https://download.example/file.mkv",
                    "filename": "file.mkv",
                    "filesize": 2048,
                },
            }
        ]
    )
    api = AllDebridAPI("secret", session=session)

    unlock = api.unlock_link("https://host.example/file")

    assert unlock == DirectUnlock(
        link="https://download.example/file.mkv",
        filename="file.mkv",
        filesize=2048,
        delayed_id=None,
    )


def test_unlock_direct_link_supports_delayed_response():
    session = FakeSession(
        [
            {
                "status": "success",
                "data": {
                    "delayed": 77,
                    "filename": "file.mkv",
                    "filesize": 2048,
                },
            },
            {
                "status": "success",
                "data": {
                    "status": 2,
                    "link": "https://download.example/file.mkv",
                },
            },
        ]
    )
    api = AllDebridAPI("secret", session=session)

    unlock = api.unlock_link("https://host.example/file")
    delayed = api.delayed_link(unlock.delayed_id)

    assert unlock.delayed_id == 77
    assert delayed.link == "https://download.example/file.mkv"


def test_api_error_raises_readable_exception():
    session = FakeSession(
        [
            {
                "status": "error",
                "error": {
                    "code": "AUTH_BAD_APIKEY",
                    "message": "Bad API key",
                },
            }
        ]
    )
    api = AllDebridAPI("secret", session=session)

    with pytest.raises(AllDebridError, match="AUTH_BAD_APIKEY: Bad API key"):
        api.unlock_link("https://host.example/file")
