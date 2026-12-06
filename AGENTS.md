# Faulkner DB — guide for AI agents

Faulkner DB is an MCP server that gives an agent a long-term memory of architectural
**decisions**, **patterns** and **failures**, stored in a FalkorDB graph and found again by
topic, time range or exact id. You are probably here because your user asked you to set it
up, use it, or change it. Everything you need is in this file and `README.md`; you should
not need to read source code to install or use it.

## 1. Agree the path with your user first

Use path 1 when the user asks you to install it on their machine. Ask which path they want
only when the request leaves the database location or a code change unclear:

1. **Set it up on this machine** (Docker runs FalkorDB, Python runs the MCP server). The default.
2. **Use a FalkorDB that is already running** (on this machine or another). Ask for its host and
   port only. The password should not go through the chat: ask the user to put it in a file, or
   use the file they name. Skip the Docker step in section 3, do the rest, and set the connection
   in every shell where you run the server or a script:

   ```bash
   export FALKORDB_HOST=<host> FALKORDB_PORT=<port>
   export FALKORDB_PASSWORD="$(cat <file holding the password>)"
   ```

   Use these exports wherever the steps below say `set -a; . docker/.env; set +a`.
3. **Change the code.** Use the code map in section 8.

## 2. Ask before downloading

Tell the user what will be downloaded and get a yes first:

| Download | Size | Licence |
|---|---|---|
| `falkordb/falkordb:6.2.1` Docker image | 539 MB | SSPL v1 (self-hosting is free; offering it as a service has conditions) |
| Python packages with CPU-only PyTorch | 1.6 GB installed | open-source licences |
| `cross-encoder/ms-marco-MiniLM-L-6-v2`, fetched on the first text search with matches | 92 MB | Apache-2.0 |
| `sentence-transformers/all-MiniLM-L6-v2`, only for `scripts/generate_embeddings.py` | 92 MB | Apache-2.0 |

Requirements: Docker with `docker compose` (v2), Python 3.10 or newer with `venv`
(tested on 3.12 and 3.14). No GPU.

If you cannot ask (for example a one-shot, non-interactive run), stop before the first
download, tell the user what it is and how big, and wait for their answer. Do not work around
the download by copying packages from other folders or environments you find on the machine.

## 3. Install (path 1)

Run from the directory where the user wants the clone:

```bash
git clone https://github.com/Platano78/faulkner-db.git
cd faulkner-db/docker
test -e .env || cp .env.example .env
```

Set `FALKORDB_PASSWORD` in `docker/.env`. Ask the user for a password, or generate one and tell
them where it is stored:

```bash
# GNU sed (Linux). On macOS write `sed -i ''` instead of `sed -i`.
sed -i "s/^FALKORDB_PASSWORD=$/FALKORDB_PASSWORD=$(openssl rand -hex 16)/" .env
docker compose up -d falkordb
cd ..
python3 -m venv venv
venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
venv/bin/pip install -r requirements.txt
```

Use `venv/bin/python` for every later command, never the system `python3`.

## 4. Verify

```bash
set -a; . docker/.env; set +a
venv/bin/python scripts/smoke_test.py; echo "exit=$?"
```

