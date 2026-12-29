"""The query layer: normal use, empty results, invalid input, SQL injection and read-only access.

These tests call queries.py directly with the same read-only connection the MCP
tools use. The MCP layer itself is tested in test_e2e_client.py.
"""

import sqlite3

import pytest

from network_incident_mcp import queries
from network_incident_mcp.queries import DatabaseMissingError
from network_incident_mcp.validation import NotFoundError, ValidationError

AFTER_EVERYTHING = "2026-03-11T00:00:00Z"  # later than any simulated event


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = ["sites", "devices", "links", "alarms", "logs", "incidents", "incident_devices"]
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}


# =============================================================================
# list_alarms
# =============================================================================


def test_list_alarms_default_returns_newest_20_and_says_it_is_truncated(ro):
    result = queries.list_alarms(ro)
    assert result["count"] == 20
    assert result["total_matching"] == 50
    assert result["truncated"] is True
    times = [a["raised_at"] for a in result["alarms"]]
    assert times == sorted(times, reverse=True)


def test_list_alarms_with_max_limit_returns_everything(ro):
    result = queries.list_alarms(ro, limit=100)
    assert result["count"] == 50
    assert result["truncated"] is False


def test_list_alarms_filters_by_severity(ro):
    result = queries.list_alarms(ro, severity="critical", limit=100)
    assert result["count"] > 0
    assert {a["severity"] for a in result["alarms"]} == {"critical"}


def test_list_alarms_filters_by_site(ro):
    result = queries.list_alarms(ro, site="ridge", limit=100)
    assert result["count"] > 0
    assert {a["site_id"] for a in result["alarms"]} == {"ridge"}


def test_list_alarms_filters_by_since(ro):
    since = "2026-03-10T09:00:00Z"
    result = queries.list_alarms(ro, since=since, limit=100)
    assert result["count"] > 0
    assert all(a["raised_at"] >= since for a in result["alarms"])


def test_list_alarms_combines_filters(ro):
    result = queries.list_alarms(ro, severity="critical", site="hq", since="2026-03-10T00:00:00Z")
    # F1: the distribution switch and its five access switches.
    assert result["count"] == 6
    assert all(a["site_id"] == "hq" and a["severity"] == "critical" for a in result["alarms"])


def test_list_alarms_active_flag_matches_cleared_at(ro):
    for alarm in queries.list_alarms(ro, limit=100)["alarms"]:
        assert alarm["active"] is (alarm["cleared_at"] is None)


def test_list_alarms_accepts_messy_but_valid_input(ro):
    result = queries.list_alarms(ro, severity=" CRITICAL ", site=" HQ ", limit=5)
    assert result["count"] == 5


def test_list_alarms_empty_result_is_not_an_error(ro):
    result = queries.list_alarms(ro, since=AFTER_EVERYTHING)
    assert result == {"count": 0, "total_matching": 0, "truncated": False, "alarms": []}


def test_list_alarms_empty_combination_of_filters(ro):
    # Summit's only alarms are minor/warning, so there are no critical ones.
    result = queries.list_alarms(ro, severity="critical", site="summit")
    assert result["count"] == 0


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"severity": "urgent"}, "Invalid severity"),
        ({"limit": 0}, "from 1 to 100"),
        ({"limit": 101}, "from 1 to 100"),
        ({"limit": "10"}, "whole number"),
        ({"since": "last tuesday"}, "ISO 8601"),
        ({"site": "HQ office"}, "lowercase letters"),
    ],
)
def test_list_alarms_rejects_invalid_input(ro, kwargs, message):
    with pytest.raises(ValidationError, match=message):
        queries.list_alarms(ro, **kwargs)


def test_list_alarms_unknown_site_lists_the_known_sites(ro):
    with pytest.raises(NotFoundError, match="Known sites: hq, meadow, ridge, summit"):
        queries.list_alarms(ro, site="atlantis")


# =============================================================================
# get_device_status
# =============================================================================


