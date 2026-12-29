"""Shared test fixtures."""

import sqlite3
from pathlib import Path

import pytest

from network_incident_mcp.seed import build_database


@pytest.fixture(scope="session")
def seeded(tmp_path_factory) -> tuple[Path, dict]:
    """Build one fresh database for the whole test run. Returns (db_path, answer_key)."""
    db_path = tmp_path_factory.mktemp("data") / "network.db"
    answer_key = build_database(db_path)
    return db_path, answer_key


@pytest.fixture
def db(seeded):
    """An open connection to the test database whose rows can be read like dicts."""
    conn = sqlite3.connect(seeded[0])
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


@pytest.fixture
def answer_key(seeded) -> dict:
    return seeded[1]
