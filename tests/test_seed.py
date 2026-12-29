"""Phase 1: the simulated database is complete, consistent and safe to publish."""

import hashlib
import ipaddress
import json
import re
import sqlite3
from pathlib import Path

from network_incident_mcp.config import SIMULATED_NOW, to_iso
from network_incident_mcp.seed import build_database

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
    "sites",
    "devices",
    "links",
    "alarms",
    "logs",
    "incidents",
    "incident_devices",
}
TIME_COLUMNS = {
    "devices": ["last_seen"],
    "alarms": ["raised_at", "cleared_at"],
    "logs": ["timestamp"],
    "incidents": ["opened_at", "resolved_at"],
}
DOCUMENTATION_NETWORKS = [
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
]
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def all_text_values(conn: sqlite3.Connection):
    """Yield every text value stored anywhere in the database."""
    for table in EXPECTED_TABLES:  # fixed names, not user input
        for row in conn.execute(f"SELECT * FROM {table}"):
            for value in row:
                if isinstance(value, str):
                    yield value


# --- Determinism -----------------------------------------------------------


def test_seed_is_deterministic(tmp_path):
    key_a = build_database(tmp_path / "a.db")
    key_b = build_database(tmp_path / "b.db")

    def dump(path):
        conn = sqlite3.connect(path)
        try:
            return list(conn.iterdump())
        finally:
            conn.close()

    assert dump(tmp_path / "a.db") == dump(tmp_path / "b.db")
    assert key_a == key_b


def data_fingerprint(conn: sqlite3.Connection) -> str:
    """A SHA-256 hash of every row in every table, in a fixed order."""
    digest = hashlib.sha256()
    for table in sorted(EXPECTED_TABLES):  # fixed names, not user input
        rows = conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
        digest.update(json.dumps([table, [list(row) for row in rows]]).encode("utf-8"))
    return digest.hexdigest()


# If you change the simulated data on purpose, run the tests, copy the new
# fingerprint from the failure message and paste it here.
EXPECTED_FINGERPRINT = "571c8f8855e32dd5f28c8cab42e049a8ae52e4939896f84799c236cc47964b0a"


def test_data_is_identical_on_every_python_version(db):
    """CI runs this on several Python versions; the hash must be the same everywhere."""
    fingerprint = data_fingerprint(db)
    assert fingerprint == EXPECTED_FINGERPRINT, f"new fingerprint: {fingerprint}"


def test_background_alarms_happen_before_the_fault_day(db, answer_key):
    """Alarm IDs follow time order. Because all background alarms come before the
    faults, the fault alarm IDs never change when the background data changes."""
    fault_alarm_ids = [a for f in answer_key["faults"] for a in f["alarm_ids"]]
    fault_alarm_ids += [a for d in answer_key["distractors"] for a in d["alarm_ids"]]
    placeholders = ",".join("?" for _ in fault_alarm_ids)
    latest_background = db.execute(
        f"SELECT MAX(raised_at) FROM alarms WHERE alarm_id NOT IN ({placeholders})",
        fault_alarm_ids,
    ).fetchone()[0]
    earliest_fault = db.execute(
        f"SELECT MIN(raised_at) FROM alarms WHERE alarm_id IN ({placeholders})",
        fault_alarm_ids,
    ).fetchone()[0]
    assert latest_background < earliest_fault


def test_seed_replaces_an_existing_database(tmp_path):
    path = tmp_path / "network.db"
    build_database(path)
    build_database(path)  # must not fail with "table already exists"
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0] == 20
    conn.close()


# --- Shape of the data ------------------------------------------------------


def test_row_counts(db):
    def count(table):
        return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    assert count("sites") == 4
    assert count("devices") == 20
    assert count("links") == 20
    assert count("alarms") == 50
    assert count("logs") >= 300
    assert count("incidents") == 30
    assert count("incident_devices") >= 30


def test_device_types_are_mixed(db):
    types = {
        row[0]: row[1]
        for row in db.execute("SELECT device_type, COUNT(*) FROM devices GROUP BY device_type")
    }
    assert set(types) == {"router", "switch", "firewall"}


def test_only_expected_tables_exist(db):
    """There is no hidden table with answers in the database."""
    rows = db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    assert {row[0] for row in rows} == EXPECTED_TABLES


def test_foreign_keys_are_valid(db):
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_timestamps_are_iso_utc_and_not_in_the_future(db):
    now = to_iso(SIMULATED_NOW)
    for table, columns in TIME_COLUMNS.items():
        for column in columns:
            for (value,) in db.execute(f"SELECT {column} FROM {table}"):
                if value is None:  # cleared_at of an active alarm
                    continue
                assert ISO_UTC.match(value), f"{table}.{column} = {value!r}"
                assert value <= now, f"{table}.{column} = {value} is after simulated now"


def test_cleared_alarms_clear_after_they_are_raised(db):
    rows = db.execute("SELECT alarm_id FROM alarms WHERE cleared_at < raised_at").fetchall()
    assert rows == []


def test_down_devices_do_not_log_after_they_went_down(db):
    rows = db.execute(
        """
        SELECT l.device_id, l.timestamp
        FROM logs AS l JOIN devices AS d ON d.device_id = l.device_id
        WHERE d.status = 'down' AND l.timestamp > d.last_seen
        """
    ).fetchall()
    assert rows == []


# --- Safe to publish ---------------------------------------------------------


