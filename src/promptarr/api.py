"""HTTP helper that turns transport and API errors into tool errors the model can read."""

from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

TIMEOUT = httpx.Timeout(30.0, connect=10.0)


async def send(client: httpx.AsyncClient, service: str, method: str, path: str, **kwargs: Any) -> httpx.Response:
    try:
        response = await client.request(method, path, **kwargs)
    except httpx.HTTPError as exc:
        raise ToolError(f"{service}: could not reach {client.base_url}: {exc}") from exc
    return response


def check(response: httpx.Response, service: str) -> httpx.Response:
    if response.is_error:
        request = response.request
        raise ToolError(
            f"{service}: {request.method} {request.url.path} returned {response.status_code}: {response.text[:500]}"
        )
    return response


async def request_json(client: httpx.AsyncClient, service: str, method: str, path: str, **kwargs: Any) -> Any:
    response = check(await send(client, service, method, path, **kwargs), service)
    return response.json() if response.content else None
