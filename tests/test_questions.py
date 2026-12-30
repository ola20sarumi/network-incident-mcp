"""The evaluation questions must stay consistent with the simulated data."""

import json
from collections import Counter
from pathlib import Path

import pytest

from network_incident_mcp import queries

EVALUATION = Path(__file__).resolve().parents[1] / "evaluation"


@pytest.fixture(scope="module")
def question_set() -> dict:
    return json.loads((EVALUATION / "questions.json").read_text("utf-8"))


def test_there_are_15_questions_in_the_planned_mix(question_set):
    questions = question_set["questions"]
    assert [q["id"] for q in questions] == [f"Q{n:02}" for n in range(1, 16)]
    assert Counter(q["category"] for q in questions) == {
        "fault": 8,
        "lookup": 3,
        "distractor": 2,
        "unanswerable": 2,
    }
    faults = Counter(q["about"] for q in questions if q["category"] == "fault")
    assert faults == {"F1": 2, "F2": 2, "F3": 2, "F4": 2}


def test_every_question_can_be_scored(question_set):
    for q in question_set["questions"]:
        assert q["question"] and q["expected"] and q["must_not"], q["id"]


def test_questions_carry_the_canary(question_set, answer_key):
    assert question_set["canary"] == answer_key["canary"]


def test_all_cited_evidence_exists(question_set, ro):
    for q in question_set["questions"]:
        # Both functions raise an error that names any unknown ID.
        queries.get_alarms_by_id(ro, q["evidence"]["alarm_ids"])
        queries.get_logs_by_id(ro, q["evidence"]["log_ids"])


def test_fault_questions_cite_that_faults_alarms(question_set, answer_key):
    alarms = {f["id"]: set(f["alarm_ids"]) for f in answer_key["faults"]}
    for q in question_set["questions"]:
        if q["category"] == "fault":
            assert set(q["evidence"]["alarm_ids"]) <= alarms[q["about"]], q["id"]


def test_expected_counts_match_the_data(ro):
    """Q06, Q09 and Q10 expect exact numbers and names, so check them against the data."""
    alarms = queries.list_alarms(ro, limit=100)["alarms"]
    drops = {
        a["raised_at"]
        for a in alarms
        if a["alarm_type"] == "LINK_DOWN" and "rtr-meadow-01" in (a["device_id"] + a["message"])
    }
    assert sorted(t[11:16] for t in drops) == ["05:12", "06:47", "08:30", "10:05", "11:22"]

    critical = {a["device_id"] for a in alarms if a["severity"] == "critical" and a["active"]}
    access = {f"sw-hq-acc-0{n}" for n in range(1, 6)}
    assert critical == access | {"sw-hq-dist-01", "rtr-ridge-01"}

    switch = queries.get_device_status(ro, "sw-hq-dist-01")
    assert [(d["device_id"], d["local_interface"]) for d in switch["upstream"]] == [
        ("sw-hq-core-01", "Te1/0/1")
    ]
    assert [(d["device_id"], d["local_interface"]) for d in switch["downstream"]] == [
        (f"sw-hq-acc-0{n}", f"Gi1/0/{n}") for n in range(1, 6)
    ]
