#!/usr/bin/env python3
"""Repair Decision nodes whose `rationale` swallowed tool-call markup
(`...</rationale>\\n<parameter name="alternatives">[...]</parameter>...`), leaving
alternatives stored as "[]". Scans ALL Decision nodes read-only, then (with --apply)
rewrites rationale / alternatives / related_to using the same recovery routine
add_decision now applies on input (mcp_tools._recover_markup).

Dry-run by default; idempotent (a repaired node no longer matches). Take a backup first.
related_to: stored in the property (JSON string, as add_decision does) and, for ids that
exist as nodes with no RELATES_TO edge yet, linked via the normal connect_decisions path.
Needs FALKORDB_* env and PYTHONPATH = repo root.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_server import mcp_tools  # noqa: E402


def jload(v):
    try:
        x = json.loads(v) if isinstance(v, str) else v
        return x if isinstance(x, list) else []
    except json.JSONDecodeError:
        return []


def main(apply: bool) -> int:
    client = mcp_tools._get_client()
    g = client.db.graph
    nodes = [dict(r[0].properties) for r in g.query("MATCH (n:Decision) RETURN n").result_set]
    print(f"== repair_malformed_decisions [{'APPLY' if apply else 'DRY-RUN'}]: scanned {len(nodes)} Decision nodes")
    ids = {n["id"] for n in nodes}
    rc = 0
    hits = 0
    for n in nodes:
        rat = n.get("rationale") or ""
        if not mcp_tools._LEAK_RE.search(rat):
            continue
        hits += 1
        nid = n["id"]
        cur_alts, cur_rel = jload(n.get("alternatives")), jload(n.get("related_to"))
        try:
            new_rat, alts, rel, notes = mcp_tools._recover_markup(n.get("description", ""), rat, cur_alts, cur_rel)
        except ValueError as e:
            print(f"SKIP {nid}: {e}"); rc = 1; continue
        # related_to: keep existing property values, add recovered ones
        merged_rel = list(dict.fromkeys(list(cur_rel) + list(rel)))
        print(f"{'FIX ' if apply else 'WOULD FIX '}{nid}: rationale {len(rat)}->{len(new_rat)} chars; "
              f"alternatives {len(cur_alts)}->{len(alts)}; related_to {len(cur_rel)}->{len(merged_rel)}")
        if not apply:
            continue
        g.query("MATCH (n:Decision {id:$id}) SET n.rationale = $r, n.alternatives = $a, n.related_to = $rel",
                {"id": nid, "r": new_rat, "a": json.dumps(alts), "rel": json.dumps(merged_rel)})
        for rid in [x for x in rel if x in ids and x != nid]:
            have = g.query("MATCH (a:Decision {id:$a})-[r:RELATES_TO]-(b {id:$b}) RETURN count(r)", {"a": nid, "b": rid}).result_set[0][0]
            if not have:
                client.connect_decisions(nid, rid, "RELATES_TO")
                print(f"     + RELATES_TO {nid} -> {rid}")
    print(f"matched {hits} node(s)")
    return rc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write (default is dry-run)")
    sys.exit(main(ap.parse_args().apply))
