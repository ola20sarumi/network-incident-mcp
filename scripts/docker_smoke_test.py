"""Check that the Docker image works as an MCP server.

Starts the container exactly like an MCP client would ("docker run --rm -i"),
lists the tools and calls one of them over stdio.

Usage:
    uv run python scripts/docker_smoke_test.py network-incident-mcp
"""

import sys

import anyio
from mcp import Client, StdioServerParameters

EXPECTED_TOOLS = {
    "list_alarms",
    "get_device_status",
    "search_logs",
    "find_similar_incidents",
    "draft_incident_report",
}


async def main(image: str) -> None:
    server = StdioServerParameters(command="docker", args=["run", "--rm", "-i", image])
    async with Client(server) as client:
        tools = {tool.name for tool in (await client.list_tools()).tools}
        assert tools == EXPECTED_TOOLS, f"unexpected tools: {tools}"

        result = await client.call_tool("get_device_status", {"device_id": "sw-hq-dist-01"})
        assert result.is_error is False, result.content
        assert result.structured_content is not None
        assert result.structured_content["status"] == "down"

    print(f"OK: {image} serves {sorted(tools)} over stdio")


if __name__ == "__main__":
    anyio.run(main, sys.argv[1] if len(sys.argv) > 1 else "network-incident-mcp")
