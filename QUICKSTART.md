# Faulkner DB - Quick Start Guide

Install and verify with the **Quick Start in [README.md](README.md)** (AI agents: [AGENTS.md](AGENTS.md)).
This page shows what to do next. The examples assume you are in the clone with FalkorDB
running and its settings loaded:

```bash
set -a; . docker/.env; set +a
```

## Through your MCP client

Once the client has the server registered (README, "Connect your MCP client"), ask it in
plain words, for example "record in faulkner-db that we chose Postgres over MongoDB because we
need transactions". The tools it will use:

- `add_decision` / `add_decision_json`, `add_pattern`, `add_failure` to record
- `query_decisions`, `query_patterns_semantic`, `find_related`, `get_timeline` to look things up
- `detect_gaps`, `find_influential_patterns`, `find_knowledge_communities`,
  `find_bridge_patterns`, `get_graph_summary` for structure

## From Python

The tool implementations can be called directly. Writes need a `source` of `"manual"` or
`"reviewed_automated"` (see README, "Ingestion Guards"); the MCP tools set `"manual"` for you.

```python
import asyncio
from mcp_server.mcp_tools import add_decision, query_decisions

async def example():
    added = await add_decision(
        description="Use FalkorDB for the knowledge graph",
        rationale="CPU-only, speaks the Redis protocol, runs in one container",
        alternatives=["Neo4j", "ArangoDB"],
        related_to=[],
        source="manual",
    )
    print(added)                      # {'decision_id': 'D-xxxxxxxx', 'status': 'created'}

    rows = await query_decisions(added["decision_id"])
    print(rows[0]["metadata"]["node_id"], rows[0]["source"])   # D-xxxxxxxx id

asyncio.run(example())
```

Save it as `example.py` in the clone and run `venv/bin/python example.py`.

A text query such as `await query_decisions("database decisions")` matches keywords and reranks
the hits; the first one downloads a 92 MB cross-encoder model (Apache-2.0).

## Tests

```bash
venv/bin/python -m pytest tests/ -q      # unit tests, no FalkorDB needed
venv/bin/python scripts/smoke_test.py    # end-to-end against your FalkorDB
```

## Stopping and starting

```bash
cd docker
docker compose stop        # keeps your data in docker/data/
docker compose up -d falkordb
```
