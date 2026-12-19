"""Download clients (qBittorrent, SABnzbd, Transmission) behind one set of tools."""

from typing import Annotated, Any, Protocol

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from promptarr.access import DESTRUCTIVE, READ, WRITE, Tool
from promptarr.api import TIMEOUT, check, request_json, send
from promptarr.config import QBittorrentSettings, SabnzbdSettings, Settings, TransmissionSettings


class DownloadClient(Protocol):
    name: str
    http: httpx.AsyncClient

    async def overview(self) -> dict[str, Any]: ...
    async def pause(self, ids: list[str]) -> None: ...
    async def resume(self, ids: list[str]) -> None: ...
    async def remove(self, ids: list[str], delete_files: bool) -> None: ...


def _item(
    id: str,
    name: str,
    state: str,
    progress: float,
    size: int,
    left: int,
    eta: int | None,
    down: int | None,
    up: int | None,
    category: str | None,
) -> dict[str, Any]:
    return {
        "id": id,
        "name": name,
        "state": state,
        "progress": round(progress, 1),
        "size": size,
        "size_left": left,
        "eta_seconds": eta,
        "download_speed": down,
        "upload_speed": up,
        "category": category,
    }


class QBittorrent:
    name = "qbittorrent"
    INFINITE_ETA = 8640000

    def __init__(self, settings: QBittorrentSettings):
        self.settings = settings
        self.http = httpx.AsyncClient(base_url=f"{settings.url}/api/v2", timeout=TIMEOUT)

    async def _login(self) -> None:
        if not self.settings.username:
            return  # The WebUI lets trusted networks in without a login.
        response = check(
            await send(
                self.http,
                "qBittorrent",
                "POST",
                "/auth/login",
                data={"username": self.settings.username, "password": self.settings.password or ""},
            ),
            "qBittorrent",
        )
        if response.text.strip() != "Ok.":
            raise ToolError("qBittorrent: login failed, check QBITTORRENT_USERNAME and QBITTORRENT_PASSWORD")

    async def _call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        response = await send(self.http, "qBittorrent", method, path, **kwargs)
        if response.status_code == 403:  # Not logged in yet, or the session expired.
            await self._login()
            response = await send(self.http, "qBittorrent", method, path, **kwargs)
        return check(response, "qBittorrent")

    async def _action(self, new: str, old: str, data: dict[str, str]) -> None:
        # qBittorrent 5 renamed pause/resume to stop/start; older versions only know the old names.
        try:
            await self._call("POST", f"/torrents/{new}", data=data)
        except ToolError as exc:
            if " 404:" not in str(exc):
                raise
            await self._call("POST", f"/torrents/{old}", data=data)

    async def overview(self) -> dict[str, Any]:
        torrents = (await self._call("GET", "/torrents/info")).json()
        transfer = (await self._call("GET", "/transfer/info")).json()
        return {
            "download_speed": transfer.get("dl_info_speed"),
            "upload_speed": transfer.get("up_info_speed"),
            "items": [
                _item(
                    t["hash"],
                    t["name"],
                    t["state"],
                    t["progress"] * 100,
                    t["size"],
                    t["amount_left"],
                    None if t["eta"] >= self.INFINITE_ETA else t["eta"],
                    t["dlspeed"],
                    t["upspeed"],
                    t.get("category") or None,
                )
                for t in torrents
            ],
        }

    async def pause(self, ids: list[str]) -> None:
        await self._action("stop", "pause", {"hashes": "|".join(ids)})

    async def resume(self, ids: list[str]) -> None:
        await self._action("start", "resume", {"hashes": "|".join(ids)})

    async def remove(self, ids: list[str], delete_files: bool) -> None:
        await self._call(
            "POST", "/torrents/delete", data={"hashes": "|".join(ids), "deleteFiles": str(delete_files).lower()}
        )


class Sabnzbd:
    name = "sabnzbd"

    def __init__(self, settings: SabnzbdSettings):
        self.http = httpx.AsyncClient(
            base_url=settings.url, params={"apikey": settings.api_key, "output": "json"}, timeout=TIMEOUT
        )

    async def _api(self, **params: str) -> dict[str, Any]:
        result = await request_json(self.http, "SABnzbd", "GET", "/api", params=params)
        if isinstance(result, dict) and result.get("status") is False:
            raise ToolError(f"SABnzbd: {result.get('error', 'request failed')}")
        return result

    async def overview(self) -> dict[str, Any]:
        queue = (await self._api(mode="queue"))["queue"]
        return {
            "download_speed": int(float(queue.get("kbpersec", 0)) * 1024),
            "paused": queue.get("paused"),
            "items": [
                _item(
                    s["nzo_id"],
                    s["filename"],
                    s["status"],
                    float(s.get("percentage", 0)),
                    int(float(s.get("mb", 0)) * 1024**2),
                    int(float(s.get("mbleft", 0)) * 1024**2),
                    _seconds(s.get("timeleft")),
                    None,
                    None,
                    s.get("cat"),
                )
                for s in queue.get("slots", [])
            ],
        }

    async def pause(self, ids: list[str]) -> None:
        await self._api(mode="queue", name="pause", value=",".join(ids))

    async def resume(self, ids: list[str]) -> None:
        await self._api(mode="queue", name="resume", value=",".join(ids))

    async def remove(self, ids: list[str], delete_files: bool) -> None:
        await self._api(mode="queue", name="delete", value=",".join(ids), del_files="1" if delete_files else "0")


