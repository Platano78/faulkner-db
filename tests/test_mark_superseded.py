"""scripts/mark_superseded.py: argument parsing, dry-run, apply, idempotence, no overwrite."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import mark_superseded as ms  # noqa: E402


class _Graph:
    def __init__(self, nodes):
        self.nodes = dict(nodes)  # id -> superseded_by (None if not superseded)
        self.writes = []

    def query(self, q, params):
        nid = params["id"]
        if q.lstrip().startswith("MATCH") and "SET" in q:
            self.writes.append((nid, params["by"]))
            self.nodes[nid] = params["by"]
            return SimpleNamespace(result_set=[])
        return SimpleNamespace(result_set=[[self.nodes[nid]]] if nid in self.nodes else [])


A, B, C = "D-0a0a0a0a", "D-1b1b1b1b", "D-2c2c2c2c"


def test_dry_run_writes_nothing(capsys):
    g = _Graph({A: None, B: None})
    assert ms.run(g, [(A, B)], apply=False) == 0
    assert g.writes == []
    assert f"WOULD SET {A}.superseded_by = {B}" in capsys.readouterr().out


def test_apply_sets_and_is_idempotent(capsys):
    g = _Graph({A: None, B: None})
    assert ms.run(g, [(A, B)], apply=True) == 0
    assert g.writes == [(A, B)]
    assert ms.run(g, [(A, B)], apply=True) == 0
    assert g.writes == [(A, B)]  # second run is a no-op
    assert f"ok   {A} already superseded_by {B}" in capsys.readouterr().out


def test_never_overwrites_a_different_successor():
    g = _Graph({A: C, B: None, C: None})
    assert ms.run(g, [(A, B)], apply=True) == 1
    assert g.writes == [] and g.nodes[A] == C


@pytest.mark.parametrize("nodes", [{B: None}, {A: None}])
def test_missing_old_or_new_is_skipped(nodes):
    g = _Graph(nodes)
    assert ms.run(g, [(A, B)], apply=True) == 1
    assert g.writes == []


def test_pairs_file_parsing():
    text = f"# comment\n\n{A} {B} replaced after the benchmark\n{B}   {C}\n"
    assert ms.parse_pairs_file(text) == [(A, B), (B, C)]
    with pytest.raises(ValueError):
        ms.parse_pairs_file(A)


@pytest.mark.parametrize("pairs", [[], [(A, A)], [("D-XYZ", B)], [(A, "P-1b1b1b1b")]])
def test_validate_rejects_bad_pairs(pairs):
    with pytest.raises(ValueError):
        ms.validate_pairs(pairs)


def test_main_bad_args_exit_2_without_touching_the_graph(capsys):
    assert ms.main(["--pair", A, A]) == 2
    assert "cannot supersede itself" in capsys.readouterr().err
    assert ms.main([]) == 2
