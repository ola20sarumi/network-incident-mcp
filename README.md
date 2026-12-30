# network-incident-mcp

[![CI](https://github.com/ola20sarumi/network-incident-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/ola20sarumi/network-incident-mcp/actions/workflows/ci.yml)

An [MCP](https://modelcontextprotocol.io/) server that lets an AI agent investigate
network faults. The agent can list alarms, inspect devices and the links between
them, and search device logs.

> **All data is simulated.** Every device, site, alarm, log line and incident is
> invented. IP addresses come only from the ranges reserved for documentation
> (RFC 5737) and hostnames use the reserved `.example` domain (RFC 2606). Nothing
> here describes a real network or company.

<!-- Demo GIF placeholder. Record an agent investigating fault F1 and save it as docs/demo.gif -->
*Demo GIF coming soon.*

## The problem

When a network fails, engineers face a flood of alarms. Many are only symptoms.
When one switch dies, every device behind it also raises alarms. Finding the real
cause means following the topology upstream and confirming the cause in the logs.

This project gives an AI agent safe, read-only tools to do that investigation on a
realistic simulated network with **four planted faults** whose true root causes are
known. This makes it possible to check whether an agent finds the right cause.

## Architecture

```mermaid
flowchart TD
    client["AI client<br/>(Claude Desktop, Claude Code, MCP Inspector)"]
    server["server.py<br/>MCP layer: tool definitions, errors to ToolError"]
    validation["validation.py<br/>input checks"]
    queries["queries.py<br/>parameterised SQL, result limits"]
    report["report.py<br/>draft report from checked evidence"]
    similar["similar.py (optional)<br/>local embeddings + in-memory ChromaDB"]
    db[("data/network.db<br/>SQLite, opened read-only")]
    seed["seed.py<br/>builds the simulated data"]
    key["evaluation/answer_key.json<br/>evaluation only"]

    client -- "MCP over stdio" --> server
    server --> validation
    server --> queries
    server --> similar
    server --> report
    report --> queries
    queries -- "mode=ro" --> db
    similar -- "reads past incidents" --> db
    seed -- writes --> db
    seed -- writes --> key
    server -. "never reads" .-> key
```

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git.
uv installs the right Python version for you.

```
git clone https://github.com/ola20sarumi/network-incident-mcp.git
cd network-incident-mcp
uv sync
uv run network-incident-seed      # builds data/network.db
uv run pytest                     # optional: run the tests
```

The seed command ends by printing this line.

```
4 sites, 20 devices, 20 links, 50 alarms, 368 logs, 30 incidents
```

To try the tools by hand, see [Checking the server with MCP Inspector](docs/testing-with-inspector.md).

### Similar-incident search (optional)

`find_similar_incidents` needs extra libraries (sentence-transformers, ChromaDB and
PyTorch, about 1 GB in total), so they are not installed by default.

```
uv sync --extra rag
```

The first search downloads a small embedding model
([all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2))
from Hugging Face once. No account or API key is needed, and after that it runs
offline. Without the extra, the other four tools work normally and
`find_similar_incidents` returns a message saying how to install it.

### With Docker

```
docker build -t network-incident-mcp .
docker run --rm -i network-incident-mcp
```

The image builds its own database, runs as a non-root user and doesn't contain the
answer key. `-i` keeps stdin open, which MCP over stdio needs. The image includes the
core server only, without the optional similar-incident search.

## Client setup

In the examples below, replace `/path/to/network-incident-mcp` with the folder you cloned.

### Claude Code

```
claude mcp add network-incident -- uv --directory /path/to/network-incident-mcp run network-incident-mcp
```

### Claude Desktop

Add the following to `claude_desktop_config.json` (Settings → Developer → Edit Config),
then restart Claude Desktop.

```json
{
  "mcpServers": {
    "network-incident": {
      "command": "uv",
      "args": ["--directory", "/path/to/network-incident-mcp", "run", "network-incident-mcp"]
    }
  }
}
```

On Windows, write the path with double backslashes, e.g. `"C:\\Users\\you\\network-incident-mcp"`.

If you installed the optional extra, add `"--extra", "rag"` after `"run"` (or
`--extra rag` after `run` in the Claude Code command).

To use the Docker image instead, set `"command": "docker"` and
`"args": ["run", "--rm", "-i", "network-incident-mcp"]`.

The database location can be changed with the `NETWORK_INCIDENT_DB` environment variable.

## Tools

All five tools are read-only and marked with `readOnlyHint`.

| Tool | Parameters | Returns |
|---|---|---|
| `list_alarms` | `severity` (critical/major/minor/warning/info), `site`, `since` (ISO 8601), `limit` (1–100, default 20) | Alarms, newest first, active and cleared |
| `get_device_status` | `device_id` | Device details, status, active alarms, and the upstream and downstream devices with link status |
| `search_logs` | `query` (text), `device_id`, `start`, `end`, `limit` (1–200, default 50). At least one filter is required. | Log lines, oldest first |
| `find_similar_incidents` (optional extra) | `description` (the symptoms in plain words), `top_k` (1–10, default 3) | Past incidents with a `similarity` score (0–1), their root cause and fix, and `sources` (the incident IDs) |
| `draft_incident_report` | `title`, `summary`, `suspected_cause`, `alarm_ids`, `log_ids`. At least one ID is required. | A draft report in Markdown, with the devices and timeline filled in from the database |

List results include `count`, `total_matching` and `truncated`, so the agent knows
when it isn't seeing everything. Bad input returns a tool error that says how to
fix it, e.g. `Device 'sw-hq-dist-1' not found. Did you mean: 'sw-hq-dist-01'?`

The simulated "now" is `2026-03-10T12:00:00Z`.

## Example questions

- "Several switches at Harbor HQ are unreachable. What is the root cause?"
- "Why can't Ridge Branch reach HQ since this morning?"
- "Is the WAN link at Meadow stable? What do the logs say about it?"
- "Summit users report slow access to HQ but nothing is down. Investigate."
- "Is sw-meadow-acc-01 a problem?"
- "Draft an incident report for this morning's outage at Harbor HQ."
- "Have we seen anything like the Summit latency problem before, and how was it fixed?"

## Evaluation

Two Claude models answered 15 questions using only this server's tools. The questions
cover the four planted faults (8), simple lookups (3), distractors that look like causes
but aren't (2), and things the data can't answer (2).

| Model | Runs of all 15 questions | Score out of 90 |
|---|---|---|
| Claude Opus 5.6 | 3 | 87, 89 and 88 |
| Claude Sonnet 5.6 | 1 | 89 |

These scores don't rank the models. Nearly every answer got full marks, so the questions
are too easy to separate them. Claude Opus 5.6 suggested the scores, including those for
its own answers, and the project owner confirmed them.

The [results](evaluation/results.md) explain the lost points and a weakness found in one
question. The [questions](evaluation/questions.json), [rubric](evaluation/rubric.md) and
[full transcripts](evaluation/results) are included.

Every question ran in a new session in an empty folder, without file, shell or web tools.
To repeat the runs with another model, you need the Claude Code CLI and the optional
extra. The runs use your own Claude plan or API credit.

```
uv run --extra rag python scripts/run_evaluation.py --model <model-name> --run 1
```

## Design decisions

- **The database layer doesn't import MCP.** `queries.py` is plain Python and SQL;
  `server.py` is thin MCP wiring. Each part can be tested and understood on its own.
- **Read-only at two levels.** SQLite opens the file with `mode=ro`, so every write
  fails. In Docker the database is also owned by root while the server runs as an
  unprivileged user. The `readOnlyHint` annotation tells clients, but isn't relied on.
- **No SQL injection.** Values always go into SQL as `?` parameters. `LIKE` searches
  escape `%`, `_` and `\`. IDs, severities and timestamps are validated before any SQL runs.
- **Errors help the agent recover.** Expected problems raise `ToolError` with a fix
  hint; unexpected bugs show only a generic message and are logged.
- **An unknown device is an error, not an empty list.** An empty list would look like
  "no problems" to an agent.
- **Repeatable data.** One seed and a fixed simulated time produce identical data on
  every machine and Python version (checked by a fingerprint test on 3.11–3.13).
  Random numbers come only from `random()`, the method whose sequence Python guarantees.
- **Answers are kept away from the agent.** The database holds only symptoms. The
  answer key is used only for evaluation, carries a canary string, and tests check
  that no tool ever returns it. See [evaluation/README.md](evaluation/README.md).
- **Reports are drafts with checked evidence.** The agent writes the summary and the
  suspected cause, and cites alarm and log IDs. The server refuses IDs that don't exist
  and fills in the devices and timeline itself. The agent's text is shown as a quote, so
  it can't pass as checked facts. The draft is returned and never saved or sent.
- **The history hints, it doesn't answer.** Past incidents of the same kind as a planted
  fault always happened on other devices. Similar-incident search can suggest what to
  check, but the agent still has to find the faulty device in the alarms and logs.
- **Similar-incident search matches symptoms.** Only each past incident's title and
  symptoms are embedded, because the agent describes symptoms, not causes.
- **The search index is built in memory on first use.** Embedding 30 incidents takes
  under a second, so there is no index file that could go out of date. ChromaDB's
  anonymous usage reporting is turned off.
- **RAG is optional.** The libraries are large, so the core server installs without
  them. On Linux, PyTorch comes from its CPU-only index, which avoids GPU libraries
  the project never uses.
- **The model is pinned.** The embedding model is loaded from one exact Hugging Face
  commit and never runs code that comes with it, so its files can't change unnoticed.
- **Dependencies are watched.** Dependabot proposes updates for Python packages and
  GitHub Actions every week. CI scans the locked dependencies for known vulnerabilities
  on every push and every Monday. Advisories that have no fix yet and can't be reached
  in this project are ignored with a written reason in the workflow.

## Testing and quality

```
uv run pytest           # core tests (similar-incident tests are skipped without the extra)
uv sync --extra rag
uv run pytest --cov     # every test, with branch coverage (fails below 95%)
uv run pytest -m "not slow"   # quick run that skips the tests loading the real model
uv run ruff check       # lint
uv run ruff format --check
uv run mypy             # type check
```

Measured locally on Windows 11 with Python 3.12 and the `rag` extra installed,
**261 tests pass with 99% branch coverage** (99.13%). Without the extra, 241 pass and
the 20 similar-incident tests are skipped. The tests cover normal use, empty results,
invalid input, SQL injection attempts, read-only enforcement, answer-key leakage,
end-to-end calls through an MCP client (in memory and as a subprocess over stdio),
draft reports, the evaluation questions and runner, and
similar-incident search with both a small stand-in and the real embedding model.

CI runs lint and mypy, the core tests on Python 3.11, 3.12 and 3.13, the full suite
with the real model and coverage, a dependency vulnerability scan, the test suite
inside Docker, and a check that the Docker image works as an MCP server.

## Limitations

- **Simulated data only.** Small, static and hand-designed. Real networks are larger,
  noisier and change over time.
- **Four faults.** That's enough for a demo and a small evaluation, not a benchmark.
- **The answer key is public.** Anyone can read it here. For a fair evaluation, the
  agent must reach the data only through the MCP tools, without file access to this
  repository.
- **Simplified logs.** Lines look like syslog but don't follow RFC 5424 exactly.
- **Local stdio only.** No HTTP transport or authentication, because the server runs
  on your own machine.
- **Small search model, small history.** all-MiniLM-L6-v2 is a compact English model,
  and there are only 30 past incidents. Similarity scores rank results; they are not
  probabilities, and there is no fixed score that means "a match".
- **A slow first search.** The first call loads the model, which took about 15 seconds
  locally. Later calls are fast.
- **A small evaluation.** It has 15 questions, few runs and two models from one company.
  The scores show how those runs went and aren't a general measure of accuracy.
- **Reports check that evidence exists, not what it proves.** A draft can cite real log
  lines and still draw the wrong conclusion, so a person must review it.

## Project status

All six phases of the [plan](PLAN.md) are complete. They cover the simulated data, the
MCP server, the tests, the publishable version, similar-incident search with local
embeddings (RAG), and the draft report tool with the evaluation.

## Built with

Built with [Claude Code](https://claude.com/claude-code) as a pair-programming
assistant. The design, phases and review decisions are documented in [PLAN.md](PLAN.md).

## License

[MIT](LICENSE)
