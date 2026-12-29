"""The two command-line programs: network-incident-seed and network-incident-mcp."""

import json
import sqlite3
import sys

import pytest

from network_incident_mcp import seed, server
from network_incident_mcp.config import DB_ENV_VAR
from network_incident_mcp.validation import ValidationError, validate_query


def test_seed_command_writes_database_and_answer_key(tmp_path, monkeypatch, capsys):
    db_file = tmp_path / "out" / "network.db"
    key_file = tmp_path / "out" / "key.json"
    monkeypatch.setattr(
        sys, "argv", ["network-incident-seed", "--db", str(db_file), "--answer-key", str(key_file)]
    )

    seed.main()

    conn = sqlite3.connect(db_file)
    assert conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0] == 20
    conn.close()
    assert len(json.loads(key_file.read_text("utf-8"))["faults"]) == 4
    assert "20 devices, 20 links, 50 alarms" in capsys.readouterr().out


def test_server_command_warns_on_stderr_when_the_database_is_missing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(DB_ENV_VAR, str(tmp_path / "missing.db"))
    started = []
    monkeypatch.setattr(server.mcp, "run", lambda: started.append(True))  # don't block

    server.main()

    captured = capsys.readouterr()
    assert started == [True]
    assert "uv run network-incident-seed" in captured.err
    assert captured.out == ""  # stdout belongs to the MCP protocol


def test_server_command_is_quiet_when_the_database_exists(server_db, monkeypatch, capsys):
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
    assert capsys.readouterr().err == ""


def test_query_must_be_a_string():
    with pytest.raises(ValidationError, match="must be a string"):
        validate_query(123)  # type: ignore[arg-type]  # wrong type on purpose