def test_all_ip_addresses_are_from_documentation_ranges(db):
    found = 0
    for text in all_text_values(db):
        for match in IPV4.findall(text):
            address = ipaddress.ip_address(match)
            assert any(address in net for net in DOCUMENTATION_NETWORKS), match
            found += 1
    assert found > 0  # make sure the check actually looked at something


def test_hostnames_use_the_reserved_example_domain(db):
    for (hostname,) in db.execute("SELECT hostname FROM devices"):
        assert hostname.endswith(".example")


# --- Planted faults and the answer key ----------------------------------------


def test_answer_key_lists_four_faults_and_one_distractor(answer_key):
    assert [f["id"] for f in answer_key["faults"]] == ["F1", "F2", "F3", "F4"]
    assert [d["id"] for d in answer_key["distractors"]] == ["D1"]


def test_answer_key_points_at_real_devices_and_alarms(db, answer_key):
    device_ids = {row[0] for row in db.execute("SELECT device_id FROM devices")}
    alarm_devices = dict(db.execute("SELECT alarm_id, device_id FROM alarms").fetchall())

    for fault in answer_key["faults"]:
        assert fault["root_cause_device"] in device_ids
        assert set(fault["symptom_devices"]) <= device_ids
        assert fault["alarm_ids"], f"{fault['id']} has no alarms"
        involved = {fault["root_cause_device"], *fault["symptom_devices"]}
        for alarm_id in fault["alarm_ids"]:
            assert alarm_devices[alarm_id] in involved


def test_each_fault_leaves_evidence_in_the_logs(db, answer_key):
    for fault in answer_key["faults"]:
        for evidence in fault["log_evidence"]:
            hits = db.execute(
                "SELECT COUNT(*) FROM logs WHERE device_id = ? AND instr(message, ?) > 0",
                (evidence["device_id"], evidence["contains"]),
            ).fetchone()[0]
            assert hits > 0, f"{fault['id']}: no log on {evidence['device_id']} with {evidence}"


def test_answers_are_not_stored_in_the_database(db, answer_key):
    texts = list(all_text_values(db))
    for fault in answer_key["faults"]:
        assert fault["root_cause"] not in texts
        assert not any(fault["fix"] in text for text in texts)


def test_failed_switch_has_five_unreachable_devices_below_it(db):
    status = db.execute("SELECT status FROM devices WHERE device_id = 'sw-hq-dist-01'").fetchone()[
        0
    ]
    assert status == "down"

    downstream = [
        row[0]
        for row in db.execute(
            "SELECT downstream_device_id FROM links WHERE upstream_device_id = 'sw-hq-dist-01'"
        )
    ]
    assert len(downstream) == 5
    for device_id in downstream:
        active_critical = db.execute(
            "SELECT COUNT(*) FROM alarms WHERE device_id = ? AND severity = 'critical'"
            " AND cleared_at IS NULL",
            (device_id,),
        ).fetchone()[0]
        assert active_critical == 1, device_id


def test_quiet_fault_f4_has_no_critical_or_major_alarms(db, answer_key):
    f4 = next(f for f in answer_key["faults"] if f["id"] == "F4")
    placeholders = ",".join("?" for _ in f4["alarm_ids"])
    severities = {
        row[0]
        for row in db.execute(
            f"SELECT severity FROM alarms WHERE alarm_id IN ({placeholders})", f4["alarm_ids"]
        )
    }
    assert severities <= {"minor", "warning"}


def test_answer_key_and_evaluation_readme_carry_the_canary(answer_key):
    assert "canary GUID" in answer_key["canary"]
    readme = (REPO_ROOT / "evaluation" / "README.md").read_text("utf-8")
    assert answer_key["canary"].split("canary GUID ")[1] in readme


def test_canary_is_not_in_the_database(db, answer_key):
    guid = answer_key["canary"].split("canary GUID ")[1]
    assert not any(guid in text for text in all_text_values(db))


# A word from the title of the past-incident type that looks like each fault.
SIMILAR_INCIDENT_TITLE = {
    "F1": "power supply",
    "F2": "firewall change",
    "F3": "flapping",
    "F4": "OSPF",
}


def test_history_hints_at_each_fault_without_naming_its_device(db, answer_key):
    """Past incidents may show the *kind* of cause, never the faulty device itself."""
    for fault in answer_key["faults"]:
        title_word = SIMILAR_INCIDENT_TITLE[fault["id"]]
        similar = db.execute(
            "SELECT i.incident_id, d.device_id FROM incidents AS i"
            " JOIN incident_devices AS d ON d.incident_id = i.incident_id"
            " WHERE i.title LIKE ?",
            (f"%{title_word}%",),
        ).fetchall()
        assert similar, f"{fault['id']}: no similar past incident to learn from"
        on_same_device = [row[0] for row in similar if row[1] == fault["root_cause_device"]]
        assert on_same_device == [], f"{fault['id']}: history names the device {on_same_device}"


def test_hq_never_loses_its_vpn_to_itself(db):
    rows = db.execute(
        "SELECT incident_id FROM incidents WHERE title LIKE 'VPN to HQ down%' AND site_id = 'hq'"
    ).fetchall()
    assert rows == []


def test_committed_answer_key_is_up_to_date(answer_key):
    """evaluation/answer_key.json in the repo must match what the seed script produces."""
    committed = json.loads((REPO_ROOT / "evaluation" / "answer_key.json").read_text("utf-8"))
    assert committed == answer_key
