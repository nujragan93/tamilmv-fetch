from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import requests


API_BASE = "https://api.alldebrid.com"


class AllDebridError(RuntimeError):
    pass


@dataclass(frozen=True)
class UploadedMagnet:
    id: int
    name: str
    hash: str | None = None
    ready: bool | None = None


@dataclass(frozen=True)
class MagnetStatus:
    id: int
    status: str
    status_code: int | None
    name: str
    size: int | None = None
    downloaded: int | None = None

    @property
    def is_ready(self) -> bool:
        return self.status.lower() in {"ready", "completed", "complete"} or self.status_code == 4

    @property
    def is_failed(self) -> bool:
        return self.status.lower() in {"error", "failed", "dead"} or self.status_code in {7, 8, 9, 10}


@dataclass(frozen=True)
class MagnetFile:
    name: str
    size: int | None
    link: str
    path: str


@dataclass(frozen=True)
class DirectUnlock:
    link: str | None
    filename: str | None = None
    filesize: int | None = None
    delayed_id: int | None = None


class AllDebridAPI:
    def __init__(
        self,
        api_key: str,
        *,
        session: requests.Session | None = None,
        timeout: int = 30,
    ) -> None:
        if not api_key:
            raise ValueError("ALLDEBRID_API_KEY is required.")
        self.session = session or requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {api_key}"})
        self.timeout = timeout

    def upload_magnet(self, magnet: str) -> UploadedMagnet:
        data = self._post("/v4/magnet/upload", {"magnets[]": magnet})
        magnets = data.get("magnets") or []
        if not magnets:
            raise AllDebridError("AllDebrid did not return a magnet id.")
        first = magnets[0]
        if first.get("error"):
            raise self._error_from_payload(first)
        return UploadedMagnet(
            id=int(first["id"]),
            name=first.get("name") or first.get("filename") or magnet,
            hash=first.get("hash"),
            ready=_optional_bool(first.get("ready")),
        )

    def magnet_status(self, magnet_id: int) -> MagnetStatus:
        data = self._post("/v4.1/magnet/status", {"id": magnet_id})
        payload = data.get("magnets", data)
        if isinstance(payload, list):
            payload = payload[0] if payload else {}
        if isinstance(payload, dict) and str(magnet_id) in payload:
            payload = payload[str(magnet_id)]
        if not isinstance(payload, dict):
            raise AllDebridError("Unexpected magnet status response.")
        return MagnetStatus(
            id=int(payload.get("id", magnet_id)),
            status=str(payload.get("status") or payload.get("statusText") or "unknown"),
            status_code=_optional_int(payload.get("statusCode")),
            name=payload.get("filename") or payload.get("name") or str(magnet_id),
            size=_optional_int(payload.get("size")),
            downloaded=_optional_int(payload.get("downloaded")),
        )

    def magnet_files(self, magnet_id: int) -> list[MagnetFile]:
        data = self._post("/v4/magnet/files", [("id[]", magnet_id)])
        files = data.get("files")
        if files is None:
            magnets = data.get("magnets") or []
            if isinstance(magnets, dict):
                magnets = list(magnets.values())
            matching = [
                magnet for magnet in magnets
                if _optional_int(magnet.get("id")) == magnet_id
            ]
            magnet = matching[0] if matching else magnets[0] if magnets else {}
            files = magnet.get("files", [])
        return list(_flatten_files(files))

    def unlock_link(self, link: str) -> DirectUnlock:
        data = self._post("/v4/link/unlock", {"link": link})
        return DirectUnlock(
            link=data.get("link"),
            filename=data.get("filename"),
            filesize=_optional_int(data.get("filesize") or data.get("size")),
            delayed_id=_optional_int(data.get("delayed") or data.get("delayed_id")),
        )

    def delayed_link(self, delayed_id: int) -> DirectUnlock:
        data = self._post("/v4/link/delayed", {"id": delayed_id})
        return DirectUnlock(
            link=data.get("link"),
            filename=data.get("filename"),
            filesize=_optional_int(data.get("filesize") or data.get("size")),
            delayed_id=delayed_id if not data.get("link") else None,
        )

    def _post(self, path: str, data: dict[str, Any] | list[tuple[str, Any]]) -> dict[str, Any]:
        response = self.session.post(f"{API_BASE}{path}", data=data, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        if payload.get("status") == "error":
            raise self._error_from_payload(payload)
        if payload.get("status") != "success":
            raise AllDebridError(f"Unexpected AllDebrid response: {payload!r}")
        return payload.get("data") or {}

    @staticmethod
    def _error_from_payload(payload: dict[str, Any]) -> AllDebridError:
        error = payload.get("error") or {}
        code = error.get("code") or "ALLDEBRID_ERROR"
        message = error.get("message") or "AllDebrid request failed."
        return AllDebridError(f"{code}: {message}")


def _flatten_files(items: Iterable[dict[str, Any]], prefix: str = "") -> Iterable[MagnetFile]:
    for item in items:
        name = item.get("n") or item.get("name") or item.get("filename") or "download"
        path = f"{prefix}/{name}" if prefix else name
        children = item.get("e") or item.get("files")
        if children:
            yield from _flatten_files(children, path)
            continue
        link = item.get("l") or item.get("link")
        if link:
            yield MagnetFile(
                name=PathlessName(name),
                size=_optional_int(item.get("s") or item.get("size")),
                link=link,
                path=path,
            )


def PathlessName(name: str) -> str:
    return str(name).replace("/", "_")


def _optional_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    if isinstance(value, int):
        return bool(value)
    return None
