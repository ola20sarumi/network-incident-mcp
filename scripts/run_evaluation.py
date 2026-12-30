"""Ask an AI agent the evaluation questions and save what it did.

Each question runs in its own new Claude Code session, in an empty temporary folder.
The session gets only this project's MCP tools: no file, shell or web tools, no
memory and no user settings. It is sent the question text and nothing else.

A run that used any other tool, or didn't finish, is void. It is saved separately
and doesn't count. To see how much answers vary, repeat the whole set with --run 2,
--run 3 and so on. Within one run number, a question that already has a valid answer is
skipped, so the first valid answer is always the one that is kept.

This script does not score anything. See evaluation/rubric.md.

Needs the Claude Code CLI (signed in) and the optional extra. Runs use your own
Claude plan or API credit.
    uv sync --extra rag
    uv run --extra rag python scripts/run_evaluation.py --model claude-opus-5-6
    uv run --extra rag python scripts/run_evaluation.py --model claude-opus-5-6 --run 2 --only Q01
"""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from network_incident_mcp.config import DB_ENV_VAR
from network_incident_mcp.seed import build_database

REPO_ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_PATH = REPO_ROOT / "evaluation" / "questions.json"
RESULTS_PATH = REPO_ROOT / "evaluation" / "results"

SERVER_NAME = "network-incident"
TOOL_PREFIX = f"mcp__{SERVER_NAME}__"
TIMEOUT_SECONDS = 300
PARALLEL_RUNS = 3

# When this script is started from inside Claude Code, that session's variables must
# not reach the new sessions. Only the ones needed to sign in are kept.
KEEP_CLAUDE_VARS = {"CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR"}


def read_run(lines: Iterable[str], canary: str) -> dict[str, Any]:
    """Turn the CLI's stream of JSON events into one record.

    "void_reasons" is empty for a valid run.
    """
    offered: list[str] = []
    connected = False
    calls: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    final: dict[str, Any] = {}

    for line in lines:
        if not line.strip():
            continue
        event = json.loads(line)
        if event["type"] == "system" and event.get("subtype") == "init":
            offered = event["tools"]
            connected = any(
                s["name"] == SERVER_NAME and s["status"] == "connected"
                for s in event["mcp_servers"]
            )
        elif event["type"] in ("assistant", "user"):
            content = event["message"]["content"]
            for block in content if isinstance(content, list) else []:
                if block["type"] == "tool_use":
                    call = {"tool": block["name"], "input": block["input"], "result": None}
                    calls.append(call)
                    by_id[block["id"]] = call
                elif block["type"] == "tool_result" and block["tool_use_id"] in by_id:
                    by_id[block["tool_use_id"]]["result"] = _result_text(block["content"])
        elif event["type"] == "result":
            final = event

    record = {
        "answer": final.get("result"),
        "tool_calls": calls,
        "models_used": sorted(final.get("modelUsage", {})),
        "seconds": round(final.get("duration_ms", 0) / 1000, 1),
        "list_price_usd": final.get("total_cost_usd"),
    }
    reasons = []
    if not connected:
        reasons.append("the MCP server was not connected")
    for name in sorted({*offered, *(c["tool"] for c in calls)}):
        if not name.startswith(TOOL_PREFIX):
            reasons.append(f"another tool was available or used: {name}")
    if final.get("subtype") != "success" or final.get("is_error") or not final.get("result"):
        reasons.append("the session did not finish with an answer")
    if canary in json.dumps(record):
        reasons.append("the canary string appeared, so evaluation data leaked")
    return {**record, "void_reasons": reasons}


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content)


