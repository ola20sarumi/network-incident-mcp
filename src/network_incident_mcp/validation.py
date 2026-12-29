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

# Device and site IDs are lowercase letters, digits and hyphens, e.g. "sw-hq-dist-01".
IDENTIFIER_PATTERN = re.compile(r"^[a-z0-9-]{1,64}$")


class ValidationError(ValueError):
    """The caller sent input we cannot use. The message explains how to fix it."""


class NotFoundError(ValidationError):
    """The input was well formed, but no such device or site exists."""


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
