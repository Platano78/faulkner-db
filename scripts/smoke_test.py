#!/usr/bin/env python3
"""End-to-end check of a Faulkner DB install, through the MCP protocol.

Starts mcp_server/server_fastmcp.py over stdio (the way an MCP client such as
Claude Code launches it), lists its tools, records one test decision with
add_decision and reads it back with query_decisions by its id.

    venv/bin/python scripts/smoke_test.py

Connection: FALKORDB_HOST / FALKORDB_PORT / FALKORDB_PASSWORD from the environment
(see README "Quick start"). The test decision stays in the graph; its description
starts with "Smoke test:" so it is easy to recognise.

Prints "SMOKE OK" and exits 0 on success; prints "SMOKE FAIL: <reason>" and exits 1
otherwise. No model downloads are needed (an id lookup skips the vector search).
"""
import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_TOOLS = 13


def fail(reason: str) -> int:
    print(f"SMOKE FAIL: {reason}")
    return 1


async def main() -> int:
    try:
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport
    except ImportError:
        return fail("fastmcp is not installed; run: venv/bin/pip install -r requirements.txt")

    transport = StdioTransport(
        command=sys.executable,
        args=[str(ROOT / "mcp_server" / "server_fastmcp.py")],
        env=dict(os.environ),
        cwd=str(ROOT),
    )
    try:
        async with Client(transport) as client:
            tools = sorted(t.name for t in await client.list_tools())
            print(f"tools: {len(tools)}")
            if len(tools) != EXPECTED_TOOLS:
                return fail(f"expected {EXPECTED_TOOLS} tools, got {len(tools)}: {tools}")

            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            added = (await client.call_tool("add_decision", {
                "description": f"Smoke test: Faulkner DB install verified at {stamp}",
                "rationale": "Written by scripts/smoke_test.py to prove the server can store and read a decision.",
                "alternatives": ["skip the check"],
            })).data
            print(f"add_decision: status={added.get('status')} decision_id={added.get('decision_id')}")
            if added.get("status") != "created":
                return fail(f"add_decision did not create a decision: {added}")

            decision_id = added["decision_id"]
            result = await client.call_tool("query_decisions", {"query": decision_id})
            rows = result.structured_content.get("result", []) if result.structured_content else []
            if not rows:
                return fail(f"query_decisions('{decision_id}') returned nothing")
            row = rows[0]
            node_id = row.get("metadata", {}).get("node_id")
            print(f"query_decisions: source={row.get('source')} node_id={node_id}")
            if node_id != decision_id or row.get("source") != "id":
                return fail(f"query_decisions returned the wrong node: {row}")
    except Exception as e:  # the server exits early (bad password, no FalkorDB): say so plainly
        return fail(f"could not talk to the MCP server ({type(e).__name__}: {e}). "
                    "Run `venv/bin/python mcp_server/server_fastmcp.py </dev/null` to see its startup error.")
    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
