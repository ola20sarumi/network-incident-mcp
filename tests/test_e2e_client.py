"""End-to-end: call the tools through a real MCP client, as an AI agent would.

Most tests connect in memory (Client(mcp)), which runs the full MCP protocol
without starting a process. The last test starts the server as a subprocess and
talks to it over stdio, exactly like Claude Desktop or Claude Code would.
"""

import os
import sys

import pytest
from mcp import Client, StdioServerParameters
from mcp.types import CallToolResult, TextContent

from network_incident_mcp.config import DB_ENV_VAR
from network_incident_mcp.server import mcp

pytestmark = pytest.mark.anyio

EXPECTED_TOOLS = {
    "list_alarms",
    "get_device_status",
    "search_logs",
    "find_similar_incidents",
    "draft_incident_report",
}


def text_of(result: CallToolResult) -> str:
    """The text of a tool result. Content could be images or audio, so check first."""
    first = result.content[0]
    assert isinstance(first, TextContent)
    return first.text


async def test_server_lists_five_read_only_tools_with_schemas(server_db):
    async with Client(mcp) as client:
        tools = (await client.list_tools()).tools

    assert {t.name for t in tools} == EXPECTED_TOOLS
    for tool in tools:
        assert tool.description, f"{tool.name} has no description"
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.output_schema is not None
        for name, schema in tool.input_schema["properties"].items():
            assert schema.get("description"), f"{tool.name}.{name} has no description"


async def test_limits_are_published_in_the_input_schema(server_db):
    async with Client(mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    alarms_limit = tools["list_alarms"].input_schema["properties"]["limit"]
    logs_limit = tools["search_logs"].input_schema["properties"]["limit"]
    assert (alarms_limit["minimum"], alarms_limit["maximum"]) == (1, 100)
    assert (logs_limit["minimum"], logs_limit["maximum"]) == (1, 200)


async def test_an_investigation_of_fault_f1(server_db):
    """Follow the path an agent should take: alarms -> topology -> logs."""
    async with Client(mcp) as client:
        alarms = await client.call_tool(
            "list_alarms", {"severity": "critical", "site": "hq", "limit": 10}
        )
        assert alarms.is_error is False
        unreachable = {a["device_id"] for a in alarms.structured_content["alarms"]}
        assert "sw-hq-acc-03" in unreachable

        victim = await client.call_tool("get_device_status", {"device_id": "sw-hq-acc-03"})
        upstream = victim.structured_content["upstream"][0]["device_id"]
        assert upstream == "sw-hq-dist-01"

        logs = await client.call_tool("search_logs", {"device_id": upstream, "query": "power"})
        messages = [log["message"] for log in logs.structured_content["logs"]]
        assert any("Power supply PS1 failure" in m for m in messages)


async def test_a_report_can_be_drafted_from_evidence_found_by_the_other_tools(server_db):
    async with Client(mcp) as client:
        alarms = await client.call_tool("list_alarms", {"site": "hq", "severity": "critical"})
        logs = await client.call_tool(
            "search_logs", {"device_id": "sw-hq-dist-01", "query": "power supply"}
        )
        draft = await client.call_tool(
            "draft_incident_report",
            {
                "title": "HQ access switches unreachable",
                "summary": "Five access switches lost their uplink.",
                "suspected_cause": "The distribution switch lost power.",
                "alarm_ids": [a["alarm_id"] for a in alarms.structured_content["alarms"]],
                "log_ids": [line["log_id"] for line in logs.structured_content["logs"]],
            },
        )
    assert draft.is_error is False
    assert draft.structured_content["highest_severity"] == "critical"
    assert "Power supply PS1 failure" in draft.structured_content["report_markdown"]


async def test_results_are_also_sent_as_text_for_simple_clients(server_db):
    async with Client(mcp) as client:
        result = await client.call_tool("get_device_status", {"device_id": "rtr-hq-02"})
    assert '"device_id":"rtr-hq-02"' in text_of(result).replace(" ", "")


async def test_empty_result_is_success_not_error(server_db):
    async with Client(mcp) as client:
        result = await client.call_tool("search_logs", {"query": "nothing like this"})
    assert result.is_error is False
    assert result.structured_content["count"] == 0


@pytest.mark.parametrize(
    ("tool", "arguments", "expected_text"),
    [
        ("get_device_status", {"device_id": "sw-hq-dist-1"}, "Did you mean: 'sw-hq-dist-01'"),
        ("list_alarms", {"site": "atlantis"}, "Known sites"),
        ("list_alarms", {"severity": "urgent"}, "severity"),  # rejected by the SDK schema
        ("list_alarms", {"limit": 0}, "limit"),  # rejected by the SDK schema
        ("search_logs", {}, "at least one filter"),
        ("search_logs", {"start": "yesterday"}, "ISO 8601"),
        (
            "draft_incident_report",
            {"title": "T", "summary": "S", "suspected_cause": "C"},
            "at least one alarm ID or log ID",
        ),
        (
            "draft_incident_report",
            {"title": "T", "summary": "S", "suspected_cause": "C", "alarm_ids": ["ALM-9999"]},
            "Alarm IDs not found: ALM-9999",
        ),
    ],
)
async def test_bad_input_returns_a_tool_error_with_a_helpful_message(
    server_db, tool, arguments, expected_text
):
    async with Client(mcp) as client:
        result = await client.call_tool(tool, arguments)
    assert result.is_error is True
    assert expected_text in text_of(result)


async def test_missing_database_tells_the_user_how_to_build_it(monkeypatch, tmp_path):
    monkeypatch.setenv(DB_ENV_VAR, str(tmp_path / "missing.db"))
    async with Client(mcp) as client:
        result = await client.call_tool("list_alarms", {})
    assert result.is_error is True
    assert "uv run network-incident-seed" in text_of(result)


async def test_server_works_over_stdio_as_a_subprocess(server_db):
    """Start the real server process, the way an MCP client launches it."""
    server = StdioServerParameters(
        command=sys.executable,  # the same Python that runs the tests
        args=["-m", "network_incident_mcp.server"],
        env={DB_ENV_VAR: str(server_db), "PYTHONUTF8": "1"},
        cwd=os.getcwd(),
    )
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == EXPECTED_TOOLS

        result = await client.call_tool("get_device_status", {"device_id": "rtr-meadow-01"})
        assert result.is_error is False
        assert result.structured_content["status"] == "degraded"
