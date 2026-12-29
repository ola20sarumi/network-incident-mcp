"""Shared test fixtures.

Every test run builds its own fresh database in a temporary folder, so tests
never depend on (or change) the developer's data/network.db.
"""

import sqlite3
from pathlib import Path

import pytest

from network_incident_mcp.config import DB_ENV_VAR
from network_incident_mcp.queries import connect_read_only
from network_incident_mcp.seed import build_database


@pytest.fixture(scope="session")
def seeded(tmp_path_factory) -> tuple[Path, dict]:
    """Build one fresh database for the whole test run. Returns (db_path, answer_key)."""
    db_path = tmp_path_factory.mktemp("data") / "network.db"
    answer_key = build_database(db_path)
    return db_path, answer_key


@pytest.fixture
def db_path(seeded) -> Path:
    return seeded[0]


@pytest.fixture
def db(seeded):
    """A normal connection, used by tests that inspect the data directly."""
    conn = sqlite3.connect(seeded[0])
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


@pytest.fixture
def ro(seeded):
    """A read-only connection, exactly like the one the MCP tools use."""
    conn = connect_read_only(seeded[0])
    yield conn
    conn.close()


@pytest.fixture
def answer_key(seeded) -> dict:
    return seeded[1]


@pytest.fixture
def server_db(monkeypatch, seeded) -> Path:
    """Point the MCP server at the test database for the length of one test."""
    monkeypatch.setenv(DB_ENV_VAR, str(seeded[0]))
    return seeded[0]


@pytest.fixture
def fake_rag(monkeypatch, seeded):
    """Give the server a similar-incident index that uses a tiny stand-in embedding.

    It needs chromadb (the optional "rag" extra) but not the 1 GB model, so it is
    fast. Tests that use it are skipped when the extra is not installed.
    """
    pytest.importorskip("chromadb")
    from network_incident_mcp import similar

    conn = connect_read_only(seeded[0])
    try:
        index = similar.IncidentIndex(conn, similar.word_hash_embed, "word-hash-test")
    finally:
        conn.close()
    monkeypatch.setattr(similar, "_index", index)
    return index


@pytest.fixture
def anyio_backend():
    """Run async tests on asyncio (used by @pytest.mark.anyio)."""
    return "asyncio"
