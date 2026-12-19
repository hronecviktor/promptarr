"""Builds the MCP server and runs it over stdio or streamable HTTP."""

import argparse
import hmac
import json
import logging
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import uvicorn
from mcp.server.mcpserver import MCPServer

from promptarr import downloads, radarr, sonarr, tmdb
from promptarr.access import tool_registrar
from promptarr.config import ConfigError, Settings, load_settings

# httpx logs every request URL at INFO, and SABnzbd sends its API key in the URL.
logging.getLogger("httpx").setLevel(logging.WARNING)

INSTRUCTIONS = """\
promptarr runs a home media stack: Radarr (movies), Sonarr (TV) and the download clients behind them.
To add something, look it up first (radarr_lookup, sonarr_lookup) and add it by its TMDB or TVDB id.
To find things to add (someone's filmography, titles like another one, what's trending), use the tmdb_* tools:
their results say whether each title is already in the library. Ask before deleting files.
"""


def build_server(settings: Settings) -> MCPServer:
    clients: list[httpx.AsyncClient] = []

    @asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncIterator[None]:
        try:
            yield
        finally:
            for client in clients:
                await client.aclose()

    mcp = MCPServer("promptarr", instructions=INSTRUCTIONS, lifespan=lifespan)
    tool = tool_registrar(mcp, settings.read_only)
    radarr_client = radarr.register(tool, settings.radarr) if settings.radarr else None
    sonarr_client = sonarr.register(tool, settings.sonarr) if settings.sonarr else None
    clients.extend(c.http for c in (radarr_client, sonarr_client) if c)
    if settings.tmdb_token:
        clients.append(tmdb.register(tool, settings.tmdb_token, radarr_client, sonarr_client).http)
    if download_clients := downloads.build_clients(settings):
        downloads.register(tool, download_clients)
        clients.extend(c.http for c in download_clients.values())
    if not clients:
        raise ConfigError(
            "Nothing to manage: set RADARR_URL, SONARR_URL, QBITTORRENT_URL, SABNZBD_URL, TRANSMISSION_URL "
            "or TMDB_TOKEN"
        )
    return mcp


class BearerAuth:
    """Rejects HTTP requests that don't carry ``Authorization: Bearer <PROMPTARR_TOKEN>``."""

    def __init__(self, app: Any, token: str):
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            provided = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(provided, self.expected):
                body = json.dumps({"error": "unauthorized"}).encode()
                await send(
                    {
                        "type": "http.response.start",
                        "status": 401,
                        "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def http_app(mcp: MCPServer, settings: Settings, host: str) -> BearerAuth:
    if not settings.token:
        raise ConfigError("PROMPTARR_TOKEN is required for the HTTP transport")
    return BearerAuth(mcp.streamable_http_app(host=host), settings.token)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="promptarr", description="MCP server for Radarr, Sonarr and download clients")
    parser.add_argument(
        "--transport", choices=["stdio", "http"], default=os.environ.get("PROMPTARR_TRANSPORT", "stdio")
    )
    parser.add_argument("--host", default=os.environ.get("PROMPTARR_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PROMPTARR_PORT", "8000")))
    parser.add_argument("--read-only", action="store_true", help="Only register tools that don't change anything")
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
        if args.read_only:
            settings = Settings(**{**settings.__dict__, "read_only": True})
        mcp = build_server(settings)
        app = http_app(mcp, settings, args.host) if args.transport == "http" else None
    except ConfigError as exc:
        sys.exit(f"promptarr: {exc}")

    if app is None:
        mcp.run("stdio")
    else:
        uvicorn.run(app, host=args.host, port=args.port)