def test_device_status_shows_upstream_and_downstream_devices(ro):
    result = queries.get_device_status(ro, "sw-hq-dist-01")
    assert result["status"] == "down"
    assert result["site_name"] == "Harbor HQ"
    assert [u["device_id"] for u in result["upstream"]] == ["sw-hq-core-01"]
    assert [d["device_id"] for d in result["downstream"]] == [
        f"sw-hq-acc-0{n}" for n in range(1, 6)
    ]
    assert {d["link_status"] for d in result["downstream"]} == {"down"}


def test_device_status_interfaces_are_seen_from_this_device(ro):
    result = queries.get_device_status(ro, "sw-hq-acc-01")
    uplink = result["upstream"][0]
    assert uplink["device_id"] == "sw-hq-dist-01"
    assert uplink["local_interface"] == "Gi1/0/48"  # the access switch's own port
    assert uplink["remote_interface"] == "Gi1/0/1"  # the distribution switch's port


def test_device_status_lists_only_active_alarms(ro):
    result = queries.get_device_status(ro, "rtr-meadow-01")
    types = {a["alarm_type"] for a in result["active_alarms"]}
    assert types == {"INTERFACE_ERRORS", "OPTIC_RX_POWER_LOW"}  # LINK_DOWN alarms are cleared


def test_device_status_leaf_device_has_empty_downstream(ro):
    result = queries.get_device_status(ro, "sw-summit-01")
    assert result["downstream"] == []
    assert len(result["upstream"]) == 1


def test_device_status_healthy_device_has_no_active_alarms(ro):
    result = queries.get_device_status(ro, "sw-ridge-dist-01")
    assert result["status"] == "up"
    assert result["active_alarms"] == []


def test_device_status_accepts_capital_letters(ro):
    assert queries.get_device_status(ro, "RTR-HQ-02")["device_id"] == "rtr-hq-02"


def test_device_status_unknown_device_suggests_close_matches(ro):
    with pytest.raises(NotFoundError, match="Did you mean: 'sw-hq-dist-01'"):
        queries.get_device_status(ro, "sw-hq-dist-1")


def test_device_status_unknown_device_with_nothing_similar(ro):
    with pytest.raises(NotFoundError) as caught:
        queries.get_device_status(ro, "zzzz")
    assert "Did you mean" not in str(caught.value)


@pytest.mark.parametrize("bad", ["", "sw hq", "sw_hq_dist"])
def test_device_status_rejects_invalid_ids(ro, bad):
    with pytest.raises(ValidationError):
        queries.get_device_status(ro, bad)


# =============================================================================
# search_logs
# =============================================================================


def test_search_logs_is_case_insensitive(ro):
    result = queries.search_logs(ro, query="POWER SUPPLY")
    assert result["count"] >= 3
    assert {log["device_id"] for log in result["logs"]} == {"sw-hq-dist-01"}


def test_search_logs_returns_oldest_first(ro):
    result = queries.search_logs(ro, device_id="rtr-meadow-01", limit=200)
    stamps = [(log["timestamp"], log["log_id"]) for log in result["logs"]]
    assert stamps == sorted(stamps)


def test_search_logs_filters_by_device(ro):
    result = queries.search_logs(ro, device_id="fw-ridge-01", limit=200)
    assert result["count"] > 0
    assert {log["device_id"] for log in result["logs"]} == {"fw-ridge-01"}


def test_search_logs_time_range_is_inclusive(ro):
    # F2's policy commit happened exactly at 09:38:12.
    moment = "2026-03-10T09:38:12Z"
    result = queries.search_logs(ro, device_id="fw-ridge-01", start=moment, end=moment)
    assert [log["message"][:18] for log in result["logs"]] == ["Policy commit #447"]


def test_search_logs_combines_all_filters(ro):
    result = queries.search_logs(
        ro,
        query="mtu",
        device_id="rtr-summit-01",
        start="2026-03-10T00:00:00Z",
        end="2026-03-10T06:00:00Z",
    )
    assert result["count"] == 3  # 01:14, 03:14 and 05:14


def test_search_logs_reports_truncation(ro):
    result = queries.search_logs(ro, device_id="rtr-meadow-01", limit=5)
    assert result["count"] == 5
    assert result["total_matching"] > 5
    assert result["truncated"] is True


