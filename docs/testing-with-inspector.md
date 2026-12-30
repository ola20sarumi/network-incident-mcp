# Checking the server with MCP Inspector

[MCP Inspector](https://github.com/modelcontextprotocol/inspector) is the official
tool for trying an MCP server by hand. It connects to the server, lists its tools
and lets you call them with your own arguments.

Tested with MCP Inspector 2.21.0, Node.js 22 and `mcp` 2.4.1 on Windows 11.

## 1. Prepare

You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org/) (for `npx`).

```
git clone https://github.com/ola20sarumi/network-incident-mcp.git
cd network-incident-mcp
uv sync
uv run network-incident-seed
```

## 2. Start the Inspector web UI

Run this from the repository root.

```
uv run mcp dev src/network_incident_mcp/server.py
```

The first run downloads the Inspector through `npx`. It then prints something like this.

```
MCP Inspector Web is up and running at:
   http://127.0.0.1:6274?MCP_INSPECTOR_API_TOKEN=...
```

Your browser opens that address. The token in the URL protects the local UI, so
don't share it. Stop the Inspector with `Ctrl+C`.

## 3. Try the tools

Connect to the server (stdio is already selected), open the tools list, and run
these calls. The exact layout of the UI can differ between Inspector versions.

| Tool | Arguments | What you should see |
|---|---|---|
| `list_alarms` | `severity` = `critical` | 7 critical alarms, newest first |
| `get_device_status` | `device_id` = `sw-hq-dist-01` | status `down`, 5 downstream switches with link `down` |
| `search_logs` | `query` = `mtu` | 7 lines, the first on `rtr-hq-02` at 01:14:40 |
| `search_logs` | `query` = `no such text` | an empty list, not an error |
| `get_device_status` | `device_id` = `sw-hq-dist-1` | an error with "Did you mean: 'sw-hq-dist-01'" |
| `list_alarms` | `limit` = `0` | an error saying limit must be at least 1 |
| `search_logs` | `query` = `x'; DROP TABLE logs;--` | an empty list, because the text is searched and never run as SQL |
| `find_similar_incidents` | `description` = `OSPF neighbor stuck in EXSTART` | 3 past OSPF incidents with similarity scores, or a message saying how to install the optional extra |
| `draft_incident_report` | `title` = `Test`, `summary` = `Test`, `suspected_cause` = `Test`, `log_ids` = `[307]` | a Markdown draft whose timeline shows the PS1 power supply failure |

`find_similar_incidents` needs the optional extra (`uv sync --extra rag`). To use it in
the Inspector, start it with `uv run --extra rag mcp dev src/network_incident_mcp/server.py`.
The first call loads the embedding model and can take a few seconds.

Check also that every tool shows the read-only hint (`readOnlyHint: true`).

## 4. Without a browser: Inspector CLI mode

The same checks can be scripted. These commands were run while writing this guide.

```
npx @modelcontextprotocol/inspector --cli uv run network-incident-mcp --method tools/list

npx @modelcontextprotocol/inspector --cli uv run network-incident-mcp --method tools/call --tool-name get_device_status --tool-arg device_id=sw-hq-dist-01
```

The first prints the five tools. The second prints the device as JSON with
`"status": "down"`.

## Troubleshooting

- **"Database not found"**: run `uv run network-incident-seed` from the repository root.
  To use a database somewhere else, set `NETWORK_INCIDENT_DB` to its path.
- **`npx` not found**: install Node.js, then open a new terminal.
