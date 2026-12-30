"""Database layer: read-only queries against the simulated network database.

Rules followed in this file:
- The connection is opened read-only, so SQLite itself refuses any write.
- Every value from the caller goes into the SQL as a "?" parameter. User input
  is never pasted into the SQL text, which is what prevents SQL injection.
- Every function validates its input first and caps how many rows it returns.

This module does not import MCP. server.py wraps these functions as MCP tools.
"""

import difflib
import sqlite3
from collections.abc import Sequence
from pathlib import Path

# typing_extensions, not typing: on Python 3.11 Pydantic (which the MCP SDK uses to
# build output schemas) only understands the typing_extensions version.
from typing_extensions import TypedDict

from network_incident_mcp.validation import (
    ALARMS_DEFAULT_LIMIT,
    ALARMS_MAX_LIMIT,
    LOGS_DEFAULT_LIMIT,
    LOGS_MAX_LIMIT,
    NotFoundError,
    ValidationError,
    validate_alarm_ids,
    validate_identifier,
    validate_limit,
    validate_log_ids,
    validate_query,
    validate_severity,
    validate_time_range,
    validate_timestamp,
)


class DatabaseMissingError(Exception):
    """The database file does not exist yet."""


# --- Result shapes -----------------------------------------------------------
# TypedDicts are ordinary dicts at runtime. They document the shape of each
# result, and the MCP SDK turns them into an output schema for clients.


class AlarmRow(TypedDict):
    alarm_id: str
    device_id: str
    site_id: str
    severity: str
    alarm_type: str
    message: str
    raised_at: str
    cleared_at: str | None
    active: bool


class AlarmList(TypedDict):
    count: int
    total_matching: int
    truncated: bool
    alarms: list[AlarmRow]


class ConnectedDevice(TypedDict):
    device_id: str
    device_type: str
    status: str
    local_interface: str
    remote_interface: str
    link_status: str


class ActiveAlarm(TypedDict):
    alarm_id: str
    severity: str
    alarm_type: str
    message: str
    raised_at: str


class DeviceStatus(TypedDict):
    device_id: str
    hostname: str
    device_type: str
    role: str
    vendor: str
    model: str
    site_id: str
    site_name: str
    mgmt_ip: str
    status: str
    last_seen: str
    upstream: list[ConnectedDevice]
    downstream: list[ConnectedDevice]
    active_alarms: list[ActiveAlarm]


class DeviceSummary(TypedDict):
    device_id: str
    device_type: str
    site_id: str
    site_name: str
    status: str


class LogRow(TypedDict):
    log_id: int
    device_id: str
    timestamp: str
    level: str
    facility: str
    message: str


class LogList(TypedDict):
    count: int
    total_matching: int
    truncated: bool
    logs: list[LogRow]


# --- Connection ----------------------------------------------------------------


def connect_read_only(db_path: Path) -> sqlite3.Connection:
    """Open the database in read-only mode. Raises DatabaseMissingError if it does not exist."""
    if not db_path.is_file():
        raise DatabaseMissingError(
            f"Database not found at {db_path}. Build it with: uv run network-incident-seed"
        )
    # "mode=ro" makes SQLite reject every write (INSERT, UPDATE, DROP, ...).
    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


# --- Helpers ---------------------------------------------------------------------


def _suggest(conn: sqlite3.Connection, value: str, sql: str) -> str:
    """Return ' Did you mean ...?' with close matches, or '' if there are none."""
    known = [row[0] for row in conn.execute(sql)]
    matches = difflib.get_close_matches(value, known, n=3, cutoff=0.6)
    if not matches:
        return ""
    return " Did you mean: " + ", ".join(repr(m) for m in matches) + "?"


def _require_device(conn: sqlite3.Connection, device_id: str) -> None:
    row = conn.execute("SELECT 1 FROM devices WHERE device_id = ?", (device_id,)).fetchone()
    if row is None:
        hint = _suggest(conn, device_id, "SELECT device_id FROM devices")
        raise NotFoundError(f"Device {device_id!r} not found.{hint}")


def _require_site(conn: sqlite3.Connection, site_id: str) -> None:
    row = conn.execute("SELECT 1 FROM sites WHERE site_id = ?", (site_id,)).fetchone()
    if row is None:
        known = ", ".join(row[0] for row in conn.execute("SELECT site_id FROM sites"))
        raise NotFoundError(f"Site {site_id!r} not found. Known sites: {known}.")


