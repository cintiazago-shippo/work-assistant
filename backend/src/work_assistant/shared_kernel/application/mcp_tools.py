"""Tools a module offers through the app's own MCP server (specs/04-agents-and-mcp.md §7).

A module returns them from ``Module.mcp_tools()``; ``app/bootstrap.py`` registers them here
and the ``mcp_server`` platform context serves every registered tool. A tool only adapts
input to the module's own use cases: no business rules live in it.
"""

import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

#: ``<area>_<verb>``, e.g. ``todos_add``.
TOOL_NAME = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)+$")

type ToolResult = BaseModel | Mapping[str, Any]


@dataclass(frozen=True)
class McpTool:
    name: str
    title: str
    description: str
    #: Validates the call's arguments; its JSON schema is the tool's input schema.
    input_model: type[BaseModel]
    #: Called with a validated ``input_model``. Domain errors become tool errors.
    handler: Callable[[Any], Awaitable[ToolResult]]
    #: True if the tool only reads (``readOnlyHint``).
    read_only: bool = False

    def __post_init__(self) -> None:
        if not TOOL_NAME.match(self.name):
            raise ValueError(f"MCP tool name must look like 'area_verb': {self.name!r}")
        if not self.description.strip():
            raise ValueError(f"MCP tool {self.name!r} needs a description")


class McpToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, McpTool] = {}

    def register(self, *tools: McpTool) -> None:
        for tool in tools:
            if tool.name in self._tools:
                raise ValueError(f"MCP tool {tool.name!r} is already registered")
            self._tools[tool.name] = tool

    def get(self, name: str) -> McpTool | None:
        return self._tools.get(name)

    def all(self) -> Sequence[McpTool]:
        return sorted(self._tools.values(), key=lambda t: t.name)
