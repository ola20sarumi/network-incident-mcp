"""MCP layer: exposes the read-only queries as MCP tools.

This file stays thin. Each tool only:
1. describes itself and its parameters for the AI agent,
2. opens a read-only database connection,
3. calls one function from queries.py,
4. turns our own errors into ToolError, so the agent sees a helpful message.

Run it over stdio (the default MCP transport for local servers):
    uv run network-incident-mcp
"""

import sqlite3
import sys
from collections.abc import Callable
from contextlib import closing
from typing import Annotated, Literal, TypeVar

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from network_incident_mcp import queries, report, similar
from network_incident_mcp.config import get_db_path
from network_incident_mcp.validation import (
    ALARMS_DEFAULT_LIMIT,
    ALARMS_MAX_LIMIT,
    LOGS_DEFAULT_LIMIT,
    LOGS_MAX_LIMIT,
    REPORT_MAX_EVIDENCE,
    REPORT_TEXT_MAX_LENGTH,
    REPORT_TITLE_MAX_LENGTH,
    ValidationError,
)

mcp = MCPServer(
    "network-incident-mcp",
    instructions=(
        "Read-only tools for investigating faults in a SIMULATED network (all data is "
        "invented). Start with list_alarms, follow links upstream with get_device_status, "
        "and confirm causes with search_logs. find_similar_incidents shows how similar "
        "past incidents were caused and fixed. draft_incident_report turns your findings "
        "into a draft report for a person to review. Times are ISO 8601 UTC; the simulated "
        "current time is 2026-03-10T12:00:00Z."
    ),
)

# Tell clients these tools only read data and only touch this local database.
# These are hints for the client; the real protection is the read-only connection.
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)

T = TypeVar("T")


def _run_query(func: Callable[..., T], /, **kwargs: object) -> T:
    """Open the database, run one query function, close it, and translate our errors.

    The "/" makes func positional-only, so a tool argument with any name (even
    "query") can be passed through **kwargs without clashing with it.
    """
    try:
        with closing(queries.connect_read_only(get_db_path())) as conn:
            return func(conn, **kwargs)
    except (
        ValidationError,
        queries.DatabaseMissingError,
        similar.RagUnavailableError,
    ) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(title="List alarms", annotations=READ_ONLY)
def list_alarms(
    severity: Annotated[
        Literal["critical", "major", "minor", "warning", "info"] | None,
        Field(description="Only alarms with this severity."),
    ] = None,
    site: Annotated[
        str | None,
        Field(description="Only alarms from devices at this site, e.g. 'hq' or 'ridge'."),
    ] = None,
    since: Annotated[
        str | None,
        Field(
            description="Only alarms raised at or after this ISO 8601 time, "
            "e.g. '2026-03-10T06:00:00Z'."
        ),
    ] = None,
    limit: Annotated[
        int,
        Field(
            description=f"Maximum alarms to return (1-{ALARMS_MAX_LIMIT}).",
            ge=1,
            le=ALARMS_MAX_LIMIT,
        ),
    ] = ALARMS_DEFAULT_LIMIT,
) -> queries.AlarmList:
    """List network alarms, newest first.

    Includes both active and cleared alarms; check the 'active' field. Cleared
    alarms still matter: a link that keeps going down and up leaves many cleared
    alarms. If 'truncated' is true, narrow the filters or raise the limit.
    """
    return _run_query(queries.list_alarms, severity=severity, site=site, since=since, limit=limit)


@mcp.tool(title="Get device status", annotations=READ_ONLY)
def get_device_status(
    device_id: Annotated[str, Field(description="Device ID, e.g. 'sw-hq-dist-01'.")],
) -> queries.DeviceStatus:
    """Get one device's details, status and active alarms, plus the devices linked to it.

    'upstream' devices are closer to the network core; 'downstream' devices depend
    on this one. When many devices fail together, follow 'upstream' to find a
    shared cause.
    """
    return _run_query(queries.get_device_status, device_id=device_id)


