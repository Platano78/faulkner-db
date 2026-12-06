#!/usr/bin/env python3
"""Mark Decision nodes as superseded by newer ones (sets n.superseded_by).

query_decisions then shows a superseded decision with a "[SUPERSEDED by <new id>]"
prefix and metadata.superseded_by. Nothing is deleted; results are never hidden.

Pairs come from the command line, a file, or both:
    python scripts/mark_superseded.py --pair D-0a0a0a0a D-1b1b1b1b
    python scripts/mark_superseded.py --file pairs.txt --apply

A pairs file holds one "OLD NEW" pair per line; anything after the two ids is a note,
blank lines and lines starting with # are ignored.

Dry-run by default: --apply writes. Idempotent: a pair that is already marked is
reported as "ok" and left alone. A decision already superseded by a DIFFERENT id is
never overwritten (exit 1). Both ids must exist as Decision nodes.
Take a backup first (scripts/backup-faulkner.sh).

Connection: FALKORDB_HOST / FALKORDB_PORT / FALKORDB_PASSWORD in the environment,
the same variables the MCP server reads. Run from the repo root.
"""
import argparse
import re
import sys
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_DECISION_ID_RE = re.compile(r"^D-[0-9a-f]{8}$")


def parse_pairs_file(text: str) -> List[Tuple[str, str]]:
    pairs = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            raise ValueError(f"line {n}: expected 'OLD NEW', got {line!r}")
        pairs.append((parts[0], parts[1]))
    return pairs


def validate_pairs(pairs: List[Tuple[str, str]]) -> None:
    if not pairs:
        raise ValueError("no pairs given: use --pair OLD NEW or --file PATH")
    for old, new in pairs:
        for nid in (old, new):
            if not _DECISION_ID_RE.match(nid):
                raise ValueError(f"{nid!r} is not a decision id (expected D- followed by 8 hex digits)")
        if old == new:
            raise ValueError(f"{old} cannot supersede itself")


def _get_superseded_by(graph, nid):
    """(exists, superseded_by) for a Decision id."""
    r = graph.query("MATCH (n:Decision {id:$id}) RETURN n.superseded_by", {"id": nid})
    if not r.result_set:
        return False, None
    return True, r.result_set[0][0]


def run(graph, pairs: List[Tuple[str, str]], apply: bool) -> int:
    print(f"== mark_superseded [{'APPLY' if apply else 'DRY-RUN'}]: {len(pairs)} pair(s)")
    rc = 0
    for old, new in pairs:
        exists, current = _get_superseded_by(graph, old)
        if not exists:
            print(f"SKIP {old}: decision not found"); rc = 1; continue
        if not _get_superseded_by(graph, new)[0]:
            print(f"SKIP {old}: successor {new} not found"); rc = 1; continue
        if current == new:
            print(f"ok   {old} already superseded_by {new}"); continue
        if current:
            print(f"SKIP {old}: already superseded_by {current} (wanted {new}); not overwriting"); rc = 1; continue
        if apply:
            graph.query("MATCH (n:Decision {id:$id}) SET n.superseded_by = $by", {"id": old, "by": new})
            print(f"SET  {old}.superseded_by = {new}")
        else:
            print(f"WOULD SET {old}.superseded_by = {new}")
    if not apply:
        print("dry run: nothing written; re-run with --apply to write")
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Mark Decision nodes as superseded (dry-run by default).")
    ap.add_argument("--pair", nargs=2, action="append", default=[], metavar=("OLD", "NEW"),
                    help="OLD is superseded by NEW (repeatable)")
    ap.add_argument("--file", type=Path, help="file with one 'OLD NEW [note]' pair per line")
    ap.add_argument("--apply", action="store_true", help="write (default is dry-run)")
    args = ap.parse_args(argv)
    try:
        pairs = [tuple(p) for p in args.pair]
        if args.file:
            pairs += parse_pairs_file(args.file.read_text())
        validate_pairs(pairs)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    from mcp_server import mcp_tools
    return run(mcp_tools._get_client().db.graph, pairs, args.apply)


if __name__ == "__main__":
    sys.exit(main())
