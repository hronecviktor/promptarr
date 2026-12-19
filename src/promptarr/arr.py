"""Shared client and tools for the *arr v3 API (Radarr and Sonarr)."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Annotated, Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from promptarr.access import DESTRUCTIVE, READ, WRITE, Tool
from promptarr.api import TIMEOUT, request_json
from promptarr.config import ArrSettings


class ArrClient:
    def __init__(self, name: str, settings: ArrSettings):
        self.name = name
        self.default_root_folder = settings.root_folder
        self.http = httpx.AsyncClient(
            base_url=f"{settings.url}/api/v3",
            headers={"X-Api-Key": settings.api_key},
            timeout=TIMEOUT,
        )

    async def get(self, path: str, **params: Any) -> Any:
        return await request_json(self.http, self.name, "GET", path, params=_params(params))

    async def post(self, path: str, body: Any) -> Any:
        return await request_json(self.http, self.name, "POST", path, json=body)

    async def put(self, path: str, body: Any, **params: Any) -> Any:
        return await request_json(self.http, self.name, "PUT", path, json=body, params=_params(params))

    async def delete(self, path: str, **params: Any) -> Any:
        return await request_json(self.http, self.name, "DELETE", path, params=_params(params))

    async def command(self, name: str, **body: Any) -> dict[str, Any]:
        result = await self.post("/command", {"name": name, **body})
        return {"command": name, "command_id": result.get("id"), "status": result.get("status")}

    async def resolve_profile(self, profile_id: int | None) -> int:
        if profile_id is not None:
            return profile_id
        profiles = await self.get("/qualityprofile")
        return _only(self.name, "quality profile", "quality_profile_id", [(p["id"], p["name"]) for p in profiles])

    async def resolve_root_folder(self, path: str | None) -> str:
        if path is not None:
            return path
        if self.default_root_folder is not None:
            return self.default_root_folder
        folders = await self.get("/rootfolder")
        return _only(self.name, "root folder", "root_folder", [(f["path"], f["path"]) for f in folders])


def _params(params: dict[str, Any]) -> dict[str, Any]:
    # The *arr APIs expect lowercase booleans and ignore missing params.
    return {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in params.items() if v is not None}


def _only[T](service: str, what: str, argument: str, options: list[tuple[T, str]]) -> T:
    if len(options) == 1:
        return options[0][0]
    if not options:
        raise ToolError(f"{service} has no {what} set up")
    listed = ", ".join(f"{value!r} ({label})" if value != label else repr(value) for value, label in options)
    raise ToolError(f"{service} has several {what}s; pass {argument} as one of: {listed}")


def quality_name(item: dict[str, Any] | None) -> str | None:
    if not item:
        return None
    return item.get("quality", {}).get("quality", {}).get("name")


def queue_item(record: dict[str, Any]) -> dict[str, Any]:
    messages = [m for s in record.get("statusMessages", []) for m in s.get("messages", [])]
    return {
        "queue_id": record["id"],
        "title": record.get("title"),
        "status": record.get("status"),
        "tracked_state": record.get("trackedDownloadState"),
        "tracked_status": record.get("trackedDownloadStatus"),
        "quality": quality_name(record),
        "size": record.get("size"),
        "size_left": record.get("sizeleft"),
        "time_left": record.get("timeleft"),
        "protocol": record.get("protocol"),
        "download_client": record.get("downloadClient"),
        "download_id": record.get("downloadId"),
        "error": record.get("errorMessage"),
        "messages": messages or None,
    }


def default_range(start: str | None, end: str | None, days: int = 7) -> tuple[str, str]:
    first = date.fromisoformat(start) if start else date.today()
    last = date.fromisoformat(end) if end else first + timedelta(days=days)
    return first.isoformat(), last.isoformat()


def register_common_tools(
    tool: Tool,
    arr: ArrClient,
    prefix: str,
    *,
    queue_params: dict[str, Any],
    describe_queue_item: Callable[[dict[str, Any]], dict[str, Any]],
    missing_command: str,
) -> None:
    """Tools that work the same way in Radarr and Sonarr."""
    name = arr.name

    @tool(name=f"{prefix}_status", annotations=READ, description=f"{name} version and health warnings.")
    async def status() -> dict[str, Any]:
        system = await arr.get("/system/status")
        health = await arr.get("/health")
        return {
            "version": system.get("version"),
            "health": [{"type": h.get("type"), "source": h.get("source"), "message": h.get("message")} for h in health],
        }

    @tool(
        name=f"{prefix}_add_options",
        annotations=READ,
        description=f"Quality profiles and root folders in {name}, to pick from when adding.",
    )
    async def add_options() -> dict[str, Any]:
        profiles = await arr.get("/qualityprofile")
        folders = await arr.get("/rootfolder")
        return {
            "quality_profiles": [{"id": p["id"], "name": p["name"]} for p in profiles],
            "root_folders": [{"path": f["path"], "free_space": f.get("freeSpace")} for f in folders],
        }

    @tool(name=f"{prefix}_queue", annotations=READ, description=f"What {name} is downloading right now.")
    async def queue(
        limit: Annotated[int, Field(ge=1, le=500)] = 50,
    ) -> dict[str, Any]:
        page = await arr.get("/queue", page=1, pageSize=limit, **queue_params)
        records = page.get("records", [])
        return {
            "total": page.get("totalRecords", len(records)),
            "items": [describe_queue_item(r) for r in records],
        }

    @tool(
        name=f"{prefix}_queue_remove",
        annotations=DESTRUCTIVE,
        description=(
            f"Remove an item from the {name} queue. blocklist=True stops {name} from grabbing the same release again."
        ),
    )
    async def queue_remove(
        queue_id: int,
        remove_from_client: Annotated[bool, Field(description="Also delete it in the download client")] = True,
        blocklist: bool = False,
    ) -> dict[str, Any]:
        await arr.delete(f"/queue/{queue_id}", removeFromClient=remove_from_client, blocklist=blocklist)
        return {"removed": queue_id, "removed_from_client": remove_from_client, "blocklisted": blocklist}

    @tool(
        name=f"{prefix}_search_missing",
        annotations=WRITE,
        description=f"Start a search in {name} for everything monitored that has no file yet.",
    )
    async def search_missing() -> dict[str, Any]:
        return await arr.command(missing_command)