Success ends with exactly this shape (after the server's log lines), then `exit=0`:

```
tools: 13
add_decision: status=created decision_id=D-xxxxxxxx
query_decisions: source=id node_id=D-xxxxxxxx
SMOKE OK
```

`node_id` must equal `decision_id`. Any `SMOKE FAIL: …` line means it did not work: see section 7.
The smoke test leaves one decision whose description starts with `Smoke test:`; tell the user.

## 5. Connect the MCP client and record something

Register the server with absolute paths and the password from `docker/.env`. For Claude Code,
from the repository root:

```bash
set -a; . docker/.env; set +a
claude mcp add faulkner-db \
  -e FALKORDB_HOST=localhost -e FALKORDB_PORT=6380 -e FALKORDB_PASSWORD="$FALKORDB_PASSWORD" \
  -- "$PWD/venv/bin/python" "$PWD/mcp_server/server_fastmcp.py"
```

Other clients take the same command, args and env as JSON (see README, "Connect your MCP client").
The client must be restarted before the tools appear.

Then use the tools:

- `add_decision` with `description` (10-2000 characters), `rationale` (20-5000 characters),
  optional `alternatives` and `related_to` (lists of strings). Returns
  `{"decision_id": "D-xxxxxxxx", "status": "created"}`. Longer text is clamped, not rejected,
  and a `warning` field says so.
- `query_decisions` with `{"query": "D-xxxxxxxx"}` returns that decision (`"source": "id"`,
  `metadata.node_id`). A text query (`{"query": "database choice"}`) matches keywords and reranks;
  the first one downloads the cross-encoder from section 2. `timeframe` does not filter by
  date; use `get_timeline` for that.

To show the user a saved decision (or check one yourself) without an MCP client, pass its id:

```bash
venv/bin/python -c "import asyncio, sys; from mcp_server import mcp_tools as t; r = asyncio.run(t.query_decisions(sys.argv[1])); print(r[0]['metadata'] if r and r[0]['source'] == 'id' else 'not found')" D-xxxxxxxx 2>/dev/null
```

It prints the stored `description`, `rationale` and `alternatives` (needs the connection
variables from section 4 or section 1, path 2).

If the user asks where their data is: in the FalkorDB graph named `knowledge_graph`, inside the
FalkorDB server. With this repository's compose file (path 1) that server keeps it on disk in
`docker/data/falkordb`. With a FalkorDB that was already running (path 2), it is wherever that
server stores its data; this repository does not control that. There is no separate output file.

Without an MCP client you can record one directly:

```bash
set -a; . docker/.env; set +a
venv/bin/python -c "import asyncio; from mcp_server import mcp_tools as t; print(asyncio.run(t.add_decision('Use FalkorDB for the knowledge graph', 'CPU-only, Redis protocol, runs in one container', ['Neo4j'], [], source='manual')))"
```

The arguments are, in order: `description` (10-2000 characters), `rationale` (20-5000
characters), `alternatives` (list of strings, may be `[]`), `related_to` (list of decision ids,
may be `[]`), then `source='manual'` as a keyword. Calls from Python must pass `source`; the MCP
tool sets it for you. The return value is the same dict as the MCP tool's.

## 6. Rules

- Keep every port bound to `127.0.0.1` (the compose file already does). Do not change it to
  `0.0.0.0`: FalkorDB has one shared password and no TLS.
- Never commit `docker/.env`, and do not paste the password into shared logs or issues.
- Ask before any download (section 2).
- Do not delete or move `docker/data/`: it is the user's graph. If the user wants to start
  over, follow README "Security Configuration" (rename, never delete) after they confirm.
- Scripts that write to the graph start as dry runs: `scripts/mark_superseded.py` and
  `scripts/repair_malformed_decisions.py` write only with `--apply`, the `scripts/purge_*.py`
  scripts only with `--no-dry-run`. Show the user the dry run and get a yes before writing.
- Run the tests only when the user asks or after you changed code:
  `venv/bin/python -m pytest tests/ -q` (no FalkorDB needed).

## 7. Troubleshooting

`venv/bin/python mcp_server/server_fastmcp.py </dev/null` (from the repo root, with the env
loaded) prints the server's startup check and exits. Always keep the `</dev/null`: without it the
server waits for an MCP client and never returns. Success ends with
`Starting MCP server 'faulkner-db' with transport 'stdio'`.

| You see | Cause | Do this |
|---|---|---|
| `FAULKNER-DB CONNECTION FAILED` | FalkorDB is not running, is on another port, or its host is unreachable | `cd docker && docker compose ps`, then `docker compose up -d falkordb`; check `FALKORDB_PORT` |
| `FAULKNER-DB AUTHENTICATION FAILED` | the password differs from `docker/.env` | load it with `set -a; . docker/.env; set +a` |
| `required variable FALKORDB_PASSWORD is missing a value` | `FALKORDB_PASSWORD` is empty in `docker/.env` | set it (section 3), then `docker compose up -d falkordb` |
| `SMOKE FAIL: fastmcp is not installed` | the venv was skipped or the install stopped | `venv/bin/pip install -r requirements.txt` |
| `error: externally-managed-environment` | system `pip install` on a PEP 668 distro | use the venv commands in section 3 |
| `ensurepip is not available` | Debian/Ubuntu without `python3-venv` | ask the user to run `sudo apt install python3-venv` |
| `SMOKE FAIL: expected 13 tools` | the server started but registered a different tool set | report it to the user with the printed list |

## 8. Code map (path 3)

| Task | Read |
|---|---|
| MCP tools and their behaviour | `mcp_server/server_fastmcp.py` (the server: thin wrappers) → `mcp_server/mcp_tools.py` (implementations, id lookup, supersession, markup guard), `common/schemas.py` (input limits), `core/knowledge_types.py` (stored models) |
| Write guards (blocklist, `source`) | `mcp_server/ingestion_guards.py` |
| Graph client | `core/graphiti_client.py`, `core/config_loader.py` |
| Hybrid search | `core/hybrid_search.py` |
| Gap / bridge / community analysis | `core/gap_detector.py`, `mcp_server/networkx_analyzer.py` |
| Deploy | `docker/docker-compose.yml`, `docker/.env.example` |
| Maintenance scripts | `scripts/` (see the table in README) |
| Tests | `tests/` |

`mcp_server/server.py` is an older stdio entry point with 7 tools; use `server_fastmcp.py`.
`ingestion/` holds bulk-import scripts written for one specific setup; they are not needed to
run the server. A change under `mcp_server/` or `core/` takes effect when the MCP client
restarts the server.