@mcp.tool(title="Search logs", annotations=READ_ONLY)
def search_logs(
    query: Annotated[
        str | None,
        Field(
            description="Text to find in log messages (case-insensitive substring), "
            "e.g. 'power supply' or 'mtu'."
        ),
    ] = None,
    device_id: Annotated[
        str | None, Field(description="Only logs from this device, e.g. 'rtr-hq-02'.")
    ] = None,
    start: Annotated[
        str | None, Field(description="Only logs at or after this ISO 8601 time.")
    ] = None,
    end: Annotated[
        str | None, Field(description="Only logs at or before this ISO 8601 time.")
    ] = None,
    limit: Annotated[
        int,
        Field(
            description=f"Maximum log lines to return (1-{LOGS_MAX_LIMIT}).",
            ge=1,
            le=LOGS_MAX_LIMIT,
        ),
    ] = LOGS_DEFAULT_LIMIT,
) -> queries.LogList:
    """Search device log lines, oldest first. Give at least one filter.

    If 'truncated' is true, only the oldest matches were returned: narrow the
    time range with start/end or add a device_id.
    """
    return _run_query(
        queries.search_logs,
        query=query,
        device_id=device_id,
        start=start,
        end=end,
        limit=limit,
    )


def _search_similar(
    conn: sqlite3.Connection, description: str, top_k: int
) -> similar.SimilarIncidents:
    return similar.get_index(conn).search(description, top_k)


@mcp.tool(title="Find similar past incidents", annotations=READ_ONLY)
def find_similar_incidents(
    description: Annotated[
        str,
        Field(
            description="The symptoms in plain words, e.g. 'five access switches at HQ "
            "became unreachable at the same time'."
        ),
    ],
    top_k: Annotated[
        int,
        Field(
            description=f"How many similar incidents to return (1-{similar.MAX_TOP_K}).",
            ge=1,
            le=similar.MAX_TOP_K,
        ),
    ] = similar.DEFAULT_TOP_K,
) -> similar.SimilarIncidents:
    """Find resolved past incidents whose symptoms are similar to a description.

    Returns each incident's similarity (0-1, higher is closer), root cause and fix,
    and 'sources' (the incident IDs). Use the results as hints and confirm the
    cause with list_alarms, get_device_status and search_logs. The first call
    loads a local embedding model and can take a few seconds.
    """
    return _run_query(_search_similar, description=description, top_k=top_k)


@mcp.tool(title="Draft an incident report", annotations=READ_ONLY)
def draft_incident_report(
    title: Annotated[
        str,
        Field(description="Short title for the report.", max_length=REPORT_TITLE_MAX_LENGTH),
    ],
    summary: Annotated[
        str,
        Field(
            description="What happened and what was affected, in plain words.",
            max_length=REPORT_TEXT_MAX_LENGTH,
        ),
    ],
    suspected_cause: Annotated[
        str,
        Field(
            description="The most likely cause and how the evidence supports it. "
            "Say so if the cause is unclear.",
            max_length=REPORT_TEXT_MAX_LENGTH,
        ),
    ],
    alarm_ids: Annotated[
        list[str] | None,
        Field(
            description="Alarms that support the findings: alarm_id values from "
            "list_alarms, e.g. ['ALM-0036'].",
            max_length=REPORT_MAX_EVIDENCE,
        ),
    ] = None,
    log_ids: Annotated[
        list[int] | None,
        Field(
            description="Log lines that support the findings: log_id values from "
            "search_logs, e.g. [307].",
            max_length=REPORT_MAX_EVIDENCE,
        ),
    ] = None,
) -> report.IncidentReportDraft:
    """Turn finished findings into a draft incident report in Markdown.

    Investigate first, then cite the evidence: at least one alarm ID or log ID.
    Every ID is checked, and the devices and timeline are filled in from the
    database. The draft is only returned, never saved or sent, and a person must
    review it.
    """
    return _run_query(
        report.draft_incident_report,
        title=title,
        summary=summary,
        suspected_cause=suspected_cause,
        alarm_ids=alarm_ids or [],
        log_ids=log_ids or [],
    )


def main() -> None:
    """Start the server over stdio."""
    db_path = get_db_path()
    if not db_path.is_file():
        # stdout carries the MCP protocol, so messages for humans go to stderr.
        print(
            f"Warning: database not found at {db_path}. "
            "Build it with: uv run network-incident-seed",
            file=sys.stderr,
        )
    mcp.run()


if __name__ == "__main__":
    main()
