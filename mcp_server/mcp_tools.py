import collections
import json
import sys
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime, timezone
from uuid import uuid4

from common import schemas
from common.schemas import DecisionInput, PatternInput, FailureInput, TimelineEntry, GapReportOutput
from common import utils
from common.utils import track_tool, knowledge_growth
from core.knowledge_types import Decision, Pattern, Failure
from core.graphiti_client import GraphitiClient
from core.hybrid_search import hybrid_search
from core.gap_detector import GapDetector
from mcp_server.networkx_analyzer import NetworkXAnalyzer
from mcp_server.ingestion_guards import validate_write, IngestionRejected

# Lazy client initialization
_client = None
_gap_detector = None
_networkx_analyzer = None

# --- Overflow capture (clamp-and-preserve for over-cap tool inputs) ---

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_OVERFLOW_LOG = _PROJECT_ROOT / "data" / "overflow_capture.jsonl"
_TRUNCATION_MARKER = " …[truncated]"


def _max_len(model, field_name: str) -> int:
    """Read the max_length constraint straight off a schema field, so the
    clamp logic can never drift from the Pydantic cap it protects."""
    for constraint in model.model_fields[field_name].metadata:
        if hasattr(constraint, "max_length") and constraint.max_length is not None:
            return constraint.max_length
    raise ValueError(f"{model.__name__}.{field_name} has no max_length constraint")


