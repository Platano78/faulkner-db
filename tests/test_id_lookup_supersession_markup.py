"""Gate tests: exact-ID lookup in query_decisions, supersession markers, and the
tool-call-markup guard on add_decision. No live FalkorDB: the graph client and
hybrid_search are stubbed at the mcp_tools boundary."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mcp_server.mcp_tools as mcp_tools


def _node(**props):
    return SimpleNamespace(properties=props, labels=["Decision"])


class _FakeGraph:
    def __init__(self, nodes):
        self.nodes = {n.properties["id"]: n for n in nodes}
        self.queries = []

    def query(self, q, params=None):
        self.queries.append((q, params))
        ids = (params or {}).get("ids", [])
        if "RETURN n.id, n.superseded_by" in q:
            rs = [[i, self.nodes[i].properties["superseded_by"]] for i in ids
                  if i in self.nodes and self.nodes[i].properties.get("superseded_by")]
        else:
            rs = [[self.nodes[i]] for i in ids if i in self.nodes]
        return SimpleNamespace(result_set=rs)


class _FakeClient:
    def __init__(self, nodes):
        self.db = SimpleNamespace(graph=_FakeGraph(nodes))
        self.added = []
        self.connections = []

    def add_node(self, model):
        self.added.append(model)
        return model.id

    def connect_decisions(self, a, b, rel):
        self.connections.append((a, b, rel))


OLD = _node(id="D-0a0a0a0a", description="cache layer uses Redis 6", rationale="measured earlier in the year",
            alternatives='["keep it"]', timestamp="2026-10-01T00:00:00", superseded_by="D-1b1b1b1b")
NEW = _node(id="D-1b1b1b1b", description="cache layer moves to Redis 7", rationale="benchmark evidence in the design note",
            alternatives='["stay on Redis 6"]', timestamp="2026-12-04T17:49:47")
OTHER = _node(id="D-00000001", description="an unrelated decision text", rationale="some rationale that is long enough", alternatives="[]")


@pytest.fixture
def env(monkeypatch):
    client = _FakeClient([OLD, NEW, OTHER])
    monkeypatch.setattr(mcp_tools, "_get_client", lambda: client)
    calls = []

    async def fake_hybrid(q, c, node_label=None, top_k=15):
        calls.append(q)
        return ([{"content": "hybrid hit", "score": 0.5, "source": "graph", "timestamp": "t",
                  "metadata": {"node_id": "D-0a0a0a0a", "description": "x"}}], None)

    monkeypatch.setattr(mcp_tools, "hybrid_search", fake_hybrid)
    return client, calls


def run(coro):
    return asyncio.run(coro)


def test_id_query_returns_node_directly(env):
    _, calls = env
    rows = run(mcp_tools.query_decisions("D-1b1b1b1b"))
    assert calls == []  # hybrid search not touched
    assert len(rows) == 1
    r = rows[0]
    assert r["source"] == "id" and r["score"] == 1.0
    assert r["metadata"]["node_id"] == "D-1b1b1b1b"
    assert r["metadata"]["description"].startswith("cache layer moves to Redis 7")
    assert r["metadata"]["rationale"] and r["metadata"]["alternatives"]
    assert r["timestamp"] == "2026-12-04T17:49:47"
    assert set(r) == {"content", "score", "source", "timestamp", "metadata"}


def test_multiple_ids_in_query_order_with_commas_and_whitespace(env):
    rows = run(mcp_tools.query_decisions(" D-00000001, D-1b1b1b1b  D-00000001 "))
    assert [r["metadata"]["node_id"] for r in rows] == ["D-00000001", "D-1b1b1b1b"]


def test_unknown_id_falls_through_to_hybrid(env):
    _, calls = env
    rows = run(mcp_tools.query_decisions("D-ffffffff"))
    assert calls == ["D-ffffffff"]
    assert rows[0]["source"] == "graph"


def test_mixed_text_query_is_not_an_id_query(env):
    client, calls = env
    run(mcp_tools.query_decisions("why D-1b1b1b1b was chosen"))
    assert calls == ["why D-1b1b1b1b was chosen"]
    assert not any("n.id IN" in q and "RETURN n\n" in q for q, _ in client.db.graph.queries)


@pytest.mark.parametrize("q", ["", "   ", "D-1B1B1B1B", "D-1b1b1b1", "X-1b1b1b1b", "D-1b1b1b1b;MATCH"])
def test_parse_id_query_rejects_non_ids(q):
    assert mcp_tools._parse_id_query(q) == []


def test_superseded_marker_on_id_and_hybrid_paths(env):
    rows = run(mcp_tools.query_decisions("D-0a0a0a0a"))
    assert rows[0]["content"].startswith("[SUPERSEDED by D-1b1b1b1b] ")
    assert rows[0]["metadata"]["superseded_by"] == "D-1b1b1b1b"
    rows = run(mcp_tools.query_decisions("cache layer redis"))  # hybrid path, result not removed
    assert len(rows) == 1
    assert rows[0]["content"] == "[SUPERSEDED by D-1b1b1b1b] hybrid hit"
    assert rows[0]["metadata"]["superseded_by"] == "D-1b1b1b1b"


def test_unsuperseded_rows_untouched(env):
    r = run(mcp_tools.query_decisions("D-1b1b1b1b"))[0]
    assert "superseded_by" not in r["metadata"] and not r["content"].startswith("[SUPERSEDED")


# ---- tool-call markup guard

DESC = "Adopt a persistent server for the speech feature"
LEAKED = ('Because the persistent server is the only one that meets latency.</rationale>\n'
          '<parameter name="alternatives">["One-shot CLI (rejected: slow)", "Skip it"]</parameter>\n'
          '<parameter name="related_to">["D-2c2c2c2c", "D-3d3d3d3d"]</parameter>\n</invoke>\n')


def test_leaked_markup_is_recovered_not_stored(env):
    client, _ = env
    res = run(mcp_tools.add_decision(DESC, LEAKED, [], [], source="manual"))
    assert res["status"] == "created" and "recovered alternatives" in res["warning"]
    d = client.added[0]
    assert "<" not in d.rationale and d.rationale.endswith("latency.")
    assert d.alternatives == ["One-shot CLI (rejected: slow)", "Skip it"]
    assert d.related_to == ["D-2c2c2c2c", "D-3d3d3d3d"]


def test_explicit_alternatives_win_over_markup(env):
    client, _ = env
    run(mcp_tools.add_decision(DESC, LEAKED, ["explicit"], [], source="manual"))
    assert client.added[0].alternatives == ["explicit"]


def test_trailing_closers_only_are_stripped(env):
    client, _ = env
    run(mcp_tools.add_decision(DESC, "A perfectly fine rationale of enough length.</parameter>\n</invoke>\n", [], [], source="manual"))
    assert client.added[0].rationale == "A perfectly fine rationale of enough length."


@pytest.mark.parametrize("rat", [
    'ok rationale text that is long enough.</rationale><parameter name="alternatives">[not json</parameter>',
    'ok rationale text that is long enough.</rationale><parameter name="alternatives">"a string"</parameter>',
    'ok rationale text that is long enough.</rationale> stray <foo>',
])
def test_unparseable_markup_rejected_nothing_stored(env, rat):
    client, _ = env
    res = run(mcp_tools.add_decision(DESC, rat, [], [], source="manual"))
    assert res["status"] == "rejected"
    assert client.added == []


def test_markup_in_description_rejected(env):
    client, _ = env
    res = run(mcp_tools.add_decision("Adopt thing</rationale><parameter name=\"x\">", "a clean rationale that is long enough.", [], [], source="manual"))
    assert res["status"] == "rejected" and client.added == []


def test_clean_input_unchanged(env):
    client, _ = env
    res = run(mcp_tools.add_decision(DESC, "A clean rationale that is long enough, with a <b> in prose.", ["a"], ["D-1"], source="manual"))
    assert res["status"] == "created" and "warning" not in res


def test_prose_discussing_tags_is_not_a_leak(env):
    client, _ = env
    rat = "The harness emitted a <parameter> value and literal </parameter></invoke> tags mid-text; those were swallowed, so we validate."
    res = run(mcp_tools.add_decision(DESC, rat, [], [], source="manual"))
    assert res["status"] == "created" and client.added[0].rationale == rat


def test_unterminated_parameter_block_is_recovered(env):
    """Real stored shape: the closing </parameter> was swallowed too."""
    client, _ = env
    rat = 'A rationale long enough to pass.</rationale>\n<parameter name="alternatives">["alt one", "alt two"]'
    res = run(mcp_tools.add_decision(DESC, rat, [], [], source="manual"))
    assert res["status"] == "created"
    assert client.added[0].alternatives == ["alt one", "alt two"]
    assert client.added[0].rationale == "A rationale long enough to pass."