def _escape_like(text: str) -> str:
    """Make %, _ and \\ in user text match literally inside a LIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _alarm_row(row: sqlite3.Row) -> AlarmRow:
    return {
        "alarm_id": row["alarm_id"],
        "device_id": row["device_id"],
        "site_id": row["site_id"],
        "severity": row["severity"],
        "alarm_type": row["alarm_type"],
        "message": row["message"],
        "raised_at": row["raised_at"],
        "cleared_at": row["cleared_at"],
        "active": row["cleared_at"] is None,
    }


def _log_row(row: sqlite3.Row) -> LogRow:
    return {
        "log_id": row["log_id"],
        "device_id": row["device_id"],
        "timestamp": row["timestamp"],
        "level": row["level"],
        "facility": row["facility"],
        "message": row["message"],
    }


def _placeholders(values: Sequence[object]) -> str:
    """One "?" per value, for "IN (?, ?, ?)". The values themselves stay parameters."""
    return ", ".join("?" for _ in values)


# --- Queries ---------------------------------------------------------------------


def list_alarms(
    conn: sqlite3.Connection,
    severity: str | None = None,
    site: str | None = None,
    since: str | None = None,
    limit: int = ALARMS_DEFAULT_LIMIT,
) -> AlarmList:
    """Alarms, newest first, optionally filtered by severity, site and start time."""
    severity = validate_severity(severity)
    site = validate_identifier(site, "site") if site is not None else None
    since = validate_timestamp(since, "since")
    limit = validate_limit(limit, ALARMS_MAX_LIMIT)
    if site is not None:
        _require_site(conn, site)

    # The WHERE clause is built only from the fixed strings below.
    # The caller's values are passed separately as parameters.
    conditions: list[str] = []
    params: list[str] = []
    if severity is not None:
        conditions.append("a.severity = ?")
        params.append(severity)
    if site is not None:
        conditions.append("d.site_id = ?")
        params.append(site)
    if since is not None:
        conditions.append("a.raised_at >= ?")
        params.append(since)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    base = f"FROM alarms AS a JOIN devices AS d ON d.device_id = a.device_id {where}"
    total = conn.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
    rows = conn.execute(
        "SELECT a.alarm_id, a.device_id, d.site_id, a.severity, a.alarm_type, a.message,"
        f" a.raised_at, a.cleared_at {base}"
        " ORDER BY a.raised_at DESC, a.alarm_id DESC LIMIT ?",
        [*params, limit],
    ).fetchall()

    alarms = [_alarm_row(r) for r in rows]
    return {
        "count": len(alarms),
        "total_matching": total,
        "truncated": total > len(alarms),
        "alarms": alarms,
    }


def get_device_status(conn: sqlite3.Connection, device_id: str) -> DeviceStatus:
    """One device's details, the devices linked to it, and its active alarms."""
    device_id = validate_identifier(device_id, "device_id")
    _require_device(conn, device_id)

    device = conn.execute(
        "SELECT d.*, s.name AS site_name FROM devices AS d"
        " JOIN sites AS s ON s.site_id = d.site_id WHERE d.device_id = ?",
        (device_id,),
    ).fetchone()

    upstream_rows = conn.execute(
        "SELECT n.device_id, n.device_type, n.status, l.downstream_interface AS local_interface,"
        " l.upstream_interface AS remote_interface, l.status AS link_status"
        " FROM links AS l JOIN devices AS n ON n.device_id = l.upstream_device_id"
        " WHERE l.downstream_device_id = ? ORDER BY n.device_id",
        (device_id,),
    ).fetchall()
    downstream_rows = conn.execute(
        "SELECT n.device_id, n.device_type, n.status, l.upstream_interface AS local_interface,"
        " l.downstream_interface AS remote_interface, l.status AS link_status"
        " FROM links AS l JOIN devices AS n ON n.device_id = l.downstream_device_id"
        " WHERE l.upstream_device_id = ? ORDER BY n.device_id",
        (device_id,),
    ).fetchall()
    alarm_rows = conn.execute(
        "SELECT alarm_id, severity, alarm_type, message, raised_at FROM alarms"
        " WHERE device_id = ? AND cleared_at IS NULL ORDER BY raised_at DESC",
        (device_id,),
    ).fetchall()

    def connected(row: sqlite3.Row) -> ConnectedDevice:
        return {
            "device_id": row["device_id"],
            "device_type": row["device_type"],
            "status": row["status"],
            "local_interface": row["local_interface"],
            "remote_interface": row["remote_interface"],
            "link_status": row["link_status"],
        }

    return {
        "device_id": device["device_id"],
        "hostname": device["hostname"],
        "device_type": device["device_type"],
        "role": device["role"],
        "vendor": device["vendor"],
        "model": device["model"],
        "site_id": device["site_id"],
        "site_name": device["site_name"],
        "mgmt_ip": device["mgmt_ip"],
        "status": device["status"],
        "last_seen": device["last_seen"],
        "upstream": [connected(r) for r in upstream_rows],
        "downstream": [connected(r) for r in downstream_rows],
        "active_alarms": [
            {
                "alarm_id": r["alarm_id"],
                "severity": r["severity"],
                "alarm_type": r["alarm_type"],
                "message": r["message"],
                "raised_at": r["raised_at"],
            }
            for r in alarm_rows
        ],
    }