def _capture_overflow(tool: str, field: str, full_text: str) -> None:
    """Append the full, un-truncated text to the overflow log. Never raises."""
    try:
        _OVERFLOW_LOG.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "tool": tool,
            "field": field,
            "full_text": full_text,
        }
        with open(_OVERFLOW_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except Exception as e:
        print(f"Warning: could not write overflow_capture.jsonl: {e}", file=sys.stderr)


def _clamp_and_capture(tool: str, field: str, value: Optional[str], max_length: int) -> Tuple[Optional[str], Optional[str]]:
    """Clamp `value` to `max_length` if it exceeds the cap, preserving the
    full original text in data/overflow_capture.jsonl. Returns (value, warning)."""
    if value is None or len(value) <= max_length:
        return value, None
    original_len = len(value)
    truncated = value[: max_length - len(_TRUNCATION_MARKER)] + _TRUNCATION_MARKER
    _capture_overflow(tool, field, value)
    warning = (
        f"{field} truncated {original_len}→{max_length} chars; "
        f"full text preserved in data/overflow_capture.jsonl"
    )
    return truncated, warning

def _get_client():
    global _client
    if _client is None:
        _client = GraphitiClient()
    return _client

def _get_gap_detector():
    global _gap_detector
    if _gap_detector is None:
        _gap_detector = GapDetector(client=_get_client())
    return _gap_detector

def _get_networkx_analyzer():
    global _networkx_analyzer
    if _networkx_analyzer is None:
        _networkx_analyzer = NetworkXAnalyzer(_get_client())
    return _networkx_analyzer


# --- Exact-ID lookup + supersession markers ---

import re

_NODE_ID_RE = re.compile(r"^[DPF]-[0-9a-f]{8}$")


def _parse_id_query(query: str) -> List[str]:
    """Return the node ids if the stripped query consists ONLY of node ids
    (separated by whitespace and/or commas), else []. Duplicates dropped, order kept."""
    tokens = [t for t in re.split(r"[\s,]+", (query or "").strip()) if t]
    if not tokens or not all(_NODE_ID_RE.match(t) for t in tokens):
        return []
    return list(dict.fromkeys(tokens))


def _row_content(props: Dict[str, Any]) -> str:
    """Content text for an id-fetched node, same shape as graph_traversal rows."""
    if props.get("description") is not None or props.get("rationale") is not None:
        content = f"{props.get('description', '')} {props.get('rationale', '')}"
        alts = props.get("alternatives", "")
        if alts:
            content += " " + (" ".join(alts) if isinstance(alts, list) else str(alts))
        return content.strip()
    parts = [props.get(k) for k in ("name", "implementation", "attempt", "reason_failed", "lesson_learned") if props.get(k)]
    return " ".join(str(p) for p in parts).strip()


def _fetch_nodes_by_id(ids: List[str]) -> List[Dict[str, Any]]:
    """Fetch nodes by exact id (parameterized), returned in `ids` order, missing ids skipped."""
    result = _get_client().db.graph.query("MATCH (n) WHERE n.id IN $ids RETURN n", {"ids": ids})
    by_id: Dict[str, Dict[str, Any]] = {}
    for rec in result.result_set or []:
        node = rec[0]
        props = dict(node.properties)
        if getattr(node, "labels", None):
            props["type"] = node.labels[0]
        by_id[props.get("id")] = props
    rows = []
    for nid in ids:
        props = by_id.get(nid)
        if not props:
            continue
        rows.append({
            "content": _row_content(props),
            "score": 1.0,
            "source": "id",
            "timestamp": props.get("timestamp", ""),
            "metadata": {
                "node_id": nid,
                "description": props.get("description", props.get("name", "")),
                "rationale": props.get("rationale", ""),
                "alternatives": props.get("alternatives", ""),
                **({"superseded_by": props["superseded_by"]} if props.get("superseded_by") else {}),
            },
        })
    return rows


def _apply_supersession(rows: List[Dict[str, Any]]) -> None:
    """Add metadata.superseded_by and the '[SUPERSEDED by X] ' content prefix, in place.
    Results are never removed. A lookup failure leaves rows unmarked (logged)."""
    ids = list({r.get("metadata", {}).get("node_id") for r in rows if r.get("metadata", {}).get("node_id")})
    if not ids:
        return
    try:
        res = _get_client().db.graph.query(
            "MATCH (n) WHERE n.id IN $ids AND n.superseded_by IS NOT NULL RETURN n.id, n.superseded_by",
            {"ids": ids},
        )
        sup = {rec[0]: rec[1] for rec in (res.result_set or []) if rec[1]}
    except Exception as e:
        print(f"Warning: supersession lookup failed: {e}", file=sys.stderr)
        return
    for r in rows:
        nid = r.get("metadata", {}).get("node_id")
        by = sup.get(nid)
        if by:
            r["metadata"]["superseded_by"] = by
            prefix = f"[SUPERSEDED by {by}] "
            if not r["content"].startswith(prefix):
                r["content"] = prefix + r["content"]


# --- Tool-call markup guard (add_decision) ---

_MARKUP_RE = re.compile(r"</?(?:rationale|description|parameter|invoke|antml:[a-z_]+)\b[^>]*>")
# A leak is structural: a closing </rationale>, a named <parameter name="..."> opener, or
# closers dangling at the very end. Prose that merely discusses tags is left alone.
_LEAK_RE = re.compile(r'</rationale>|<parameter\s+name="|(?:</(?:parameter|invoke|rationale)>\s*)+\Z')
_PARAM_RE = re.compile(r'<parameter\s+name="(alternatives|related_to)">(.*?)(?:</parameter>|(?=<parameter\s+name=)|\Z)', re.S)


def _recover_markup(description: str, rationale: str, alternatives: List[str], related_to: List[str]):
    """Tool-call XML occasionally leaks into the `rationale` argument (a client
    serialisation fault: `...</rationale><parameter name="alternatives">[...]`).
    Recover what is parseable: text before `</rationale>` stays the rationale, the
    alternatives / related_to JSON arrays fill those fields when the caller left
    them empty. Anything left that still looks like markup is rejected, never stored.
    Returns (rationale, alternatives, related_to, notes); raises ValueError on rejection."""
    notes: List[str] = []
    if description and _LEAK_RE.search(description):
        raise ValueError("description contains tool-call markup (</rationale>, <parameter ...>); resend as plain text")
    if not rationale or not _LEAK_RE.search(rationale):
        return rationale, alternatives, related_to, notes
    head, sep, tail = rationale.partition("</rationale>")
    if not sep:
        # trailing closers only (</parameter></invoke>): strip them
        m0 = _LEAK_RE.search(rationale)
        head, tail = rationale[:m0.start()], rationale[m0.start():]
    found = {}
    for m in _PARAM_RE.finditer(tail):
        try:
            val = json.loads(m.group(2).strip())
        except json.JSONDecodeError:
            raise ValueError(f"rationale contains malformed <parameter name=\"{m.group(1)}\"> markup; resend fields separately")
        if not isinstance(val, list) or not all(isinstance(v, str) for v in val):
            raise ValueError(f"<parameter name=\"{m.group(1)}\"> in rationale is not a JSON list of strings")
        found[m.group(1)] = val
    leftover = _PARAM_RE.sub("", tail)
    leftover = _MARKUP_RE.sub("", leftover).strip()
    if leftover:
        raise ValueError("rationale contains unrecognised tool-call markup after </rationale>; resend as plain text")
    if _LEAK_RE.search(head):
        raise ValueError("rationale contains tool-call markup; resend as plain text")
    if "alternatives" in found and not alternatives:
        alternatives = found["alternatives"]
        notes.append("recovered alternatives from markup in rationale")
    if "related_to" in found and not related_to:
        related_to = found["related_to"]
        notes.append("recovered related_to from markup in rationale")
    notes.append("stripped tool-call markup from rationale")
    return head.rstrip(), alternatives, related_to, notes


@track_tool
async def add_decision(
    description: str,
    rationale: str,
    alternatives: List[str],
    related_to: List[str],
    source_files: Optional[List[str]] = None,
    source: Optional[str] = None
) -> Dict[str, str]:
    """Record an architectural decision with rationale and source tracking."""
    try:
        validate_write("Decision", name_fields={"description": description},
                       source_files=source_files, source=source)
    except IngestionRejected as e:
        return {"status": "rejected", "reason": str(e)}

    warnings: List[str] = []
    try:
        rationale, alternatives, related_to, notes = _recover_markup(description, rationale, alternatives, related_to)
    except ValueError as e:
        return {"status": "rejected", "reason": str(e)}
    warnings.extend(notes)

    # Clamp-and-preserve: over-cap inputs are truncated (not rejected); the
    # full original text is archived to data/overflow_capture.jsonl.
    description, w = _clamp_and_capture("add_decision", "description", description, _max_len(DecisionInput, "description"))
    if w:
        warnings.append(w)
    rationale, w = _clamp_and_capture("add_decision", "rationale", rationale, _max_len(DecisionInput, "rationale"))
    if w:
        warnings.append(w)

    # Validate input
    decision_input = DecisionInput(
        description=description,
        rationale=rationale,
        alternatives=alternatives,
        related_to=related_to
    )

    # Create Decision model
    decision_id = f"D-{uuid4().hex[:8]}"
    decision = Decision(
        id=decision_id,
        description=decision_input.description,
        rationale=decision_input.rationale,
        alternatives=decision_input.alternatives,
        related_to=decision_input.related_to,
        source_files=source_files or []
    )

    # Store in graph
    client = _get_client()
    client.add_node(decision)

    # Create relationships to related decisions
    for related_id in decision_input.related_to:
        try:
            client.connect_decisions(decision_id, related_id, "RELATES_TO")
        except Exception as e:
            # Log but don't fail if relationship creation fails
            print(f"Warning: Could not create relationship to {related_id}: {e}", file=sys.stderr)

    knowledge_growth['decisions'] += 1

    result = {"decision_id": decision_id, "status": "created"}
    if warnings:
        result["warning"] = "; ".join(warnings)
    return result


@track_tool
async def query_decisions(
    query: str,
    timeframe: Optional[Dict[str, str]] = None,
    limit: int = 15
) -> List[Dict[str, Any]]:
    """Query decisions using hybrid search.

    Args:
        query: Search query string.
        timeframe: Optional time range with 'start' and 'end' ISO dates.
        limit: Maximum number of results to return (1-50, default 15).
    """
    limit = max(1, min(limit, 50))

    # Exact-ID lookup: a query made only of node ids fetches those nodes directly.
    ids = _parse_id_query(query)
    if ids:
        try:
            id_rows = _fetch_nodes_by_id(ids[:50])
        except Exception as e:
            print(f"Warning: id lookup failed, falling back to search: {e}", file=sys.stderr)
            id_rows = []
        if id_rows:
            id_rows = id_rows[:limit]
            _apply_supersession(id_rows)
            return id_rows

    # Build query string with timeframe if provided
    if timeframe:
        query_with_time = f"{query} in {timeframe.get('start', '')} to {timeframe.get('end', '')}"
    else:
        query_with_time = query

    # Execute hybrid search, scoped to Decision nodes and honoring the requested limit
    results, metrics = await hybrid_search(query_with_time, _get_client(), node_label="Decision", top_k=limit)

    rows = [
        {
            'content': r['content'],
            'score': r.get('rerank_score', r.get('score', 0)),
            'source': r.get('source', 'unknown'),
            'timestamp': r.get('timestamp', ''),
            'metadata': dict(r.get('metadata', {}))
        }
        for r in results[:limit]
    ]
    _apply_supersession(rows)
    return rows


@track_tool
async def add_pattern(
    name: str,
    implementation: str,
    use_cases: List[str],
    context: str,
    source_files: Optional[List[str]] = None,
    source: Optional[str] = None
) -> Dict[str, str]:
    """Store a successful implementation pattern with source tracking."""
    try:
        validate_write("Pattern", name_fields={"name": name, "context": context},
                       source_files=source_files, source=source)
    except IngestionRejected as e:
        return {"status": "rejected", "reason": str(e)}
    # Validate input
    pattern_input = PatternInput(
        name=name,
        implementation=implementation,
        use_cases=use_cases,
        context=context
    )
    
    # Create Pattern model
    pattern_id = f"P-{uuid4().hex[:8]}"
    pattern = Pattern(
        id=pattern_id,
        name=pattern_input.name,
        implementation=pattern_input.implementation,
        use_cases=pattern_input.use_cases,
        context=pattern_input.context,
        source_files=source_files or []
    )
    
    # Store in graph
    _get_client().add_node(pattern)
    knowledge_growth['patterns'] += 1
    
    return {"pattern_id": pattern_id, "status": "created"}


@track_tool
async def add_failure(
    attempt: str,
    reason_failed: str,
    lesson_learned: str,
    alternative_solution: Optional[str] = None,
    source_files: Optional[List[str]] = None,
    source: Optional[str] = None
) -> Dict[str, str]:
    """Document what didn't work and why with source tracking."""
    try:
        validate_write("Failure", name_fields={"attempt": attempt, "lesson_learned": lesson_learned},
                       source_files=source_files, source=source)
    except IngestionRejected as e:
        return {"status": "rejected", "reason": str(e)}

    # Clamp-and-preserve: over-cap inputs are truncated (not rejected); the
    # full original text is archived to data/overflow_capture.jsonl.
    warnings: List[str] = []
    attempt, w = _clamp_and_capture("add_failure", "attempt", attempt, _max_len(FailureInput, "attempt"))
    if w:
        warnings.append(w)
    reason_failed, w = _clamp_and_capture("add_failure", "reason_failed", reason_failed, _max_len(FailureInput, "reason_failed"))
    if w:
        warnings.append(w)
    lesson_learned, w = _clamp_and_capture("add_failure", "lesson_learned", lesson_learned, _max_len(FailureInput, "lesson_learned"))
    if w:
        warnings.append(w)
    alternative_solution, w = _clamp_and_capture("add_failure", "alternative_solution", alternative_solution, _max_len(FailureInput, "alternative_solution"))
    if w:
        warnings.append(w)

    # Validate input
    failure_input = FailureInput(
        attempt=attempt,
        reason_failed=reason_failed,
        lesson_learned=lesson_learned,
        alternative_solution=alternative_solution
    )

    # Create Failure model
    failure_id = f"F-{uuid4().hex[:8]}"
    failure = Failure(
        id=failure_id,
        attempt=failure_input.attempt,
        reason_failed=failure_input.reason_failed,
        lesson_learned=failure_input.lesson_learned,
        alternative_solution=failure_input.alternative_solution,
        source_files=source_files or []
    )

    # Store in graph
    _get_client().add_node(failure)
    knowledge_growth['failures'] += 1

    result = {"failure_id": failure_id, "status": "created"}
    if warnings:
        result["warning"] = "; ".join(warnings)
    return result


@track_tool
async def find_related(
    node_id: str,
    depth: int = 1,
    include_similar: bool = False,
) -> List[Dict[str, Any]]:
    """Find related knowledge nodes via graph traversal.

    By default, traverses only STRUCTURAL relationships (RELATES_TO, SOLVES,
    IMPLEMENTS, DEPENDS_ON, REFERENCES, ADDRESSES, SIMILAR_TO, CONTRADICTS),
    excluding the noisy SEMANTICALLY_SIMILAR edges auto-generated from embeddings.

    Args:
        node_id: The node id to traverse from.
        depth: Hop count (1..N).
        include_similar: If True, also traverse SEMANTICALLY_SIMILAR edges.
    """
    if depth < 1:
        return []

    try:
        # Use Cypher to get related nodes with full content in one query
        client = _get_client()

        # Type filter — structural by default
        if include_similar:
            type_filter = ""  # allow all edge types
        else:
            type_filter = ":RELATES_TO|SOLVES|IMPLEMENTS|DEPENDS_ON|REFERENCES|ADDRESSES|SIMILAR_TO|CONTRADICTS"

        # Query for nodes within specified depth, returning full node properties
        cypher_query = f'''
        MATCH path = (start {{id:"{node_id}"}})-[r{type_filter}*1..{depth}]-(related)
        RETURN DISTINCT
            related.id AS id,
            related.description AS description,
            related.rationale AS rationale,
            related.alternatives AS alternatives,
            related.implementation AS implementation,
            related.attempt AS attempt,
            related.lesson_learned AS lesson_learned,
            related.type AS type,
            labels(related)[0] AS node_type,
            length(path) AS distance
        ORDER BY distance
        LIMIT 50
        '''
        
        result = client.db.graph.query(cypher_query)
        
        results = []
        if result.result_set:
            for record in result.result_set:
                (node_id, description, rationale, alternatives, 
                 implementation, attempt, lesson_learned, node_type_prop,
                 node_type_label, distance) = record
                
                # Build node data with available properties
                node_data = {
                    'id': node_id,
                    'distance': distance,
                    'type': node_type_label or node_type_prop
                }
                
                # Add content properties if they exist
                if description:
                    node_data['description'] = description
                if rationale:
                    node_data['rationale'] = rationale
                if alternatives:
                    node_data['alternatives'] = alternatives
                if implementation:
                    node_data['implementation'] = implementation
                if attempt:
                    node_data['attempt'] = attempt
                if lesson_learned:
                    node_data['lesson_learned'] = lesson_learned
                
                results.append(node_data)
        
        return results
        
    except Exception as e:
        # Log error and return empty list
        print(f"Error in find_related for node {node_id}: {e}", file=sys.stderr)
        return []


@track_tool
async def detect_gaps(include_similar: bool = False) -> Dict[str, Any]:
    """Run NetworkX structural gap analysis on knowledge graph.

    By default runs on the STRUCTURAL subgraph (excluding SEMANTICALLY_SIMILAR
    edges from embeddings) so isolated-node / bridge detection reflects real
    knowledge gaps, not embedding noise.

    Returns comprehensive analysis including:
    - Isolated nodes (no structural connections)
    - Disconnected clusters
    - Bridge nodes (critical connectors)
    - Connectivity metrics
    """
    # Reset cached graph so the include_similar flag takes effect each call
    analyzer = _get_networkx_analyzer()
    analyzer.graph = None
    return await analyzer.detect_gaps(include_similar=include_similar)


@track_tool
async def get_timeline(
    topic: str,
    start_date: str,
    end_date: str
) -> List[Dict[str, Any]]:
    """Get timeline view of knowledge nodes matching topic, filtered by date range.
    
    Args:
        topic: Topic to filter nodes by (searches in content)
        start_date: Start date in ISO8601 format
        end_date: End date in ISO8601 format
        
    Returns:
        List of timeline entries sorted chronologically
    """
    import time
    start_time = time.time()
    
    try:
        # Validate date inputs
        try:
            datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            datetime.fromisoformat(end_date.replace('Z', '+00:00'))
        except ValueError as e:
            print(f"Invalid date format for timeline query: {start_date} to {end_date}: {e}", file=sys.stderr)
            return []

        if start_date > end_date:
            print(f"Invalid date range: start_date {start_date} after end_date {end_date}", file=sys.stderr)
            return []

        # Get client
        client = _get_client()

        # Query nodes with temporal filtering and topic matching
        cypher_query = '''
        MATCH (n)
        WHERE n.timestamp >= $start_date
          AND n.timestamp <= $end_date
        RETURN
            n.id AS id,
            labels(n)[0] AS type,
            n.timestamp AS timestamp,
            n.description AS description,
            n.name AS name,
            n.implementation AS implementation,
            n.attempt AS attempt,
            n.rationale AS rationale
        ORDER BY n.timestamp ASC
        LIMIT 1000
        '''

        # Use parameterized query for safety
        result = client.db.graph.query(cypher_query, {'start_date': start_date, 'end_date': end_date})

        timeline = []
        if result.result_set:
            for record in result.result_set:
                (node_id, node_type, timestamp, description, name,
                 implementation, attempt, rationale) = record

                # Build content based on node type
                content = {}
                if description:
                    content['description'] = description
                if name:
                    content['name'] = name
                if implementation:
                    content['implementation'] = implementation
                if attempt:
                    content['attempt'] = attempt
                if rationale:
                    content['rationale'] = rationale

                # Filter by topic if content matches (case-insensitive)
                if topic:
                    content_str = str(content).lower()
                    if topic.lower() not in content_str:
                        continue

                timeline.append({
                    'timestamp': timestamp if timestamp else start_date,
                    'type': node_type.lower() if node_type else 'unknown',
                    'id': node_id,
                    'content': content
                })

        # Log performance metrics
        execution_time = time.time() - start_time
        print(f"Timeline query executed in {execution_time:.3f}s, returned {len(timeline)} results", file=sys.stderr)
        
        return timeline

    except Exception as e:
        execution_time = time.time() - start_time
        print(f"Error fetching timeline after {execution_time:.3f}s: {e}", file=sys.stderr)
        return []


# Tool registry for MCP server
TOOL_REGISTRY = {
    'add_decision': add_decision,
    'query_decisions': query_decisions,
    'add_pattern': add_pattern,
    'add_failure': add_failure,
    'find_related': find_related,
    'detect_gaps': detect_gaps,
    'get_timeline': get_timeline,
}
