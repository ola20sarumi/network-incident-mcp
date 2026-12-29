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
    db[("data/network.db<br/>SQLite, opened read-only")]
    seed["seed.py<br/>builds the simulated data"]
    key["evaluation/answer_key.json<br/>evaluation only"]

    client -- "MCP over stdio" --> server
    server --> validation
    server --> queries
    queries -- "mode=ro" --> db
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

### With Docker

```
docker build -t network-incident-mcp .
docker run --rm -i network-incident-mcp
```

The image builds its own database, runs as a non-root user and doesn't contain the
answer key. `-i` keeps stdin open, which MCP over stdio needs.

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

To use the Docker image instead, set `"command": "docker"` and
`"args": ["run", "--rm", "-i", "network-incident-mcp"]`.

The database location can be changed with the `NETWORK_INCIDENT_DB` environment variable.

## Tools

All three tools are read-only and marked with `readOnlyHint`.

| Tool | Parameters | Returns |
|---|---|---|
| `list_alarms` | `severity` (critical/major/minor/warning/info), `site`, `since` (ISO 8601), `limit` (1–100, default 20) | Alarms, newest first, active and cleared |
| `get_device_status` | `device_id` | Device details, status, active alarms, and the upstream and downstream devices with link status |
| `search_logs` | `query` (text), `device_id`, `start`, `end`, `limit` (1–200, default 50). At least one filter is required. | Log lines, oldest first |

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

## Testing and quality

```
uv run pytest --cov     # tests with branch coverage (fails below 95%)
uv run ruff check       # lint
uv run ruff format --check
uv run mypy             # type check
```

Measured locally on Windows 11 with Python 3.12, **181 tests pass with 99% branch coverage.**
The tests cover normal use, empty results, invalid input, SQL injection attempts,
read-only enforcement, answer-key leakage, and end-to-end calls through an MCP client
(in memory and as a subprocess over stdio).

CI runs lint, mypy and the tests on Python 3.11, 3.12 and 3.13, runs the test suite
inside Docker, and checks that the Docker image works as an MCP server.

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
- **No measured agent accuracy yet.** How well an agent finds the root causes hasn't
  been evaluated. That is planned in [PLAN.md](PLAN.md) and will be reported only
  from real runs.

## Project status

Phases 1–4 of the [plan](PLAN.md) are complete. They cover the simulated data, the
MCP server, the tests and this publishable version. Next come finding similar past
incidents with local embeddings (RAG), a draft incident report tool, and an
evaluation with 15 questions.

## Built with

Built with [Claude Code](https://claude.com/claude-code) as a pair-programming
assistant. The design, phases and review decisions are documented in [PLAN.md](PLAN.md).

## License

[MIT](LICENSE)
