"""Input checks shared by all tools.

Every function either returns a clean, normalised value or raises
ValidationError with a message written for the AI agent: what was wrong and
how to fix it. This module knows nothing about MCP or SQL.
"""

import re
from datetime import UTC, datetime

from network_incident_mcp.config import to_iso

SEVERITIES = ("critical", "major", "minor", "warning", "info")

# Result limits: a default that keeps answers short, and a hard maximum.
ALARMS_DEFAULT_LIMIT = 20
ALARMS_MAX_LIMIT = 100
LOGS_DEFAULT_LIMIT = 50
LOGS_MAX_LIMIT = 200

QUERY_MAX_LENGTH = 200

# Incident reports: long enough for a clear draft, short enough to stay readable.
REPORT_TITLE_MAX_LENGTH = 150
REPORT_TEXT_MAX_LENGTH = 2000
REPORT_MAX_EVIDENCE = 50  # alarms, and separately log lines

# Device and site IDs are lowercase letters, digits and hyphens, e.g. "sw-hq-dist-01".
IDENTIFIER_PATTERN = re.compile(r"^[a-z0-9-]{1,64}$")

ALARM_ID_PATTERN = re.compile(r"ALM-[0-9]{4}")

# The largest whole number SQLite can store.
SQLITE_MAX_INTEGER = 2**63 - 1


class ValidationError(ValueError):
    """The caller sent input we cannot use. The message explains how to fix it."""


class NotFoundError(ValidationError):
    """The input was well formed, but no such record exists."""


def validate_identifier(value: str, kind: str) -> str:
    """Check a device or site ID. Surrounding spaces and capital letters are forgiven."""
    if not isinstance(value, str):
        raise ValidationError(f"{kind} must be a string, for example 'sw-hq-dist-01'.")
    cleaned = value.strip().lower()
    if not IDENTIFIER_PATTERN.match(cleaned):
        raise ValidationError(
            f"Invalid {kind} {value!r}. Use only lowercase letters, digits and hyphens "
            "(1-64 characters), for example 'sw-hq-dist-01'."
        )
    return cleaned


def validate_severity(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    if cleaned not in SEVERITIES:
        raise ValidationError(f"Invalid severity {value!r}. Use one of: {', '.join(SEVERITIES)}.")
    return cleaned


def validate_timestamp(value: str | None, name: str) -> str | None:
    """Parse an ISO 8601 time and return it in the database format (UTC).

    A time without a timezone is treated as UTC. A date alone means midnight UTC.
    """
    if value is None:
        return None
    try:
        moment = datetime.fromisoformat(str(value).strip())
    except ValueError:
        raise ValidationError(
            f"Invalid {name} {value!r}. Use ISO 8601, for example '2026-03-10T08:00:00Z'."
        ) from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return to_iso(moment)


def validate_time_range(start: str | None, end: str | None) -> None:
    """Both values must already be normalised by validate_timestamp."""
    if start is not None and end is not None and start > end:
        raise ValidationError(f"start ({start}) must not be after end ({end}).")


def validate_limit(value: int, maximum: int) -> int:
    # bool is a subclass of int in Python, so reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"limit must be a whole number from 1 to {maximum}.")
    if not 1 <= value <= maximum:
        raise ValidationError(f"limit must be from 1 to {maximum}, got {value}.")
    return value


def validate_query(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("query must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError("query must not be empty. Leave it out to match all messages.")
    if len(cleaned) > QUERY_MAX_LENGTH:
        raise ValidationError(f"query must be at most {QUERY_MAX_LENGTH} characters.")
    return cleaned


def validate_text(value: str, name: str, maximum: int) -> str:
    """Check free text written by the agent, such as a report summary."""
    if not isinstance(value, str):
        raise ValidationError(f"{name} must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"{name} must not be empty.")
    if len(cleaned) > maximum:
        raise ValidationError(f"{name} must be at most {maximum} characters.")
    return cleaned


def validate_alarm_ids(values: list[str]) -> list[str]:
    """Check alarm IDs and drop repeats. Spaces and lowercase letters are forgiven."""
    _check_evidence_count(values, "alarm_ids")
    cleaned = []
    for value in values:
        alarm_id = str(value).strip().upper()
        if not ALARM_ID_PATTERN.fullmatch(alarm_id):
            raise ValidationError(f"Invalid alarm ID {value!r}. Use IDs like 'ALM-0036'.")
        cleaned.append(alarm_id)
    return list(dict.fromkeys(cleaned))  # removes repeats and keeps the order


def validate_log_ids(values: list[int]) -> list[int]:
    """Check log IDs and drop repeats."""
    _check_evidence_count(values, "log_ids")
    for value in values:
        # bool is a subclass of int in Python, so reject it explicitly.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(f"Invalid log ID {value!r}. Use whole numbers like 307.")
        if not 1 <= value <= SQLITE_MAX_INTEGER:
            raise ValidationError(f"Invalid log ID {value}. Use a log_id from search_logs.")
    return list(dict.fromkeys(values))


def _check_evidence_count(values: object, name: str) -> None:
    if not isinstance(values, list):
        raise ValidationError(f"{name} must be a list.")
    if len(values) > REPORT_MAX_EVIDENCE:
        raise ValidationError(
            f"{name} can hold at most {REPORT_MAX_EVIDENCE} IDs. Cite only the key evidence."
        )
