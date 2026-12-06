# Faulkner DB - Temporal Knowledge Graph System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-tested%203.12%20%7C%203.14-blue)](https://www.python.org/downloads/)
[![Docker](https://img.shields.io/badge/docker-required-blue.svg)](https://docs.docker.com/get-docker/)

**Faulkner DB gives an AI coding agent a long-term memory of architectural decisions, implementation patterns and failures.** It is an MCP server: the agent records a decision with its rationale and alternatives, and later finds it again by keywords, by id, or on a timeline. Storage is FalkorDB (a CPU-only graph database); search matches keywords in the graph and reranks the hits with a small cross-encoder model.

## Who this is for

You use an MCP client (Claude Code, Claude Desktop, Codex or another agent that speaks MCP) and want
it to remember *why* things were decided, across sessions and projects. You need:

- Docker with Compose v2 (`docker compose`), to run the FalkorDB graph database
- Python 3.10 or newer with `venv` (tested on 3.12 and 3.14; on Debian/Ubuntu install `python3-venv`)
- About 2.3 GB of disk: 1.6 GB for the Python environment, 0.54 GB for the FalkorDB image, plus a 92 MB model

No GPU is needed. Everything runs on your machine and every port is bound to `127.0.0.1`.

## ✨ Key Features

- **Decisions, patterns, failures** - three node types linked by typed, timestamped edges
- **Search** - keyword matching in the graph, reranked by a cross-encoder model; optional embedding search over patterns
- **Exact-id lookup** - `query_decisions("D-1a2b3c4d")` returns that decision directly
- **Supersession markers** - a replaced decision is shown as `[SUPERSEDED by D-…]`, never hidden
- **Gap Detection** - NetworkX structural analysis (gaps, bridges, communities)
- **MCP Integration** - 13 tools over stdio for Claude Code/Desktop and other MCP clients

## 🚀 Quick Start

```bash
git clone https://github.com/Platano78/faulkner-db.git
cd faulkner-db

# 1. Start FalkorDB (the graph database) in Docker
cd docker
test -e .env || cp .env.example .env    # never overwrites an existing config
#    now edit .env (that is, docker/.env) and set FALKORDB_PASSWORD to a password of your choice
docker compose up -d falkordb
cd ..

# 2. Install the MCP server in a virtual environment (CPU-only PyTorch)
python3 -m venv venv
venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
venv/bin/pip install -r requirements.txt

# 3. Check it works: records one test decision and reads it back by id
set -a; . docker/.env; set +a
venv/bin/python scripts/smoke_test.py
```

Step 3 ends with these lines (the server's own log lines come first):

```
tools: 13
add_decision: status=created decision_id=D-xxxxxxxx
query_decisions: source=id node_id=D-xxxxxxxx
SMOKE OK
```

The test decision stays in your graph; its description starts with `Smoke test:`. To look a
decision up by id from the shell:

```bash
venv/bin/python -c "import asyncio, sys; from mcp_server import mcp_tools as t; r = asyncio.run(t.query_decisions(sys.argv[1])); print(r[0]['metadata'] if r and r[0]['source'] == 'id' else 'not found')" D-xxxxxxxx 2>/dev/null
```
If it prints `SMOKE FAIL`, see [Troubleshooting](#-troubleshooting).

What gets downloaded, and under which licence:

| Download | When | Size (measured) | Licence |
|---|---|---|---|
| `falkordb/falkordb:6.2.1` Docker image | step 1 | 539 MB | [SSPL v1](https://github.com/FalkorDB/FalkorDB/blob/master/LICENSE.txt) (free to self-host; offering it as a service has conditions) |
| Python packages (`requirements.txt`, CPU PyTorch) | step 2 | see [Installed size](#installed-size) | various open-source licences |
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | first text (non-id) `query_decisions` that finds matches to rerank | 92 MB | [Apache-2.0](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2) |
| `sentence-transformers/all-MiniLM-L6-v2` | only if you run `scripts/generate_embeddings.py` (for `query_patterns_semantic`) | 92 MB | [Apache-2.0](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) |

Both Hugging Face models are fetched automatically into `~/.cache/huggingface` when first needed.

### Installed size

Measured on clean installs (Python 3.12 and 3.14): the virtual environment is 1.6 GB with CPU-only PyTorch.
Without the `--index-url` line pip installs the CUDA build of PyTorch, which is several GB larger.

### Connect your MCP client

The server speaks MCP over stdio. Use absolute paths, and the password you put in `docker/.env`.

**Claude Code:**

```bash
claude mcp add faulkner-db \
  -e FALKORDB_HOST=localhost -e FALKORDB_PORT=6380 -e FALKORDB_PASSWORD=your-password \
  -- /absolute/path/to/faulkner-db/venv/bin/python /absolute/path/to/faulkner-db/mcp_server/server_fastmcp.py
```

**Claude Desktop and other clients** (`claude_desktop_config.json` or the client's equivalent):

```json
{
  "mcpServers": {
    "faulkner-db": {
      "command": "/absolute/path/to/faulkner-db/venv/bin/python",
      "args": ["/absolute/path/to/faulkner-db/mcp_server/server_fastmcp.py"],
      "env": {
        "FALKORDB_HOST": "localhost",
        "FALKORDB_PORT": "6380",
        "FALKORDB_PASSWORD": "your-password"
      }
    }
  }
}
```

Restart the client afterwards. On startup the server checks the FalkorDB connection and exits
with a plain message (no traceback) if the password or host is wrong.

### Optional: the visualization web UI

The full stack adds a read-only graph browser and PostgreSQL:

```bash
cd docker
#    set POSTGRES_PASSWORD in docker/.env as well
docker compose up -d
```

Then open http://localhost:8086/static/index.html (network graph), `timeline.html`, `dashboard.html`
and `gaps.html` under the same path. The port is `VISUALIZATION_PORT` in `docker/.env`. The
`postgres:15-alpine` image (PostgreSQL licence) is pulled only for this step; the MCP server
does not use PostgreSQL.

After updating the repository (`git pull`), rebuild the visualization image with
`docker compose up -d --build`; a plain `up -d` keeps running the old pages.

## 📖 More documentation

- **[INSTALL.md](INSTALL.md)** - running against FalkorDB on another host, health checks and backups
- **[SECURITY.md](SECURITY.md)** - what is exposed and how to report a vulnerability
- **[Contributing Guidelines](CONTRIBUTING.md)** - how to contribute

## Security Configuration

- **Password:** `FALKORDB_PASSWORD` in `docker/.env`. There is no default; `docker compose`
  refuses to start FalkorDB without one. The MCP server reads the same variable.
- **Port:** FalkorDB is published on `127.0.0.1:6380` (`FALKORDB_PORT`), not 6379, so it does not
  clash with a local Redis. Inside the compose network it listens on 6379.
- **Destructive commands:** `FLUSHALL` and `FLUSHDB` are renamed in the compose file so they cannot
  be called by accident. To start over with an empty graph (this sets aside every stored
  decision, pattern and failure), remove the containers with `docker compose down` (never
  with `-v`), rename `docker/data/falkordb` (for example to `docker/data/falkordb.old`) instead
  of deleting it, then run `docker compose up -d falkordb`, which starts empty. To restore,
  `docker compose down` again, rename the folder back, and start it. When Docker created
  `docker/data` as root, the rename needs `sudo`.

Connect from Python:

```python
import os
from core.graphiti_client import GraphitiClient

client = GraphitiClient(host='localhost', port=6380, password=os.environ['FALKORDB_PASSWORD'])
```

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph clients["MCP Clients"]
        CC["Claude Code / Desktop"]
        AG["Agentic coders"]
        HM["Consumer agents<br/>(e.g. Hermes)"]
    end

    subgraph server["Faulkner DB — FastMCP server (13 tools)"]
        TOOLS["Write: add_decision · add_decision_json<br/>add_pattern · add_failure"]
        QUERY["Query: query_decisions · query_patterns_semantic<br/>find_related · get_timeline"]
        ANALYSIS["Structural analysis (NetworkX):<br/>detect_gaps · find_bridge_patterns<br/>find_influential_patterns · find_knowledge_communities<br/>get_graph_summary"]
        HS["Search:<br/>graph keywords + reranking"]
    end

    subgraph storage["Storage"]
        FK[("FalkorDB<br/>temporal knowledge graph")]
        EC[("data/embeddings<br/>pattern embedding cache")]
    end

    CC & AG & HM -->|"MCP over stdio"| server
    TOOLS --> FK
    QUERY --> HS
    HS --> FK
    QUERY -.->|query_patterns_semantic| EC
    ANALYSIS --> FK
```

### Knowledge graph data model

Three node types connected by typed, timestamped edges — the temporal record of *what
was decided, what patterns emerged, and what failed*:

```mermaid
graph LR
    D["Decision<br/>description · rationale · alternatives"]
    P["Pattern<br/>recurring approach"]
    F["Failure<br/>what went wrong"]

    D -->|RELATES_TO / REFERENCES| D
    P -->|IMPLEMENTS| D
    D -->|ADDRESSES / SOLVES| F
    D -->|CONTRADICTS / ALTERNATIVE_TO| D
    P -->|EXTENDS| P
    P -.->|SEMANTICALLY_SIMILAR| P
```

## 📚 MCP Tools Documentation

### 1. add_decision
Record architectural decision with full context and rationale.

```json
{
  "description": "Use FalkorDB for temporal graphs",
  "rationale": "CPU-friendly, Redis-compatible, excellent temporal support",
  "alternatives": ["Neo4j", "ArangoDB"],
  "related_to": []
}
```

The MCP tools record every write with `source: "manual"`. Code that calls the implementations in
`mcp_server/mcp_tools.py` directly must pass `source="manual"` or `source="reviewed_automated"`
(see [Ingestion Guards](#-ingestion-guards-v170)).

### 2. query_decisions
Search for decisions by keywords. `timeframe` is accepted but not applied as a date filter
(its dates are only appended to the query text); use `get_timeline` for date-bounded results. Results are scoped to
`Decision` nodes (the label predicate is pushed into the graph query, so
selective scoping does not cost recall). `limit` (1-50, default 15) bounds the
number of reranked results returned.

```json
{
  "query": "authentication decisions",
  "timeframe": {
    "start": "2024-01-01",
    "end": "2024-12-31"
  },
  "limit": 10
}
```

**Exact-id lookup.** A query made only of decision/pattern/failure ids (`D-`, `P-` or `F-`
followed by 8 lowercase hex digits, separated by spaces or commas) returns those nodes directly, in the
order given, with `"source": "id"` and `"score": 1.0`. An id that does not exist falls through
to the normal search.

```json
{ "query": "D-1a2b3c4d, D-5e6f7a8b" }
```

**Superseded decisions.** A decision that has been replaced keeps appearing in results, with
`metadata.superseded_by` set to the newer decision's id and its content prefixed with
`[SUPERSEDED by D-…]`. Mark a pair with `scripts/mark_superseded.py` (dry run by default):

```bash
set -a; . docker/.env; set +a
venv/bin/python scripts/mark_superseded.py --pair D-0a0a0a0a D-1b1b1b1b          # shows what it would do
venv/bin/python scripts/mark_superseded.py --pair D-0a0a0a0a D-1b1b1b1b --apply  # writes
venv/bin/python scripts/mark_superseded.py --file pairs.txt --apply             # one "OLD NEW [note]" per line
```

Both ids must exist. It never overwrites a different `superseded_by` that is already set, and
re-running it is a no-op.

### 3. add_pattern
Store successful implementation pattern.

```json
{
  "name": "CQRS Pattern",
  "implementation": "Separate read/write models with event sourcing",
  "use_cases": ["High-scale systems", "Event-driven architecture"],
  "context": "Microservices with async communication"
}
```

### 4. add_failure
Document what didn't work and lessons learned.

```json
{
  "attempt": "Used RabbitMQ with 50+ queues",
  "reason_failed": "Performance degradation under load",
  "lesson_learned": "Use Kafka for high-throughput streaming",
  "alternative_solution": "Migrated to Kafka with topic partitioning"
}
```

### 5. find_related
Graph traversal to discover related knowledge nodes.

```json
{
  "node_id": "D-abcdef12",
  "depth": 2
}
```

### 6. detect_gaps
Run NetworkX structural analysis to identify knowledge gaps.

```json
{}
```

### 7. get_timeline
Temporal view showing how understanding evolved over time.

```json
{
  "topic": "Authentication System",
  "start_date": "2023-01-01",
  "end_date": "2024-12-31"
}
```

### 8. find_influential_patterns
Find the most connected/influential patterns using degree centrality.

```json
{
  "limit": 10
}
```

### 9. find_knowledge_communities
Detect communities of related knowledge using connected components analysis.

```json
{
  "min_community_size": 3
}
```

### 10. find_bridge_patterns
Find bridge patterns that connect different knowledge domains.

```json
{
  "limit": 10
}
```

### 11. get_graph_summary
Get comprehensive summary of the knowledge graph structure, including node counts, edge counts, and connectivity metrics.

```json
{}
```

### 12. query_patterns_semantic
Semantic search for patterns using sentence-transformers embeddings. It needs an embedding cache,
which you build (and rebuild after adding patterns) with:

```bash
set -a; . docker/.env; set +a
venv/bin/python scripts/generate_embeddings.py --generate
```

The first run downloads `sentence-transformers/all-MiniLM-L6-v2` (92 MB, Apache-2.0). Without
the cache the tool returns an `error` telling you to run that command.

```json
{
  "query": "authentication middleware",
  "limit": 10
}
```

## 🛡️ Ingestion Guards (v1.7.0)

Every write through `add_decision` / `add_pattern` / `add_failure` is now
gated to prevent re-introduction of two pollution patterns that historically
ballooned the graph (10,781 nodes purged in v1.7.0):

1. **Blocklist regex** on `name` / `context` / `description` / `attempt`
   fields. Defaults block `^playbook-.*-\d{13}$` (MKG playbook signature)
   and `.*-\d{13}$` (any unix-ms timestamp suffix, defensive). Override
   the list via `FAULKNER_INGESTION_BLOCKLIST_FILE` (JSON
   `{"patterns": [...]}` or one regex per line).
2. **`source_files` containing `agent-genesis`** — historically the
   conversation-fragment auto-ingest path. Hard-rejected.
3. **`source` parameter required** — must be `"manual"` or
   `"reviewed_automated"`. Set `FAULKNER_ALLOW_AUTOMATED=true` to bypass
   when running an authorized automated reviewer.

Rejections are logged as one JSON line each to `logs/rejected_writes.jsonl`
(timestamp, label, reason, truncated sample fields, matched pattern).
Override the path via `FAULKNER_REJECTION_LOG`.

## 🩺 Graph Health Check (v1.7.0)

`scripts/health_check.py` is a read-only diagnostic over the live graph:

```bash
FALKORDB_HOST=localhost FALKORDB_PORT=6380 FALKORDB_PASSWORD=... \
  python scripts/health_check.py            # human-readable
  python scripts/health_check.py --json     # machine-readable
  python scripts/health_check.py --strict   # exit 1 on any warning
```

Reports node/edge totals, `Failure:Decision` ratio (warn > 5),
`SEMANTICALLY_SIMILAR / structural_edges` ratio (warn > 1.0), avg/max
Pattern degree (warn > 20 / > 50), and the top-10 most-connected
patterns flagged HUMAN-CURATED vs TELEMETRY.

### Schedule via systemd user timer

```bash
mkdir -p ~/.config/faulkner-health
cat > ~/.config/faulkner-health/env <<'EOF'
FALKORDB_HOST=localhost
FALKORDB_PORT=6380
FALKORDB_PASSWORD=YOUR_PASSWORD
EOF
chmod 600 ~/.config/faulkner-health/env

mkdir -p ~/.config/systemd/user
sed "s#/path/to/faulkner-db#$PWD#g" scripts/faulkner-health-graph.service > ~/.config/systemd/user/faulkner-health-graph.service
cp scripts/faulkner-health-graph.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now faulkner-health-graph.timer
```

Runs every 6 hours; output in `journalctl --user -u faulkner-health-graph`.

## 🧪 Maintenance scripts (v1.7.0)

| Script | Purpose |
|---|---|
| `scripts/audit_mkg_pollution.py` | Read-only audit; JSON pollution report by signature & node label. |
| `scripts/migrate_mkg_to_sqlite.py` | One-shot migration of MKG playbook Patterns to MKG's SQLite store. Idempotent on re-run. |
| `scripts/purge_migrated_nodes.py` | Manifest-driven delete (paired with the migration). |
| `scripts/purge_auto_ingest.py` | Criteria-driven delete of Agent Genesis–ingested nodes. |
| `scripts/regenerate_semantic_edges.py` | Re-run sentence-transformers + FAISS at the env-tunable threshold. |
| `scripts/smoke_test.py` | End-to-end install check over MCP: records one test decision and reads it back. |
| `scripts/mark_superseded.py` | Set `superseded_by` on decision pairs (`--pair OLD NEW`, `--file`); dry run unless `--apply`. |
| `scripts/repair_malformed_decisions.py` | Repair decisions whose rationale swallowed tool-call markup (`</rationale><parameter …>`); dry run unless `--apply`. |

The purge and migration scripts default to `--dry-run` (write with `--no-dry-run`), take a
server-side BGSAVE plus a paginated local JSON dump before any mutation, and emit a JSON manifest
under `logs/`. `mark_superseded.py` and `repair_malformed_decisions.py` are dry runs unless given
`--apply` and take no backup themselves: back up first (README "Troubleshooting" shows a one-line
BGSAVE).

## 🛠️ Technical Stack

| Component | Technology |
|-----------|------------|
| **Graph Database** | FalkorDB (CPU-only) |
| **Metadata Store** | PostgreSQL (visualization stack only; unused by the MCP server) |
| **Embeddings** | sentence-transformers (all-MiniLM-L6-v2), pattern search only |
| **Reranking** | cross-encoder/ms-marco-MiniLM-L-6-v2 |
| **Graph Analysis** | NetworkX |
| **MCP Server** | Python 3.10+ (FastMCP; tested on 3.12 and 3.14) |
| **Deployment** | Docker Compose |

## ⚡ Performance

Design targets from earlier versions, not benchmarks shipped with this release:

- **Query time**: under 2 s for a text search with reranking (the server logs a warning above that)
- **Memory**: compose limits FalkorDB to 2 GB and PostgreSQL to 1 GB

## 🔧 Configuration

### Environment Variables

The stack reads `docker/.env` (copied from [`docker/.env.example`](docker/.env.example), which
documents every value). The MCP server reads its connection from the environment when
`FALKORDB_HOST` or `FALKORDB_PASSWORD` is set: then `FALKORDB_HOST` defaults to `localhost` and
`FALKORDB_PORT` to `6380`. With neither set it uses `config/graphiti_config.yaml` instead, and
`FALKORDB_PORT` alone is ignored. Set all three together.

## 🐛 Troubleshooting

Run `venv/bin/python mcp_server/server_fastmcp.py </dev/null` from the repository root (with the
connection variables set) to see the server's own startup check. It prints the check and exits:
the `</dev/null` closes its input, which an MCP client would otherwise hold open. On success the
last line is `Starting MCP server 'faulkner-db' with transport 'stdio'`. The messages you can meet:

| Message | Cause | Fix |
|---|---|---|
| `FAULKNER-DB CONNECTION FAILED` / `Could not connect to FalkorDB at localhost:6380 (…)` | FalkorDB is not running, is published on another port, or (another host) is unreachable | `cd docker && docker compose ps`; start it with `docker compose up -d falkordb`; check `FALKORDB_PORT` |
| `FAULKNER-DB AUTHENTICATION FAILED` / `rejected the password` | `FALKORDB_PASSWORD` differs from the one in `docker/.env` | export the same password, or `set -a; . docker/.env; set +a` |
| `required variable FALKORDB_PASSWORD is missing a value` (from `docker compose`) | `FALKORDB_PASSWORD` is empty in `docker/.env` | set it, then run `docker compose up -d falkordb` again |
| `SMOKE FAIL: fastmcp is not installed` | the venv was not used, or step 2 did not finish | `venv/bin/pip install -r requirements.txt` |
| `error: externally-managed-environment` (from pip) | a system-wide `pip install` on a PEP 668 distro | use the venv commands above |
| `ensurepip is not available` (from `python3 -m venv`) | Debian/Ubuntu without `python3-venv` | `sudo apt install python3-venv` |

If the MCP client does not list the server, check that its config uses absolute paths to
`venv/bin/python` and `mcp_server/server_fastmcp.py`, and restart the client.

FalkorDB data lives in `docker/data/falkordb` (a bind mount). Its files belong to the
container's user, so copy a backup out through Docker, from the `docker` folder with the
settings loaded:

```bash
docker compose exec falkordb redis-cli -a "$FALKORDB_PASSWORD" --no-auth-warning BGSAVE
docker compose cp falkordb:/var/lib/falkordb/data/dump.rdb ./falkordb-backup.rdb
```

## 🤝 Contributing

We welcome contributions! Please follow these guidelines:

1. **Fork the repository** and create a feature branch
2. **Write tests** for new features (pytest)
3. **Follow code style** (PEP 8 for Python)
4. **Document changes** in code and README
5. **Submit pull request** with clear description

### Development Setup

```bash
git clone https://github.com/Platano78/faulkner-db.git
cd faulkner-db
python3 -m venv venv
venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
venv/bin/pip install -r requirements.txt

# Unit tests: no FalkorDB and no model downloads needed
venv/bin/python -m pytest tests/ -q
```

See `CONTRIBUTING.md` for detailed guidelines.

## 📄 License

MIT License - see [LICENSE](LICENSE) for details.

## 🗺️ Roadmap

- [x] Phase 1: Core Knowledge Graph
- [x] Phase 2: Hybrid Search
- [x] Phase 3: Gap Detection
- [x] Phase 4: MCP Server Integration
- [x] Phase 5: Docker Deployment
- [x] Phase 6: Testing & Validation
- [ ] Phase 7: Advanced Analytics Dashboard
- [ ] Phase 8: Multi-tenant Support
- [ ] Phase 9: Cloud Deployment Options

## 📞 Support

- **Issues**: https://github.com/Platano78/faulkner-db/issues

## 🙏 Acknowledgments

Built with:
- [FalkorDB](https://www.falkordb.com/) - Graph database with temporal support
- [ChromaDB](https://www.trychroma.com/) - Vector embeddings (previous iteration)
- [sentence-transformers](https://www.sbert.net/) - Semantic embeddings
- [NetworkX](https://networkx.org/) - Graph analysis algorithms
- [FastMCP](https://github.com/jlowin/fastmcp) - MCP server framework

---

**Made with ❤️ for software teams who value architectural knowledge**
