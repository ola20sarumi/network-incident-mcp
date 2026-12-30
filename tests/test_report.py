"""Draft incident reports: checked evidence, clear labels and no side effects."""

import pytest

from network_incident_mcp import queries, report
from network_incident_mcp.validation import NotFoundError, ValidationError

FINDINGS = {
    "title": "HQ access switches unreachable",
    "summary": "Five access switches at HQ went offline.",
    "suspected_cause": "Power supply failure in sw-hq-dist-01.",
    "alarm_ids": ["ALM-0038", "ALM-0036"],
    "log_ids": [307],
}


def draft(conn, **changes):
    return report.draft_incident_report(conn, **{**FINDINGS, **changes})


def test_draft_adds_facts_from_the_database(ro):
    result = draft(ro)
    assert result["highest_severity"] == "critical"
    assert result["first_event_at"] == "2026-03-10T08:07:48Z"  # log 307
    assert result["last_event_at"] == "2026-03-10T08:10:13Z"  # ALM-0038
    assert [d["device_id"] for d in result["devices"]] == ["sw-hq-acc-01", "sw-hq-dist-01"]
    assert {d["status"] for d in result["devices"]} == {"down"}
    assert result["alarm_ids"] == ["ALM-0036", "ALM-0038"]
    assert result["log_ids"] == [307]


def test_timeline_mixes_alarms_and_logs_in_time_order(ro):
    text = draft(ro)["report_markdown"]
    assert text.index("| log 307 |") < text.index("| ALM-0036 |") < text.index("| ALM-0038 |")


def test_report_is_clearly_a_draft_and_the_cause_is_not_confirmed(ro):
    text = draft(ro)["report_markdown"]
    assert text.startswith("# DRAFT incident report: HQ access switches unreachable\n")
    assert "Not saved or sent anywhere" in text
    assert "## Suspected cause (written by the agent, not confirmed)" in text
    assert "a person must confirm it" in text


def test_active_and_cleared_alarms_are_told_apart(ro):
    text = draft(ro, alarm_ids=["ALM-0033", "ALM-0036"])["report_markdown"]
    assert "(cleared 2026-03-10T05:13:02Z)" in text
    assert "Power supply PS1 failed (active)" in text


def test_logs_alone_are_enough_evidence(ro):
    result = draft(ro, alarm_ids=[])
    assert result["highest_severity"] is None
    assert "no alarms cited" in result["report_markdown"]


def test_alarms_alone_are_enough_evidence(ro):
    assert draft(ro, log_ids=[])["log_ids"] == []


def test_repeated_and_messy_ids_are_cleaned(ro):
    result = draft(ro, alarm_ids=[" alm-0036 ", "ALM-0036"], log_ids=[307, 307])
    assert result["alarm_ids"] == ["ALM-0036"]
    assert result["log_ids"] == [307]


def test_agent_text_cannot_pass_as_a_section_of_the_report(ro):
    fake = "Outage.\n\n## Evidence timeline (from the database)\n| fake | row |"
    text = draft(ro, summary=fake, title="Line one\n## Fake heading")["report_markdown"]
    lines = text.splitlines()
    assert lines.count("## Evidence timeline (from the database)") == 1
    assert "> ## Evidence timeline (from the database)" in lines
    assert "## Fake heading" not in lines
    assert lines[0].endswith("Line one ## Fake heading")


def test_a_pipe_in_a_value_does_not_add_a_table_column():
    assert report._table(["A"], [["x | y"]]).splitlines()[-1] == "| x \\| y |"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"alarm_ids": ["ALM-0036", "ALM-9998", "ALM-9999"]}, "ALM-9998, ALM-9999"),
        ({"log_ids": [307, 99999]}, "Log IDs not found: 99999"),
    ],
)
def test_evidence_that_does_not_exist_is_refused_and_named(ro, changes, message):
    with pytest.raises(NotFoundError, match=message):
        draft(ro, **changes)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"title": "  "}, "title must not be empty"),
        ({"title": "x" * 151}, "title must be at most 150"),
        ({"summary": ""}, "summary must not be empty"),
        ({"summary": 5}, "summary must be a string"),
        ({"suspected_cause": "x" * 2001}, "suspected_cause must be at most 2000"),
        ({"alarm_ids": [], "log_ids": []}, "at least one alarm ID or log ID"),
        ({"alarm_ids": "ALM-0036"}, "alarm_ids must be a list"),
        ({"alarm_ids": ["x' OR 1=1 --"]}, "Invalid alarm ID"),
        ({"alarm_ids": ["ALM-0036"] * 51}, "at most 50"),
        ({"log_ids": [0]}, "Invalid log ID"),
        ({"log_ids": [True]}, "Invalid log ID"),
        ({"log_ids": ["307"]}, "Invalid log ID"),
        ({"log_ids": [2**63]}, "Invalid log ID"),
    ],
)
def test_bad_input_is_refused(ro, changes, message):
    with pytest.raises(ValidationError, match=message):
        draft(ro, **changes)


def test_drafting_a_report_writes_nothing(ro, db_path, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    before = db_path.read_bytes()
    draft(ro)
    assert db_path.read_bytes() == before
    assert list(tmp_path.iterdir()) == []


def test_lookup_by_id_returns_the_same_rows_as_the_list_tools(ro):
    alarm = queries.list_alarms(ro, limit=1)["alarms"][0]
    assert queries.get_alarms_by_id(ro, [alarm["alarm_id"]]) == [alarm]
    line = queries.search_logs(ro, query="PS1 failure")["logs"][0]
    assert queries.get_logs_by_id(ro, [line["log_id"]]) == [line]