def _seconds(timeleft: str | None) -> int | None:
    """SABnzbd reports time left as "H:MM:SS", or "D:HH:MM:SS" past a day; "0:00:00" when it has no estimate."""
    if not timeleft:
        return None
    total = 0
    for part, unit in zip(reversed(timeleft.split(":")), (1, 60, 3600, 86400), strict=False):
        total += int(part) * unit
    return total or None


class Transmission:
    name = "transmission"
    SESSION_HEADER = "X-Transmission-Session-Id"
    STATES = ["stopped", "check pending", "checking", "download pending", "downloading", "seed pending", "seeding"]
    FIELDS = [
        "hashString",
        "name",
        "status",
        "percentDone",
        "totalSize",
        "leftUntilDone",
        "eta",
        "rateDownload",
        "rateUpload",
        "labels",
        "error",
        "errorString",
    ]

    def __init__(self, settings: TransmissionSettings):
        auth = (settings.username, settings.password or "") if settings.username else None
        self.url = settings.url  # Posted to as is: httpx would add a trailing slash to an empty path.
        self.http = httpx.AsyncClient(base_url=settings.url, auth=auth, timeout=TIMEOUT)

    async def _rpc(self, method: str, **arguments: Any) -> dict[str, Any]:
        body = {"method": method, "arguments": arguments}
        response = await send(self.http, "Transmission", "POST", self.url, json=body)
        if response.status_code == 409:  # CSRF handshake: repeat with the session id it hands out.
            self.http.headers[self.SESSION_HEADER] = response.headers.get(self.SESSION_HEADER, "")
            response = await send(self.http, "Transmission", "POST", self.url, json=body)
        result = check(response, "Transmission").json()
        if result.get("result") != "success":
            raise ToolError(f"Transmission: {method} failed: {result.get('result')}")
        return result.get("arguments", {})

    async def overview(self) -> dict[str, Any]:
        torrents = (await self._rpc("torrent-get", fields=self.FIELDS))["torrents"]
        stats = await self._rpc("session-stats")
        items = []
        for t in torrents:
            item = _item(
                t["hashString"],
                t["name"],
                self.STATES[t["status"]] if t["status"] < len(self.STATES) else "unknown",
                t["percentDone"] * 100,
                t["totalSize"],
                t["leftUntilDone"],
                t["eta"] if t["eta"] >= 0 else None,
                t["rateDownload"],
                t["rateUpload"],
                ", ".join(t.get("labels") or []) or None,
            )
            if t.get("error"):
                item["error"] = t.get("errorString")
            items.append(item)
        return {"download_speed": stats.get("downloadSpeed"), "upload_speed": stats.get("uploadSpeed"), "items": items}

    async def pause(self, ids: list[str]) -> None:
        await self._rpc("torrent-stop", ids=ids)

    async def resume(self, ids: list[str]) -> None:
        await self._rpc("torrent-start", ids=ids)

    async def remove(self, ids: list[str], delete_files: bool) -> None:
        await self._rpc("torrent-remove", ids=ids, **{"delete-local-data": delete_files})


def build_clients(settings: Settings) -> dict[str, DownloadClient]:
    clients: list[DownloadClient] = []
    if settings.qbittorrent:
        clients.append(QBittorrent(settings.qbittorrent))
    if settings.sabnzbd:
        clients.append(Sabnzbd(settings.sabnzbd))
    if settings.transmission:
        clients.append(Transmission(settings.transmission))
    return {c.name: c for c in clients}


def register(tool: Tool, clients: dict[str, DownloadClient]) -> None:
    names = ", ".join(clients)
    ClientName = Annotated[str, Field(description=f"One of: {names}")]
    Ids = Annotated[list[str], Field(min_length=1, description="Item ids from downloads_list")]

    def pick(client: str) -> DownloadClient:
        if client not in clients:
            raise ToolError(f"Unknown download client {client!r}; configured: {names}")
        return clients[client]

    @tool(
        name="downloads_list",
        annotations=READ,
        description=f"Downloads and transfer speeds in the download clients ({names}). Speeds are bytes per second.",
    )
    async def list_downloads(client: ClientName | None = None) -> dict[str, Any]:
        selected = [pick(client)] if client else list(clients.values())
        result: dict[str, Any] = {}
        for c in selected:
            try:
                result[c.name] = await c.overview()
            except ToolError as exc:  # One client being down shouldn't hide the others.
                result[c.name] = {"error": str(exc)}
        return result

    @tool(name="downloads_pause", annotations=WRITE, description="Pause downloads in a download client.")
    async def pause(client: ClientName, ids: Ids) -> dict[str, Any]:
        await pick(client).pause(ids)
        return {"client": client, "paused": ids}

    @tool(name="downloads_resume", annotations=WRITE, description="Resume paused downloads in a download client.")
    async def resume(client: ClientName, ids: Ids) -> dict[str, Any]:
        await pick(client).resume(ids)
        return {"client": client, "resumed": ids}

    @tool(
        name="downloads_remove",
        annotations=DESTRUCTIVE,
        description=(
            "Remove downloads from a download client. delete_files=True also deletes the downloaded data. "
            "For anything Radarr or Sonarr grabbed, prefer radarr_queue_remove or sonarr_queue_remove."
        ),
    )
    async def remove(client: ClientName, ids: Ids, delete_files: bool = False) -> dict[str, Any]:
        await pick(client).remove(ids, delete_files)
        return {"client": client, "removed": ids, "files_deleted": delete_files}
