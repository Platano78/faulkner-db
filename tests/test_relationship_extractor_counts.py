"""create_edges counts only edges MERGE actually created; connectivity % stays <= 100."""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

# Stub the heavy ML imports only when they are not installed: an unconditional stub
# would shadow the real package for every test module collected after this one.
for _mod in ("sentence_transformers", "faiss"):
    try:
        __import__(_mod)
    except ImportError:
        sys.modules[_mod] = MagicMock()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingestion.relationship_extractor import RelationshipExtractor  # noqa: E402
from core.graphiti_client import FalkorDBAdapter  # noqa: E402


def _extractor(results):
    ex = RelationshipExtractor.__new__(RelationshipExtractor)
    it = iter(results)
    ex.client = SimpleNamespace(db=SimpleNamespace(create_relationship=lambda **kw: next(it)))
    ex.stats = {'total_edges_created': 0, 'nodes_with_edges': set(), 'nodes_processed': 1,
                'nodes_considered': 0,
                'explicit_references': 0, 'cross_references': 0, 'semantic_similarity': 0,
                'hierarchical': 0, 'llm_enhanced': 0}
    return ex


def test_only_new_edges_counted():
    ex = _extractor([True, False, False, None])
    rels = [("a", "b", "RELATES_TO", .9), ("a", "c", "RELATES_TO", .9),
            ("b", "c", "RELATES_TO", .9), ("c", "d", "RELATES_TO", .9)]
    assert ex.create_edges(rels) == 2          # True + None (unknown) ; False x2 excluded
    assert ex.stats['total_edges_created'] == 2


def test_all_existing_reports_zero():
    ex = _extractor([False, False])
    assert ex.create_edges([("a", "b", "R", .9), ("b", "c", "R", .9)]) == 0


def test_connectivity_percentage_incremental_not_inflated():
    ex = _extractor([False] * 3)
    ex.create_edges([("a", "b", "R", .9), ("b", "c", "R", .9), ("c", "d", "R", .9)])
    ex.stats['nodes_considered'] = 10          # whole graph; only 1 node was "new"
    pct = ex.generate_report()['statistics']['connectivity_percentage']
    assert pct == 40.0                          # 4 touched / 10 considered, not 4/1


def test_percentage_capped_and_zero_safe():
    ex = _extractor([])
    assert ex.generate_report()['statistics']['connectivity_percentage'] == 0
    ex.stats['nodes_with_edges'] = {"x", "y", "z"}
    ex.stats['nodes_considered'] = 2
    assert ex.generate_report()['statistics']['connectivity_percentage'] == 100.0


def test_adapter_returns_creation_flag():
    class G:
        def query(self, q):
            return SimpleNamespace(relationships_created=1 if "new" in q else 0)
    ad = FalkorDBAdapter.__new__(FalkorDBAdapter)
    ad.graph = G()
    assert ad.create_relationship("new", "b", "R", {}) is True
    assert ad.create_relationship("old", "b", "R", {}) is False
