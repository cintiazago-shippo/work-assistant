"""A tiny MCP server over stdio for tests: ``python mcp_fixture_server.py``.

Offers ``get_time`` (marked read-only) and ``add_note``; with ``FIXTURE_TOKEN=secret`` in its
environment it also offers ``private_action`` (shows secrets reach the server).
"""

import os

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

app = MCPServer("fixture")


@app.tool(annotations=ToolAnnotations(readOnlyHint=True))
def get_time() -> str:
    """The current time."""
    return "noon"


@app.tool()
def add_note(text: str) -> str:
    """Add a note."""
    return f"noted: {text}"


if os.environ.get("FIXTURE_TOKEN") == "secret":

    @app.tool()
    def private_action() -> str:
        """Only with the right token."""
        return "done"


if __name__ == "__main__":
    app.run()