def ask(question: str, model: str, claude: str, db_path: Path, canary: str) -> dict[str, Any]:
    """Run one question in a new, isolated session."""
    env = {
        k: v for k, v in os.environ.items() if not k.startswith("CLAUDE") or k in KEEP_CLAUDE_VARS
    }
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    server = {
        "command": sys.executable,
        "args": ["-m", "network_incident_mcp.server"],
        "env": {DB_ENV_VAR: str(db_path)},
    }
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        config = Path(temp) / "mcp.json"
        config.write_text(json.dumps({"mcpServers": {SERVER_NAME: server}}), "utf-8")
        empty = Path(temp) / "empty"
        empty.mkdir()
        command = [claude, "-p", "--model", model]
        command += ["--tools", ""]  # no built-in tools
        command += ["--strict-mcp-config", "--mcp-config", str(config)]
        command += ["--setting-sources", "", "--disable-slash-commands"]
        command += ["--allowedTools", f"mcp__{SERVER_NAME}", "--permission-mode", "dontAsk"]
        command += ["--no-session-persistence", "--output-format", "stream-json", "--verbose"]
        try:
            done = subprocess.run(
                command,
                input=question,
                capture_output=True,
                encoding="utf-8",
                cwd=empty,
                env=env,
                timeout=TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return {"void_reasons": [f"no answer within {TIMEOUT_SECONDS} seconds"]}
    if done.returncode != 0:
        print(done.stderr[-500:], file=sys.stderr)
    return read_run(done.stdout.splitlines(), canary)


def save(record: dict[str, Any], results: Path) -> Path:
    """Valid runs go to <id>.json. Void runs are kept too, under void/, and never replaced."""
    path = results / f"{record['id']}.json"
    if record["void_reasons"]:
        stamp = record["run_at"].replace(":", "")
        path = results / "void" / f"{record['id']}-{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    # "x" refuses to overwrite an existing file.
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return path


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the evaluation questions.")
    parser.add_argument("--model", required=True, help="full model name, e.g. claude-opus-5-6")
    parser.add_argument("--only", nargs="+", metavar="ID", help="question IDs, e.g. Q01 Q02")
    parser.add_argument("--run", type=int, default=1, help="run number (default 1)")
    args = parser.parse_args()
    if args.run < 1:
        parser.error("--run must be 1 or higher")

    claude = shutil.which("claude")
    if claude is None:
        sys.exit("The Claude Code CLI was not found.")
    if importlib.util.find_spec("chromadb") is None:
        sys.exit("Similar-incident search is not installed. Run: uv sync --extra rag")
    # The saved commit must describe exactly what was tested.
    if _git("status", "--porcelain", "--", "src", "scripts", "evaluation/questions.json"):
        sys.exit("Commit your changes to src, scripts and questions.json first.")
    commit = _git("rev-parse", "HEAD")

    question_set = json.loads(QUESTIONS_PATH.read_text("utf-8"))
    canary = question_set["canary"].split("canary GUID ")[1]
    known = {q["id"] for q in question_set["questions"]}
    if unknown := set(args.only or []) - known:
        sys.exit(f"Unknown question IDs: {', '.join(sorted(unknown))}")

    results = RESULTS_PATH / args.model / f"run-{args.run}"
    todo = []
    for q in question_set["questions"]:
        if args.only and q["id"] not in args.only:
            continue
        if (results / f"{q['id']}.json").exists():
            print(f"{q['id']}: already has a valid run, skipped")
        else:
            todo.append(q)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        db_path = Path(temp) / "network.db"
        build_database(db_path)

        def run(q: dict[str, Any]) -> bool:
            started = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            outcome = ask(q["question"], args.model, claude, db_path, canary)
            record = {
                "id": q["id"],
                "question": q["question"],
                "model": args.model,
                "run": args.run,
                "run_at": started,
                "server_commit": commit,
                **outcome,
            }
            save(record, results)
            reasons = "; ".join(record["void_reasons"])
            print(f"{q['id']}: {'VOID, ' + reasons if reasons else 'valid'}", flush=True)
            return not reasons

        with ThreadPoolExecutor(PARALLEL_RUNS) as pool:
            valid = list(pool.map(run, todo))

    print(f"{sum(valid)} valid, {len(valid) - sum(valid)} void")
    if not all(valid):
        sys.exit(1)


if __name__ == "__main__":
    main()
