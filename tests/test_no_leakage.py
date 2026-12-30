"""The MCP server must never expose the evaluation answer key.

Three independent checks:
1. The server's source code never mentions the answer key or the evaluation folder.
2. Starting the server never imports the modules that know the answers.
3. Nothing any tool returns contains an answer, a fix or the canary.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client

from network_incident_mcp.server import mcp

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "network_incident_mcp"

# Modules that hold or write the true answers. past_incidents.py lists the planted
# fault devices (to keep them out of the history), so it counts as one too.
ANSWER_MODULES = {
    "network_incident_mcp.faults",
    "network_incident_mcp.seed",
    "network_incident_mcp.past_incidents",
}


def test_server_side_code_never_mentions_the_answer_key():
    for name in [
        "server.py",
        "queries.py",
        "report.py",
        "similar.py",
        "validation.py",
        "config.py",
    ]:
        source = (PACKAGE / name).read_text("utf-8").lower()
        # ("faults" itself is a normal word here; importing the faults module is
        # checked by the next test instead.)
        for forbidden in ["answer_key", "answer key", "evaluation", "canary"]:
            assert forbidden not in source, f"{name} mentions {forbidden!r}"


def test_starting_the_server_does_not_import_the_answer_modules():
    # A fresh interpreter, so modules imported by other tests don't interfere.
    code = (
        "import sys, network_incident_mcp.server; "
        "print('\\n'.join(m for m in sys.modules if m.startswith('network_incident_mcp')))"
    )
    loaded = set(
        subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        ).stdout.split()
    )
    assert "network_incident_mcp.server" in loaded
    assert loaded.isdisjoint(ANSWER_MODULES), loaded & ANSWER_MODULES


@pytest.mark.anyio
async def test_no_tool_output_contains_answers(server_db, db, answer_key):
    """Call every tool broadly enough to see every alarm, device and log line."""
    outputs = []
    async with Client(mcp) as client:
        result = await client.call_tool("list_alarms", {"limit": 100})
        outputs.append(result.structured_content)

        device_ids = [row[0] for row in db.execute("SELECT device_id FROM devices")]
        for device_id in device_ids:
            status = await client.call_tool("get_device_status", {"device_id": device_id})
            logs = await client.call_tool("search_logs", {"device_id": device_id, "limit": 200})
            assert not logs.structured_content["truncated"]  # we really saw every line
            outputs += [status.structured_content, logs.structured_content]

        # A report citing every alarm at once shows everything reports can add.
        report = await client.call_tool(
            "draft_incident_report",
            {
                "title": "T",
                "summary": "S",
                "suspected_cause": "C",
                "alarm_ids": [row[0] for row in db.execute("SELECT alarm_id FROM alarms")],
            },
        )
        assert report.is_error is False
        outputs.append(report.structured_content)

    everything = json.dumps(outputs)
    assert answer_key["canary"].split("canary GUID ")[1] not in everything
    for fault in answer_key["faults"]:
        assert fault["root_cause"] not in everything
        assert fault["fix"] not in everything
        assert fault["trap"] not in everything


@pytest.mark.anyio
async def test_similar_incident_search_never_returns_answers(server_db, fake_rag, answer_key):
    """Search the history with each fault's own secret root cause as the description.

    That is the most direct way an agent could stumble on an answer, so if the
    answers are not returned even then, they are not returned at all.
    """
    outputs = []
    async with Client(mcp) as client:
        for fault in answer_key["faults"]:
            found = await client.call_tool(
                "find_similar_incidents", {"description": fault["root_cause"], "top_k": 10}
            )
            assert found.is_error is False
            outputs.append(found.structured_content["results"])

    everything = json.dumps(outputs)
    assert answer_key["canary"].split("canary GUID ")[1] not in everything
    for fault in answer_key["faults"]:
        assert fault["root_cause"] not in everything
        assert fault["fix"] not in everything
        assert fault["trap"] not in everything
