import json
from typing import Any

import pytest
import respx
from mcp.client import Client

from promptarr.config import load_settings
from promptarr.server import build_server

ENV = {
    "RADARR_URL": "http://radarr:7878",
    "RADARR_API_KEY": "radarr-key",
    "SONARR_URL": "http://sonarr:8989",
    "SONARR_API_KEY": "sonarr-key",
    "QBITTORRENT_URL": "http://qbittorrent:8080",
    "QBITTORRENT_USERNAME": "admin",
    "QBITTORRENT_PASSWORD": "secret",
    "SABNZBD_URL": "http://sabnzbd:8080",
    "SABNZBD_API_KEY": "sab-key",
    "TRANSMISSION_URL": "http://transmission:9091",
    "TMDB_TOKEN": "tmdb-token",
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def api():
    with respx.mock(assert_all_called=False) as mock:
        yield mock


@pytest.fixture
async def call():
    """Calls a tool on a fresh server: returns the structured result, or raises ToolFailed with the error text."""
    async with Client(build_server(load_settings(ENV))) as client:

        async def call_tool(name: str, **arguments: Any) -> Any:
            result = await client.call_tool(name, arguments)
            text = " ".join(c.text for c in result.content if c.type == "text")
            if result.is_error:
                raise ToolFailed(text)
            return result.structured_content.get("result", result.structured_content)

        yield call_tool


class ToolFailed(Exception):
    pass


def body(route: respx.Route, index: int = -1) -> Any:
    return json.loads(route.calls[index].request.content)