def test_search_logs_no_match_is_empty_not_an_error(ro):
    result = queries.search_logs(ro, query="this text appears nowhere")
    assert result == {"count": 0, "total_matching": 0, "truncated": False, "logs": []}


def test_search_logs_percent_sign_matches_literally(ro):
    # Unescaped, "%" would be a LIKE wildcard and match every line.
    result = queries.search_logs(ro, query="%", limit=200)
    assert 0 < result["total_matching"] < table_counts(ro)["logs"]
    assert all("%" in log["message"] for log in result["logs"])


def test_search_logs_underscore_matches_literally(ro):
    # Unescaped, "_" would match any single character, i.e. every line.
    assert queries.search_logs(ro, query="_")["total_matching"] == 0


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({}, "at least one filter"),
        ({"query": "   "}, "must not be empty"),
        ({"query": "x" * 201}, "at most 200"),
        ({"start": "yesterday"}, "ISO 8601"),
        ({"start": "2026-03-10T10:00:00Z", "end": "2026-03-10T09:00:00Z"}, "must not be after"),
        ({"query": "mtu", "limit": 201}, "from 1 to 200"),
        ({"device_id": "rtr hq"}, "lowercase letters"),
    ],
)
def test_search_logs_rejects_invalid_input(ro, kwargs, message):
    with pytest.raises(ValidationError, match=message):
        queries.search_logs(ro, **kwargs)


def test_search_logs_unknown_device_is_an_error_not_an_empty_result(ro):
    with pytest.raises(NotFoundError, match="Did you mean"):
        queries.search_logs(ro, device_id="rtr-hq-03")


# =============================================================================
# SQL injection
# =============================================================================

INJECTION_PAYLOADS = [
    "' OR '1'='1",
    "' OR 1=1 --",
    "x'; DROP TABLE logs; --",
    '"; DELETE FROM alarms; --',
    "' UNION SELECT name, sql, 1, 1, 1, 1 FROM sqlite_master --",
    "1; UPDATE devices SET status='up'",
]


@pytest.mark.parametrize("payload", INJECTION_PAYLOADS)
def test_injection_in_free_text_is_searched_as_plain_text(ro, payload):
    before = table_counts(ro)
    result = queries.search_logs(ro, query=payload)
    # Nothing in the logs contains these strings, so a literal search finds nothing.
    # A successful injection would return rows or change the tables.
    assert result["count"] == 0
    assert table_counts(ro) == before


@pytest.mark.parametrize("payload", INJECTION_PAYLOADS)
@pytest.mark.parametrize(
    "call",
    [
        lambda conn, p: queries.get_device_status(conn, p),
        lambda conn, p: queries.list_alarms(conn, site=p),
        lambda conn, p: queries.list_alarms(conn, severity=p),
        lambda conn, p: queries.list_alarms(conn, since=p),
        lambda conn, p: queries.search_logs(conn, device_id=p),
        lambda conn, p: queries.search_logs(conn, query="mtu", start=p),
    ],
    ids=["device_id", "site", "severity", "since", "log_device_id", "start"],
)
def test_injection_in_structured_fields_is_rejected_by_validation(ro, payload, call):
    before = table_counts(ro)
    with pytest.raises(ValidationError):
        call(ro, payload)
    assert table_counts(ro) == before


# =============================================================================
# Read-only access
# =============================================================================


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM logs",
        "UPDATE devices SET status = 'up'",
        "INSERT INTO sites VALUES ('x', 'x', 'x', 'x')",
        "DROP TABLE alarms",
        "CREATE TABLE stolen (x TEXT)",
    ],
)
def test_the_tool_connection_cannot_write(ro, statement):
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        ro.execute(statement)


def test_missing_database_gives_a_helpful_error(tmp_path):
    with pytest.raises(DatabaseMissingError, match="uv run network-incident-seed"):
        queries.connect_read_only(tmp_path / "nope.db")


def test_read_only_connection_does_not_create_a_missing_file(tmp_path):
    path = tmp_path / "nope.db"
    with pytest.raises(DatabaseMissingError):
        queries.connect_read_only(path)
    assert not path.exists()
