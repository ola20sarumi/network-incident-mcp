"""Shared settings: where the database lives and the simulated clock."""

import os
from datetime import UTC, datetime
from pathlib import Path

# All simulated data is placed around this fixed moment, so every build of the
# database is identical and time filters always return the same rows.
SIMULATED_NOW = datetime(2026, 3, 10, 12, 0, 0, tzinfo=UTC)

# Timestamps are stored as text in this format, e.g. "2026-03-10T08:14:05Z".
# Because every value has the same shape, comparing the strings also compares the times.
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# Seed for the random number generator used to create the background data.
RANDOM_SEED = 42

# The database path can be changed with this environment variable.
DB_ENV_VAR = "NETWORK_INCIDENT_DB"
DEFAULT_DB_PATH = Path("data") / "network.db"


def to_iso(moment: datetime) -> str:
    """Format a datetime as the UTC text stored in the database."""
    return moment.astimezone(UTC).strftime(TIMESTAMP_FORMAT)


def get_db_path() -> Path:
    """Return the database path, using NETWORK_INCIDENT_DB if it is set."""
    return Path(os.environ.get(DB_ENV_VAR, DEFAULT_DB_PATH))
