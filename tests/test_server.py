import httpx
import pytest
from mcp.server.mcpserver import MCPServer

from promptarr.config import ConfigError, Settings, load_settings
from promptarr.server import BearerAuth, build_server, http_app
from tests.conftest import ENV

pytestmark = pytest.mark.anyio


async def tool_names(settings: Settings) -> set[str]:
    return {t.name for t in await build_server(settings).list_tools()}


async def test_read_only_registers_only_read_tools():
    full = await tool_names(load_settings(ENV))
    read_only = await tool_names(load_settings(ENV | {"PROMPTARR_READ_ONLY": "true"}))

    assert {"radarr_add", "sonarr_delete", "downloads_remove", "radarr_queue_remove"} <= full
    assert read_only == {
        "radarr_status",
        "radarr_add_options",
        "radarr_queue",
        "radarr_lookup",
        "radarr_list",
        "radarr_get",
        "radarr_calendar",
        "sonarr_status",
        "sonarr_add_options",
        "sonarr_queue",
        "sonarr_lookup",
        "sonarr_list",
        "sonarr_get",
        "sonarr_episodes",
        "sonarr_missing",
        "sonarr_calendar",
        "downloads_list",
        "tmdb_search",
        "tmdb_person_credits",
        "tmdb_recommendations",
        "tmdb_trending",
    }


async def test_only_configured_services_get_tools():
    names = await tool_names(load_settings({"SONARR_URL": "http://sonarr", "SONARR_API_KEY": "k"}))

    assert names and all(n.startswith("sonarr_") for n in names)


def test_settings_validation():
    with pytest.raises(ConfigError, match="RADARR_API_KEY is required"):
        load_settings({"RADARR_URL": "http://radarr"})
    with pytest.raises(ConfigError, match="must be true or false"):
        load_settings({"PROMPTARR_READ_ONLY": "maybe"})
    with pytest.raises(ConfigError, match="Nothing to manage"):
        build_server(load_settings({}))
    assert load_settings({"TRANSMISSION_URL": "http://t:9091/"}).transmission.url == "http://t:9091/transmission/rpc"


def test_http_needs_a_token():
    with pytest.raises(ConfigError, match="PROMPTARR_TOKEN is required"):
        http_app(MCPServer("x"), Settings(), "127.0.0.1")


@pytest.mark.parametrize(
    ("headers", "status"),
    [({}, 401), ({"Authorization": "Bearer wrong"}, 401), ({"Authorization": "Bearer s3cret"}, 200)],
)
async def test_bearer_auth(headers, status):
    async def ok(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    transport = httpx.ASGITransport(app=BearerAuth(ok, "s3cret"))
    async with httpx.AsyncClient(transport=transport, base_url="http://promptarr") as client:
        response = await client.post("/mcp", headers=headers)

    assert response.status_code == status
