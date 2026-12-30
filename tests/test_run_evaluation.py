"""The evaluation runner must notice unfair runs and never replace a valid one.

No AI is called here: the tests feed in the kind of events the CLI prints.
"""

import json

import pytest
from run_evaluation import read_run, save

TOOL = "mcp__network-incident__list_alarms"
CANARY = "secret-canary"


def events(offered=(TOOL,), used=TOOL, result="{}", status="connected", **final):
    end = {"type": "result", "subtype": "success", "result": "The answer.", "duration_ms": 1500}
    return [
        json.dumps(event)
        for event in [
            {
                "type": "system",
                "subtype": "init",
                "tools": list(offered),
                "mcp_servers": [{"name": "network-incident", "status": status}],
            },
            {
                "type": "assistant",
                "message": {
                    "content": [{"type": "tool_use", "id": "t1", "name": used, "input": {}}]
                },
            },
            {
                "type": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "t1",
                            "content": [{"type": "text", "text": result}],
                        }
                    ]
                },
            },
            {**end, **final},
        ]
    ]


def test_a_clean_run_is_valid_and_keeps_the_answer_and_tool_calls():
    record = read_run(events(result='{"count": 0}'), CANARY)
    assert record["void_reasons"] == []
    assert record["answer"] == "The answer."
    assert record["tool_calls"] == [{"tool": TOOL, "input": {}, "result": '{"count": 0}'}]
    assert record["seconds"] == 1.5


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"used": "Read"}, "another tool was available or used: Read"),
        ({"offered": (TOOL, "WebSearch")}, "WebSearch"),
        ({"status": "failed"}, "not connected"),
        ({"subtype": "error_max_turns"}, "did not finish"),
        ({"is_error": True}, "did not finish"),
        ({"result": f"leaked {CANARY}"}, "canary"),
    ],
)
def test_an_unfair_or_unfinished_run_is_void(changes, reason):
    assert reason in " ".join(read_run(events(**changes), CANARY)["void_reasons"])


def test_no_output_at_all_is_void():
    assert read_run([], CANARY)["void_reasons"]


def test_a_valid_run_is_never_replaced(tmp_path):
    record = {"id": "Q01", "run_at": "2026-12-30T10:00:00Z", "void_reasons": []}
    assert save(record, tmp_path) == tmp_path / "Q01.json"
    with pytest.raises(FileExistsError):
        save(record, tmp_path)


def test_void_runs_are_kept_apart(tmp_path):
    record = {"id": "Q01", "run_at": "2026-12-30T10:00:00Z", "void_reasons": ["x"]}
    assert save(record, tmp_path).parent == tmp_path / "void"
    assert not (tmp_path / "Q01.json").exists()
