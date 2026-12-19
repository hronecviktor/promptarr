"""Read-only mode. Tools that change anything are then never registered, so the model can't see or call them."""

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

READ = ToolAnnotations(read_only_hint=True, destructive_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True)

type Tool = Callable[..., Callable[[Callable[..., Any]], Callable[..., Any]]]


def tool_registrar(mcp: MCPServer, read_only: bool) -> Tool:
    """A stand-in for ``mcp.tool`` that skips tools which change things when read_only is set."""

    def tool(*, name: str, annotations: ToolAnnotations, description: str):
        if read_only and not annotations.read_only_hint:
            return lambda fn: fn
        return mcp.tool(name=name, annotations=annotations, description=description)

    return tool