def search_logs(
    conn: sqlite3.Connection,
    query: str | None = None,
    device_id: str | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = LOGS_DEFAULT_LIMIT,
) -> LogList:
    """Log lines, oldest first, filtered by text, device and time range."""
    query = validate_query(query)
    device_id = validate_identifier(device_id, "device_id") if device_id is not None else None
    start = validate_timestamp(start, "start")
    end = validate_timestamp(end, "end")
    validate_time_range(start, end)
    limit = validate_limit(limit, LOGS_MAX_LIMIT)
    if query is None and device_id is None and start is None and end is None:
        raise ValidationError("Give at least one filter: query, device_id, start or end.")
    if device_id is not None:
        _require_device(conn, device_id)

    conditions: list[str] = []
    params: list[str] = []
    if query is not None:
        # LIKE is case-insensitive for ASCII text in SQLite.
        conditions.append("message LIKE ? ESCAPE '\\'")
        params.append(f"%{_escape_like(query)}%")
    if device_id is not None:
        conditions.append("device_id = ?")
        params.append(device_id)
    if start is not None:
        conditions.append("timestamp >= ?")
        params.append(start)
    if end is not None:
        conditions.append("timestamp <= ?")
        params.append(end)
    where = f"WHERE {' AND '.join(conditions)}"

    total = conn.execute(f"SELECT COUNT(*) FROM logs {where}", params).fetchone()[0]
    rows = conn.execute(
        "SELECT log_id, device_id, timestamp, level, facility, message"
        f" FROM logs {where} ORDER BY timestamp, log_id LIMIT ?",
        [*params, limit],
    ).fetchall()

    logs = [_log_row(r) for r in rows]
    return {
        "count": len(logs),
        "total_matching": total,
        "truncated": total > len(logs),
        "logs": logs,
    }


def get_alarms_by_id(conn: sqlite3.Connection, alarm_ids: list[str]) -> list[AlarmRow]:
    """The alarms with these IDs, oldest first. Any unknown ID is an error."""
    alarm_ids = validate_alarm_ids(alarm_ids)
    rows = conn.execute(
        "SELECT a.alarm_id, a.device_id, d.site_id, a.severity, a.alarm_type, a.message,"
        " a.raised_at, a.cleared_at"
        " FROM alarms AS a JOIN devices AS d ON d.device_id = a.device_id"
        f" WHERE a.alarm_id IN ({_placeholders(alarm_ids)}) ORDER BY a.raised_at, a.alarm_id",
        alarm_ids,
    ).fetchall()
    found = {r["alarm_id"] for r in rows}
    missing = [alarm_id for alarm_id in alarm_ids if alarm_id not in found]
    if missing:
        raise NotFoundError(
            f"Alarm IDs not found: {', '.join(missing)}. Use alarm_id values from list_alarms."
        )
    return [_alarm_row(r) for r in rows]


def get_logs_by_id(conn: sqlite3.Connection, log_ids: list[int]) -> list[LogRow]:
    """The log lines with these IDs, oldest first. Any unknown ID is an error."""
    log_ids = validate_log_ids(log_ids)
    rows = conn.execute(
        "SELECT log_id, device_id, timestamp, level, facility, message FROM logs"
        f" WHERE log_id IN ({_placeholders(log_ids)}) ORDER BY timestamp, log_id",
        log_ids,
    ).fetchall()
    found = {r["log_id"] for r in rows}
    missing = [str(log_id) for log_id in log_ids if log_id not in found]
    if missing:
        raise NotFoundError(
            f"Log IDs not found: {', '.join(missing)}. Use log_id values from search_logs."
        )
    return [_log_row(r) for r in rows]


def get_devices_by_id(conn: sqlite3.Connection, device_ids: list[str]) -> list[DeviceSummary]:
    """Short details for devices already known to exist, sorted by ID."""
    rows = conn.execute(
        "SELECT d.device_id, d.device_type, d.site_id, s.name AS site_name, d.status"
        " FROM devices AS d JOIN sites AS s ON s.site_id = d.site_id"
        f" WHERE d.device_id IN ({_placeholders(device_ids)}) ORDER BY d.device_id",
        device_ids,
    ).fetchall()
    return [
        {
            "device_id": r["device_id"],
            "device_type": r["device_type"],
            "site_id": r["site_id"],
            "site_name": r["site_name"],
            "status": r["status"],
        }
        for r in rows
    ]
