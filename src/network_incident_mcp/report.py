"""Draft incident reports: the agent's findings plus facts checked in the database.

The agent writes the title, summary and suspected cause, and cites its evidence by
alarm and log ID. This module looks every ID up, so a draft can't cite evidence
that doesn't exist, and fills in a fixed template.

It only returns text. Nothing is saved or sent. This module does not import MCP.
"""

import sqlite3

from typing_extensions import TypedDict

from network_incident_mcp import queries
from network_incident_mcp.config import SIMULATED_NOW, to_iso
from network_incident_mcp.validation import (
    REPORT_TEXT_MAX_LENGTH,
    REPORT_TITLE_MAX_LENGTH,
    SEVERITIES,
    ValidationError,
    validate_text,
)


class IncidentReportDraft(TypedDict):
    title: str
    highest_severity: str | None  # None when no alarms are cited
    first_event_at: str
    last_event_at: str
    devices: list[queries.DeviceSummary]
    alarm_ids: list[str]
    log_ids: list[int]
    report_markdown: str


def draft_incident_report(
    conn: sqlite3.Connection,
    title: str,
    summary: str,
    suspected_cause: str,
    alarm_ids: list[str],
    log_ids: list[int],
) -> IncidentReportDraft:
    """Check the cited evidence and return a draft report."""
    # A title is one line, so any line breaks inside it become spaces.
    title = " ".join(validate_text(title, "title", REPORT_TITLE_MAX_LENGTH).split())
    summary = validate_text(summary, "summary", REPORT_TEXT_MAX_LENGTH)
    suspected_cause = validate_text(suspected_cause, "suspected_cause", REPORT_TEXT_MAX_LENGTH)
    alarms = queries.get_alarms_by_id(conn, alarm_ids)
    logs = queries.get_logs_by_id(conn, log_ids)
    if not alarms and not logs:
        raise ValidationError("Cite at least one alarm ID or log ID as evidence.")

    device_ids = {a["device_id"] for a in alarms} | {log["device_id"] for log in logs}
    devices = queries.get_devices_by_id(conn, sorted(device_ids))
    times = sorted([a["raised_at"] for a in alarms] + [log["timestamp"] for log in logs])
    # SEVERITIES runs from most to least severe, so the smallest index is the worst.
    severity = min((a["severity"] for a in alarms), key=SEVERITIES.index, default=None)

    return {
        "title": title,
        "highest_severity": severity,
        "first_event_at": times[0],
        "last_event_at": times[-1],
        "devices": devices,
        "alarm_ids": [a["alarm_id"] for a in alarms],
        "log_ids": [log["log_id"] for log in logs],
        "report_markdown": _render(
            title, summary, suspected_cause, severity, times, devices, alarms, logs
        ),
    }


def _quote(text: str) -> str:
    """Show the agent's text as a Markdown quote.

    This keeps it visibly apart from the checked facts. Headings or tables inside
    the text stay inside the quote, so they can't pass as sections of the report.
    """
    return "\n".join(f"> {line}".rstrip() for line in text.splitlines())


def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [headers, ["---"] * len(headers), *rows]
    # A "|" inside a value would otherwise start a new column.
    return "\n".join(
        "| " + " | ".join(cell.replace("|", "\\|") for cell in line) + " |" for line in lines
    )


def _render(
    title: str,
    summary: str,
    suspected_cause: str,
    severity: str | None,
    times: list[str],
    devices: list[queries.DeviceSummary],
    alarms: list[queries.AlarmRow],
    logs: list[queries.LogRow],
) -> str:
    sites = sorted({f"{d['site_name']} ({d['site_id']})" for d in devices})
    # (time, source, device, event) for every alarm and log line, in time order.
    timeline = sorted(
        [
            [
                a["raised_at"],
                a["alarm_id"],
                a["device_id"],
                f"{a['severity']} {a['alarm_type']}: {a['message']} "
                + ("(active)" if a["cleared_at"] is None else f"(cleared {a['cleared_at']})"),
            ]
            for a in alarms
        ]
        + [
            [
                log["timestamp"],
                f"log {log['log_id']}",
                log["device_id"],
                f"{log['level']} {log['facility']}: {log['message']}",
            ]
            for log in logs
        ]
    )
    sections = [
        f"# DRAFT incident report: {title}",
        "**Draft for human review. Simulated data. Not saved or sent anywhere.**",
        _table(
            ["Field", "Value"],
            [
                ["Highest alarm severity", severity or "no alarms cited"],
                ["Sites", ", ".join(sites)],
                ["First cited event", times[0]],
                ["Last cited event", times[-1]],
                ["Data as of", to_iso(SIMULATED_NOW)],
            ],
        ),
        "## Summary (written by the agent)",
        _quote(summary),
        "## Suspected cause (written by the agent, not confirmed)",
        _quote(suspected_cause),
        "## Devices in the evidence (from the database)",
        _table(
            ["Device", "Type", "Site", "Current status"],
            [[d["device_id"], d["device_type"], d["site_id"], d["status"]] for d in devices],
        ),
        "## Evidence timeline (from the database)",
        _table(["Time (UTC)", "Source", "Device", "Event"], timeline),
        "## Before using this report",
        "The cited alarms and log lines exist in the database. Whether they support the "
        "suspected cause has not been checked, so a person must confirm it.",
    ]
    return "\n\n".join(sections) + "\n"
