# network-incident-mcp: Project Plan

Status: **approved 2026-12-29.**

Decisions:
- Package manager: **uv**
- License: **MIT**
- Generated database: **gitignored**; build it with one command
- Docker: **GitHub Actions** builds the image and runs the tests inside it
  (Docker isn't installed on the dev machine)

A Python MCP server that lets an AI agent investigate network faults using
**simulated data only**. Everything runs locally, with no Azure, no paid
services and no API keys.

Phases 1–4 make up the first publishable version. Phases 5–6 come after that
version is published.

---

## 0. MCP SDK version (checked 2026-12-29)

- The latest stable version of the `mcp` package on PyPI is **2.4.1** (Dec 23, 2026). It needs Python >= 3.11.
- In v2 the high-level server class is **`MCPServer`**, imported with
  `from mcp.server import MCPServer`.
- The v1 import `from mcp.server.fastmcp import FastMCP` that many tutorials use
  **does not work in v2**.
- Tools are registered with `@mcp.tool()`. The input schema comes from the type hints and the docstring.
- v2 has a `Client` class (`from mcp import Client`), and the docs say servers can be
  tested in memory from pytest.
- `mcp dev server.py` (from `mcp[cli]`) opens MCP Inspector.
- **Still to check before Phase 2:** how tool errors are reported, how to run over
  stdio, the stdio client, and the name of the in-memory test helper. I'll read
  those pages of the official docs and show what they say before using them.
- Pin: `mcp>=2.4,<3`.

---

## 1. Architecture

```
 AI client (Claude Desktop / Claude Code / MCP Inspector)
        │  MCP over stdio
        ▼
 server.py       MCP layer: tool names, descriptions, turns errors into tool errors
        │  plain Python function calls
        ▼
 validation.py   checks and normalises inputs (enums, IDs, timestamps, limits)
 queries.py      database layer: parameterised SQL, returns dicts, no MCP imports
        │  read-only connection (sqlite URI "mode=ro")
        ▼
 data/network.db  built by seed.py (fixed random seed)

 evaluation/answer_key.json   written by seed.py, never read by the server
```

Design rules:
- `queries.py` and `validation.py` never import `mcp`. They are plain Python,
  easy to test and easy to explain.
- `server.py` stays thin. Each tool validates its input, calls one query function and returns the result.
- Read-only access is enforced by SQLite itself (`file:...?mode=ro`), so a write fails even if the code has a bug.
- The DB path comes from the env var `NETWORK_INCIDENT_DB`, with a default of `data/network.db`.
  If the file is missing, the server stops with a message telling you how to create it.

---

## 2. Folder structure

```
network-incident-mcp/
├── pyproject.toml              # dependencies, ruff and pytest config
├── README.md
├── LICENSE
├── PLAN.md
├── .gitignore
├── .dockerignore
├── Dockerfile
├── .github/workflows/ci.yml    # ruff + pytest (+ Docker build and test)
├── src/network_incident_mcp/
│   ├── __init__.py
│   ├── config.py               # DB path and constants (limits, "simulated now")
│   ├── models.py               # plain dataclasses that mirror the tables
│   ├── topology.py             # sites, devices, links
│   ├── faults.py               # the 4 planted faults + 1 distractor
│   ├── background.py           # routine alarms and logs (noise)
│   ├── past_incidents.py       # 30 resolved incidents
│   ├── seed.py                 # builds the DB and writes the answer key
│   ├── queries.py              # database layer
│   ├── report.py               # draft incident reports
│   ├── validation.py           # input checks + ValidationError
│   └── server.py               # MCP tools
├── data/                       # generated network.db (gitignored)
├── evaluation/
│   ├── answer_key.json         # for evaluation only, never exposed by tools
│   ├── questions.json          # 15 questions with expected answers
│   ├── rubric.md               # how answers are scored
│   ├── results.md              # scores and reasons
│   └── results/                # transcripts of the runs
├── scripts/
│   ├── docker_smoke_test.py    # checks the Docker image over stdio
│   └── run_evaluation.py       # runs the evaluation questions
└── tests/
    ├── conftest.py             # builds a fresh DB in a temp folder
    ├── test_seed.py
    ├── test_validation.py
    ├── test_queries.py
    ├── test_no_leakage.py
    └── test_e2e_client.py
```

---

## 3. Database schema (SQLite)

### sites
| column | type | notes |
|---|---|---|
| site_id | TEXT PK | e.g. `hq`, `ridge` |
| name | TEXT | invented, e.g. "Harbor HQ" |
| city | TEXT | invented |
| region | TEXT | |

### devices
| column | type | notes |
|---|---|---|
| device_id | TEXT PK | e.g. `sw-hq-dist-01` |
| hostname | TEXT | `sw-hq-dist-01.hq.example` |
| device_type | TEXT | CHECK in (router, switch, firewall) |
| role | TEXT | edge / core / wan / distribution / access |
| vendor | TEXT | invented vendor names |
| model | TEXT | invented |
| site_id | TEXT FK → sites | |
| mgmt_ip | TEXT | RFC 5737 ranges only |
| status | TEXT | CHECK in (up, down, degraded, maintenance) |
| last_seen | TEXT | ISO 8601 UTC |

### links
| column | type | notes |
|---|---|---|
| link_id | INTEGER PK | |
| upstream_device_id | TEXT FK → devices | |
| downstream_device_id | TEXT FK → devices | |
| upstream_interface | TEXT | e.g. `Gi0/1` |
| downstream_interface | TEXT | |
| status | TEXT | CHECK in (up, down) |
| | | UNIQUE(upstream_device_id, downstream_device_id) |

### alarms
| column | type | notes |
|---|---|---|
| alarm_id | TEXT PK | `ALM-0001` |
| device_id | TEXT FK → devices | |
| severity | TEXT | CHECK in (critical, major, minor, warning, info) |
| alarm_type | TEXT | e.g. `LINK_DOWN`, `UNREACHABLE` |
| message | TEXT | |
| raised_at | TEXT | ISO 8601 UTC |
| cleared_at | TEXT NULL | NULL means still active |

### logs
| column | type | notes |
|---|---|---|
| log_id | INTEGER PK | |
| device_id | TEXT FK → devices | |
| timestamp | TEXT | ISO 8601 UTC |
| level | TEXT | syslog levels (emerg … debug) |
| facility | TEXT | e.g. `LINK`, `OSPF`, `ENV`, `CONFIG` |
| message | TEXT | |

### incidents (past, resolved)
| column | type | notes |
|---|---|---|
| incident_id | TEXT PK | `INC-1001` |
| title | TEXT | |
| severity | TEXT | |
| site_id | TEXT FK → sites | |
| opened_at | TEXT | |
| resolved_at | TEXT | |
| symptoms | TEXT | |
| root_cause | TEXT | |
| resolution | TEXT | |

### incident_devices
| column | type | notes |
|---|---|---|
| incident_id | TEXT FK → incidents | |
| device_id | TEXT FK → devices | PK(incident_id, device_id) |

Indexes: `alarms(raised_at)`, `alarms(device_id)`, `logs(device_id, timestamp)`.

### Data rules
- `random.Random(42)` drives all generated data, so every run builds the same database.
- A fixed "simulated now" (`2026-03-10T12:00:00Z`) is used as the reference point for all timestamps.
- Counts: 20 devices, 50 alarms, about 350 log lines, 30 past incidents.
- All names are invented. IPs come only from RFC 5737 ranges (`192.0.2.0/24`,
  `198.51.100.0/24`, `203.0.113.0/24`) and domains only from `.example`.

### Topology (20 devices)
| Site | Devices | Count |
|---|---|---|
| Harbor HQ (`hq`) | 1 firewall, 2 routers, 1 core switch, 1 distribution switch, 5 access switches under the distribution switch | 10 |
| Ridge (`ridge`) | 1 firewall, 1 router, 2 switches | 4 |
| Meadow (`meadow`) | 1 firewall, 1 router, 2 switches | 4 |
| Summit (`summit`) | 1 router, 1 switch | 2 |

The branch routers connect back to the HQ routers over the WAN.

---

## 4. MCP tools (all read-only)

```python
list_alarms(
    severity: Literal["critical", "major", "minor", "warning", "info"] | None = None,
    site: str | None = None,
    since: str | None = None,      # ISO 8601
    limit: int = 20,               # 1–100
)

get_device_status(device_id: str)

search_logs(
    query: str | None = None,      # case-insensitive substring, 1–200 chars
    device_id: str | None = None,
    start: str | None = None,      # ISO 8601
    end: str | None = None,        # ISO 8601
    limit: int = 50,               # 1–200
)
```

What each tool returns:
- `list_alarms`: alarms, newest first, plus `count`, `total_matching`, `truncated`.
- `get_device_status`: the device's details, its `upstream` and `downstream` devices (with link status),
  and its active alarm count.
- `search_logs`: matching log lines, oldest first, plus `count`, `total_matching`, `truncated`.

Validation and errors:
- **Device and site IDs:** must match `^[a-z0-9-]{1,64}$`. An unknown ID gets a helpful error with a
  "did you mean" suggestion (`difflib.get_close_matches`).
- **Timestamps:** parsed with `datetime.fromisoformat`, and `start` must come before `end`.
- **`search_logs`:** at least one filter is required.
- **Search text:** `LIKE ? ESCAPE '\'` treats `%` and `_` as plain text.
- **SQL safety:** every value goes in as a `?` parameter. User input is never pasted into the SQL text.
- **Bad input:** raises `ValidationError` in the database layer, and the MCP layer reports it as a tool
  error. The exact v2 error mechanism will be confirmed from the docs first.

---

## 5. Planted faults

| # | Fault | What the agent can see | Root cause (answer key only) |
|---|---|---|---|
| F1 | Failed distribution switch `sw-hq-dist-01` | status `down`; critical UNREACHABLE / uplink-down alarms on **5 downstream access switches**; PSU warnings in its logs before it went silent | Power supply failure on the distribution switch. The downstream alarms are only symptoms. |
| F2 | Firewall policy change at Ridge | VPN tunnel down alarm on `rtr-ridge-01` (router `degraded`, firewall still `up`); a "policy commit" log line just before the outage | A firewall rule change blocked IPsec traffic to HQ |
| F3 | Flapping WAN link at Meadow | repeated raise/clear major alarms; rising CRC errors; interface up/down logs | Faulty optic on `rtr-meadow-01` Gi0/1 |
| F4 | Quiet routing fault Summit ↔ HQ | only minor/warning alarms; OSPF neighbor stuck in ExStart; "MTU mismatch" logs after a maintenance window | Interface MTU changed during maintenance on `rtr-hq-02` |

Distractors (to make it less trivial):
- One device in planned `maintenance` that isn't a fault.
- Old alarms that are already cleared.
- Background info and notice logs.
- Past incidents that look *similar* to the planted faults but aren't copies. These are useful for RAG in Phase 5.

Keeping the answers hidden:
- The database holds only symptoms. There's no answer column or answer table.
- `evaluation/answer_key.json` sits outside the package and is excluded from the Docker image.
- `test_no_leakage.py` checks that the server code never references the answer key or the evaluation folder.

---

## 6. Phases

### Phase 1: Simulated data
- One command (`uv run network-incident-seed`) builds the DB from `topology.py`, `faults.py`,
  `background.py` and `past_incidents.py`.
- Tests:
  - two runs produce identical data (compared with `iterdump()`)
  - row counts are right
  - foreign keys are valid
  - IPs are documentation-only
  - each fault's evidence is in the DB

### Phase 2: MCP server
- Read the v2 docs first, covering tool errors, stdio, the client and the testing helper.
- `validation.py`, `queries.py`, `server.py` with the 3 tools.

### Phase 3: Tests
- Normal use, empty results, invalid input (bad enum, bad dates, start after end, limit 0 or
  10 000, unknown IDs).
- SQL injection attempts such as `' OR 1=1 --` and `x'; DROP TABLE logs;--`, after which the tables
  must still be intact.
- A check that writes fail on the read-only connection.
- One end-to-end test through the official MCP client.
- Step-by-step MCP Inspector instructions (`mcp dev`, which needs Node.js).

### Phase 4: Publishable version
- Dockerfile (python slim image, builds the DB at image build time, runs as non-root).
- GitHub Actions: ruff + pytest on Python 3.11 and 3.13, then a Docker build that runs the tests inside the image.
- Raise the open checklist items for this phase (type checker, coverage, pre-commit), see section 9.
- README sections:
  - the problem
  - architecture diagram in Mermaid
  - quick start
  - client setup (Claude Desktop / Claude Code)
  - tool list
  - example questions
  - design decisions
  - limitations
  - demo GIF placeholder
  - a clear statement that all data is simulated
  - a note that it was built with Claude Code
  - no results that weren't measured
- **Stop here** so you can publish.

### Phase 5: RAG (after publishing) - done 2026-12-29
- `find_similar_incidents(description, top_k)` using local sentence-transformers
  (all-MiniLM-L6-v2) and an in-memory ChromaDB collection. It returns similarity scores
  and incident IDs as sources.
- It's an optional install (`uv sync --extra rag`, about 1 GB) so the core server stays light.
  On Linux, PyTorch comes from its CPU-only index.
- Decisions approved before building it.
  1. A data fix. Three of the four faults had a past incident with the same cause on the
     same device, which would have given the answers away. Fault-like incident types now
     happen only on other devices.
  2. RAG is an optional extra.
  3. The Docker image stays core-only. The full suite with the real model runs in its own CI job.
- Only title and symptoms are embedded (not the root cause), the index is built in memory
  on first use, and ChromaDB telemetry is off.

### Phase 6: Report and evaluation - done 2026-12-30
- `draft_incident_report`: returns a draft only, and never sends or saves anything.
- 15 evaluation questions with expected answers, a scoring rubric and a results table
  filled in only from real runs.
- Evaluation hygiene (section 9): during runs the agent uses only the MCP tools and has
  no file access to this repo.
- Decisions approved before building it.
  1. The agent supplies the title, summary, suspected cause and evidence IDs. The server
     checks the IDs and fills in the facts, so no API key is needed.
  2. The questions are 8 on the planted faults (2 each), 3 lookups, 2 distractors and
     2 that the data can't answer.
  3. Each answer gets 0 to 2 points for the correct answer, the evidence cited and no
     invented facts. A person checks the scores.
- Status
  - [x] `draft_incident_report` tool and tests
  - [x] Questions and rubric, approved before any run
  - [x] One trial run to check the setup (not scored)
  - [x] All 15 runs with Claude Opus 5.6, all valid, scored 87 of 90
        (`evaluation/results.md`)
  - [x] Two repeat runs with Opus (89 and 88) and one run with Claude Sonnet 5.6 (89)
- Lesson learned. The expected answer to Q05 was more certain than the simulated data
  allows. If the questions are ever revised, fix this first and add harder questions,
  because nearly every answer got full marks.

---

## 7. Way of working
- One phase at a time. After each phase, run the tests, show the real output, explain the key
  decisions, then stop and wait for "continue".
- `git init` at the start of Phase 1, then small commits with clear messages.
  No Co-Authored-By lines. No pushing.

---

## 8. Risks
1. **Docker isn't installed on this machine**, so I can't confirm locally that tests pass in Docker.
2. **SDK v2 is recent.** Most examples online are v1, so I'll use only the official v2 docs and pin the version.
3. **Python 3.14 is installed locally but the project supports 3.11+.** CI tests 3.11 and 3.13 to
   catch use of newer features.
4. **Phase 5 is heavy.** It pulls in PyTorch, and ChromaDB wheels can be slow to support new Python
   versions on Windows. The embedding model needs one internet download (no API key).
5. **Phase 6 needs an AI to answer the questions.** With no API keys, those runs happen by hand in
   Claude Code or Claude Desktop. The results table shows only runs we actually did.
6. **Generated data can be too easy.** The distractors and the quiet F4 fault are there to counter that.
7. **MCP Inspector needs Node.js** (not checked yet on this machine).

---

## 9. Best-practice checklist

A review after Phase 1 compared this project with common industry practice.
Fixed items are listed so the history is clear. Open items are tied to the phase
where they will be raised again.

### Done (after Phase 1)
- [x] Pin the local Python version (`.python-version` = 3.12).
- [x] Make seeded data identical on every Python version (`StableRandom` uses only
      `random()`, which Python guarantees). A fingerprint test pins the data, and it
      passed on 3.11, 3.12 and 3.13.
- [x] Add a canary string and usage rules to the evaluation answer key
      (`evaluation/README.md`).

### Done (Phase 4)
- [x] Type checker: `mypy` in CI (application code must be fully typed). It found 8
      unclear types on first run; all fixed.
- [x] Test coverage: `pytest-cov` with branch coverage, CI fails below 95%
      (measured at 99%).

### Done (after Phase 5)
- [x] Pin the embedding model to an exact Hugging Face commit (`MODEL_REVISION`), with
      `trust_remote_code=False`. The CI cache key includes the revision.
- [x] Dependabot for uv dependencies and GitHub Actions (weekly, grouped, 7-day cooldown).
- [x] Vulnerability scan with `pip-audit` on every push and weekly. The first scan found
      8 advisories in chromadb 1.5.9 and orjson 3.13.0 with no fix yet. All were assessed
      as not reachable here and are ignored with written reasons in `ci.yml`.
      **Remove each ignore as soon as a fixed version is released.**
- [x] `slow` marker for real-model tests (`pytest -m "not slow"`), with `--strict-markers`.

### Done (Phase 6)
- [x] Evaluation hygiene: the agent reaches data only through the MCP tools.
      `scripts/run_evaluation.py` runs each question in an isolated session and voids
      any run where another tool was available or used.

### Skipped by choice
- Pre-commit hooks, because CI already runs ruff and mypy on every push.

### Open: raise these at the named phase
| Item | Phase | Why |
|---|---|---|
| Review the pip-audit ignore list (chromadb, orjson) and drop ignores that have a fix | each Dependabot PR | Ignores must not outlive the advisory |
| Pin the Docker base image by digest (optional) | later | `python:3.12-slim` is a moving tag; a digest makes builds fully repeatable |

### Simplified on purpose (no action planned)
- Hand-written schema instead of migrations, because the database is rebuilt from scratch and never changed in place.
- Committing straight to `main`, which is fine for a solo project. Teams would use branches and pull requests.
- Simplified syslog lines instead of full RFC 5424 format, which is fine for simulated data.

---

## 10. Questions (resolved 2026-12-29)
1. Docker: GitHub Actions builds the image and runs the tests in it.
2. Package manager: uv.
3. Database file: gitignored, built with one command.
4. License: MIT.
5. Faults, topology, tool shapes: approved as planned.
