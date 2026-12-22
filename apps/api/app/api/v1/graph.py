from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from collections import defaultdict
from typing import Optional

from app.api.deps import get_db
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.services.graph_service import compute_inferred_edges
from app.services.job_service import JobService
from app.services.repository_service import RepositoryService
from app.services.api_execution_service import build_api_execution_graph
from app.schemas.api_execution import APIExecutionGraphResponse, APIExecutionGraphRequest

router = APIRouter(tags=["graph"])

_GRAPH_UNAVAILABLE = (
    "Graph service is unavailable in this environment "
    "(neo4j package not installed or neo4j server unreachable). "
    "Non-graph features continue to work normally."
)

# Sparsity threshold: if resolved_edges / files < this, run fallback inference
_SPARSITY_THRESHOLD = 0.15


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cluster_id_from_path(path: str, depth: int = 2) -> str:
    """Derive a stable cluster ID from a file path by taking the first `depth` segments."""
    parts = path.split("/")
    if len(parts) <= 1:
        return "root"
    return "/".join(parts[:depth])


def _adaptive_cluster_depth(all_files: list) -> int:
    """
    Choose cluster depth so we get at least 2 distinct clusters.
    Starts at depth=2 and increases up to depth=4 if needed.
    This prevents all files collapsing into a single cluster (e.g. Java monorepos).
    """
    for depth in range(2, 5):
        clusters = set()
        for row in all_files:
            path = row[1]  # path is second column
            parts = path.split("/")
            if len(parts) <= 1:
                clusters.add("root")
            else:
                clusters.add("/".join(parts[:depth]))
        if len(clusters) >= 2:
            return depth
    return 2  # fallback


def _risk_color(risk_score: float) -> str:
    if risk_score >= 70:
        return "high"
    if risk_score >= 40:
        return "medium"
    return "low"


# ---------------------------------------------------------------------------
# Multi-mode graph endpoint  GET /repos/{repo_id}/graph
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/graph")
def get_repo_knowledge_graph(
    repo_id: str,
    view: str = Query(default="clusters", pattern="^(clusters|files|hotspots|impact)$"),
    graph_type: str = Query(default="all", pattern="^(compile|runtime|all)$"),
    filter: Optional[str] = Query(default=None, pattern="^(all|flow|imports|symbols|api)$", description="UI filter: all, flow, imports, symbols, api"),
    changed: Optional[str] = Query(default=None, description="Comma-separated changed file paths for impact mode"),
    max_nodes: int = Query(default=80, ge=1, le=300),
    edge_types: str = Query(default="import,from_import,call,require,export,AST_IMPORT,CALLS,CONSTRUCTS,HANDLES"),
    db: Session = Depends(get_db),
):
    """
    Multi-mode repository knowledge graph.

    Modes:
    - clusters  (default): folder-based cluster nodes with aggregated edges
    - files:    individual file nodes with dependency edges
    - hotspots: same as files but nodes carry risk_score for color mapping
    - impact:   same as files but marks changed + impacted nodes

    Graph types:
    - all      (default): both compile-time and runtime edges
    - compile:  only import/from_import/require/export edges
    - runtime:  only call/event_trigger/event_handler/route_to_service/service_to_model edges
    
    Filters (NEW - maps UI to backend edge types):
    - all:      no filter (all edge types)
    - flow:     call edges only
    - imports:  import/from_import/require edges only
    - symbols:  symbol/uses_symbol edges only
    - api:      api/route_to_service edges only
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # Compile-time edge types (import/dependency relationships)
    _COMPILE_TYPES = frozenset({
        "import", "from_import", "require", "export",
        "AST_IMPORT", "IMPORTS", "EXPORTS", "EXTENDS", "IMPLEMENTS", "INHERITS",
        "html_loads_script", "html_loads_style",
    })
    # Runtime edge types (call/event/semantic relationships)
    _RUNTIME_TYPES = frozenset({
        "call", "CALLS", "CONSTRUCTS", "HANDLES", "THROWS", "CATCHES", "RETURNS",
        "event_trigger", "event_handler",
        "route_to_service", "service_to_model", "uses_symbol",
        "inferred_api", "gui_navigation", "gui_action", "gui_db_access",
        "component_tree", "router_page", "service_returns_to_route",
        "route_responds_to_frontend", "api",
    })

    # NEW: Apply UI filter if provided (takes precedence over edge_types)
    if filter and filter != "all":
        from app.services.graph_builder_v2 import get_edge_types_for_filter
        all_requested_types = get_edge_types_for_filter(filter)
    else:
        requested_types = [t.strip() for t in edge_types.split(",") if t.strip()]
        # Always include semantic edge types
        _SEMANTIC_TYPES = {"route_to_service", "service_to_model", "uses_symbol", "inferred_api", "api"}
        all_requested_types = list(dict.fromkeys(requested_types + list(_SEMANTIC_TYPES)))

    # Apply graph_type filter
    if graph_type == "compile":
        all_requested_types = [t for t in all_requested_types if t in _COMPILE_TYPES]
    elif graph_type == "runtime":
        all_requested_types = [t for t in all_requested_types if t in _RUNTIME_TYPES]
        # For runtime, always include all runtime semantic types
        for rt in _RUNTIME_TYPES:
            if rt not in all_requested_types:
                all_requested_types.append(rt)

    # ── Load all files ───────────────────────────────────────────────────────
    all_files = list(db.execute(
        select(
            File.id, File.path, File.language, File.file_kind,
            File.line_count, File.is_generated, File.is_vendor, File.is_test,
        ).where(File.repository_id == repo_id)
    ).all())

    if not all_files:
        return _empty_graph(repo_id, view)

    file_map = {row[0]: row for row in all_files}  # id → row

    # ── Load resolved edges (including semantic edge types) ──────────────────
    raw_edges = list(db.execute(
        select(
            DependencyEdge.source_file_id,
            DependencyEdge.target_file_id,
            DependencyEdge.edge_type,
        ).where(
            DependencyEdge.repository_id == repo_id,
            DependencyEdge.target_file_id.isnot(None),
            DependencyEdge.source_file_id.isnot(None),
            DependencyEdge.edge_type.in_(all_requested_types),
        )
    ).all())

    # ── Fallback: infer edges when graph is sparse ───────────────────────────
    # If resolved edge density is below threshold, derive additional inferred
    # edges from import statements, imports_list field, and naming heuristics.
    # Inferred edges are marked with edge_type="inferred" or "inferred_naming"
    # and are never persisted to the database.
    inferred_edges: list[tuple[str, str, str]] = []
    try:
        inferred_edges = compute_inferred_edges(
            db=db,
            repository_id=repo_id,
            resolved_edges=[(s, t, e) for s, t, e in raw_edges],
            all_files=all_files,
            sparsity_threshold=_SPARSITY_THRESHOLD,
        )
    except Exception:
        pass  # always degrade gracefully

    # Merge: resolved edges first, then inferred (deduplication by (src, tgt))
    all_edges = list(raw_edges)
    if inferred_edges:
        resolved_pairs = {(s, t) for s, t, _ in raw_edges}
        for s, t, e in inferred_edges:
            if (s, t) not in resolved_pairs and s in {r[0] for r in all_files} and t in {r[0] for r in all_files}:
                all_edges.append((s, t, e))
                resolved_pairs.add((s, t))

    # ── Load risk scores (for hotspot + impact modes) ────────────────────────
    risk_map: dict[str, float] = {}
    if view in ("hotspots", "impact"):
        try:
            from app.services.risk_service import RiskService
            rs = RiskService(db)
            for item in rs.get_hotspots(repo_id, limit=10000):
                risk_map[item["file_id"]] = item["risk_score"]
        except Exception:
            pass  # degrade gracefully

    # ── Parse changed files for impact mode ──────────────────────────────────
    changed_paths: set[str] = set()
    impacted_ids: set[str] = set()
    if view == "impact" and changed:
        changed_paths = {p.strip() for p in changed.split(",") if p.strip()}
        # Map paths to file IDs
        path_to_id = {row[1]: row[0] for row in all_files}
        changed_ids: set[str] = set()
        for cp in changed_paths:
            fid = path_to_id.get(cp)
            if fid:
                changed_ids.add(fid)
        # BFS 1-hop impact
        reverse_adj: dict[str, set[str]] = defaultdict(set)
        for src, tgt, _ in all_edges:
            if src != tgt:
                reverse_adj[tgt].add(src)
        for cid in changed_ids:
            for dep in reverse_adj.get(cid, set()):
                impacted_ids.add(dep)
        impacted_ids -= changed_ids  # don't double-mark

    # ── Dispatch to view builder ─────────────────────────────────────────────
    n_resolved = len(raw_edges)
    n_inferred = len(inferred_edges)

    if view == "clusters":
        cluster_depth = _adaptive_cluster_depth(all_files)
        result = _build_cluster_graph(repo_id, all_files, all_edges, max_nodes, n_resolved, n_inferred, cluster_depth=cluster_depth)
    else:
        result = _build_file_graph(
            repo_id, view, all_files, file_map, all_edges,
            risk_map, changed_paths, impacted_ids, max_nodes, n_resolved, n_inferred,
        )

    # Annotate edges with human-readable labels and graph layer
    result["edges"] = [_annotate_edge(e) for e in result.get("edges", [])]
    result["graph_type"] = graph_type
    result["graph_type_legend"] = _graph_type_legend(graph_type)
    result["filter"] = filter or "all"
    result["filter_legend"] = _filter_legend(filter or "all")

    # ── Truthful graph confidence ─────────────────────────────────────────────
    # Confidence must reflect ACTUAL data quality, not just algorithm output.
    # Rules:
    #   - < 5 resolved edges → always "low" regardless of edge types
    #   - import-only graph → "low" (compile-time only, no runtime insight)
    #   - call/semantic edges present → "medium" or "high" based on ratio
    #   - sparse graph (density < 0.15) → cap at "medium"
    n_resolved = result.get("total_resolved_edges", 0)
    n_total_files = result.get("total_files", 1)
    graph_density_ratio = n_resolved / max(n_total_files, 1)

    edges_in_view = result.get("edges", [])
    n_total_edges = len(edges_in_view)
    n_call_edges = sum(
        1 for e in edges_in_view
        if e.get("edge_type") in ("call", "event_trigger", "uses_symbol",
                                   "route_to_service", "service_to_model",
                                   "gui_navigation", "gui_action")
    )
    n_import_edges = sum(
        1 for e in edges_in_view
        if e.get("edge_type") in ("import", "from_import", "require", "export")
    )
    n_inferred_edges = sum(
        1 for e in edges_in_view
        if e.get("edge_type") in ("inferred", "inferred_naming")
    )

    call_ratio = n_call_edges / max(n_total_edges, 1)
    import_ratio = n_import_edges / max(n_total_edges, 1)
    inferred_ratio = n_inferred_edges / max(n_total_edges, 1)

    # Determine confidence with hard floors
    if n_resolved < 5:
        # Too few resolved edges — cannot trust any confidence claim
        graph_confidence = "low"
        graph_confidence_reason = f"Only {n_resolved} resolved edges — insufficient for reliable analysis."
    elif inferred_ratio >= 0.8:
        # Mostly inferred — heuristic fallback, not real analysis
        graph_confidence = "low"
        graph_confidence_reason = "Graph is primarily inferred from naming heuristics — re-index for real relationships."
    elif import_ratio >= 0.7 and call_ratio < 0.1:
        # Import-only graph — compile-time only, no runtime insight
        graph_confidence = "low"
        graph_confidence_reason = "Graph shows only import relationships — no runtime call data available."
    elif call_ratio >= 0.4:
        # Real call edges dominate — high confidence, but cap if sparse
        if graph_density_ratio < 0.15:
            graph_confidence = "medium"
            graph_confidence_reason = "Call edges present but graph is sparse — partial runtime visibility."
        else:
            graph_confidence = "high"
            graph_confidence_reason = "Strong call-graph coverage with good density."
    elif call_ratio >= 0.15 or (call_ratio + (n_call_edges / max(n_total_edges, 1))) >= 0.2:
        graph_confidence = "medium"
        graph_confidence_reason = "Mix of call and import edges — partial runtime visibility."
    else:
        graph_confidence = "low"
        graph_confidence_reason = "Insufficient call-graph data — analysis based on structural signals only."

    result["graph_confidence"] = graph_confidence
    result["graph_confidence_reason"] = graph_confidence_reason
    result["call_edge_ratio"] = round(call_ratio, 2)
    result["graph_density_ratio"] = round(graph_density_ratio, 3)
    result["edge_quality"] = {
        "resolved": n_resolved,
        "call": n_call_edges,
        "import": n_import_edges,
        "inferred": n_inferred_edges,
        "total_in_view": n_total_edges,
    }

    return result


def _empty_graph(repo_id: str, view: str) -> dict:
    return {
        "view": view,
        "repo_id": repo_id,
        "nodes": [],
        "edges": [],
        "legend": _legend(view),
        "total_files": 0,
        "total_resolved_edges": 0,
        "truncated": False,
    }


def _legend(view: str) -> dict:
    if view == "hotspots":
        return {"red": "high risk (≥70)", "orange": "medium risk (40–70)", "green": "low risk (<40)"}
    if view == "impact":
        return {"red": "directly changed", "orange": "impacted (1-hop)", "blue": "unaffected"}
    return {"indigo": "source", "amber": "test", "emerald": "config", "slate": "generated/vendor"}


# ---------------------------------------------------------------------------
# Edge annotation helpers
# ---------------------------------------------------------------------------

# Human-readable labels for each edge type
_EDGE_LABELS: dict[str, str] = {
    # Compile-time
    "import":                   "imports",
    "from_import":              "imports",
    "require":                  "requires",
    "export":                   "exports",
    "html_loads_script":        "loads script",
    "html_loads_style":         "loads style",
    # Runtime
    "call":                     "calls",
    "event_trigger":            "event-trigger",
    "event_handler":            "handles event",
    "gui_navigation":           "navigates to",
    "gui_action":               "triggers",
    "gui_db_access":            "accesses DB",
    # Semantic
    "route_to_service":         "calls service",
    "service_to_model":         "uses model",
    "uses_symbol":              "uses",
    "inferred_api":             "calls API",
    "component_tree":           "renders",
    "router_page":              "routes to",
    "service_returns_to_route": "returns to",
    "route_responds_to_frontend": "responds to",
    # Inferred
    "inferred":                 "depends on",
    "inferred_naming":          "depends on",
    "depends_on":               "depends on",
}

# Graph layer for each edge type
_EDGE_LAYER: dict[str, str] = {
    "import": "compile", "from_import": "compile", "require": "compile",
    "export": "compile", "html_loads_script": "compile", "html_loads_style": "compile",
    "call": "runtime", "event_trigger": "runtime", "event_handler": "runtime",
    "gui_navigation": "runtime", "gui_action": "runtime", "gui_db_access": "runtime",
    "route_to_service": "runtime", "service_to_model": "runtime",
    "uses_symbol": "runtime", "inferred_api": "runtime",
    "component_tree": "runtime", "router_page": "runtime",
    "service_returns_to_route": "runtime", "route_responds_to_frontend": "runtime",
    "inferred": "inferred", "inferred_naming": "inferred", "depends_on": "inferred",
}


def _annotate_edge(edge: dict) -> dict:
    """Add human-readable label and graph_layer to an edge dict."""
    etype = edge.get("edge_type") or edge.get("type") or "depends_on"
    edge["label"] = _EDGE_LABELS.get(etype, etype.replace("_", " "))
    edge["graph_layer"] = _EDGE_LAYER.get(etype, "inferred")
    edge["is_runtime"] = edge["graph_layer"] == "runtime"
    edge["is_compile"] = edge["graph_layer"] == "compile"
    return edge


def _graph_type_legend(graph_type: str) -> dict:
    if graph_type == "compile":
        return {
            "description": "Compile-time relationships (imports, dependencies)",
            "edge_types": ["import", "from_import", "require", "export"],
            "solid_line": "resolved import",
            "dashed_line": "inferred dependency",
        }
    if graph_type == "runtime":
        return {
            "description": "Runtime relationships (method calls, event flow)",
            "edge_types": ["call", "event_trigger", "route_to_service", "service_to_model"],
            "solid_line": "verified call",
            "dashed_line": "inferred call",
        }
    return {
        "description": "All relationships (compile-time + runtime)",
        "solid_line": "resolved relationship",
        "dashed_line": "inferred relationship",
        "compile_color": "#6366f1",
        "runtime_color": "#f97316",
    }


def _filter_legend(filter_name: str) -> dict:
    """
    Return legend for UI filter.
    Maps UI filter names to backend edge types.
    """
    legends = {
        "all": {
            "description": "All edges (imports, calls, symbols, API)",
            "edge_types": ["import", "from_import", "call", "symbol", "api"],
        },
        "flow": {
            "description": "Execution flow (function calls)",
            "edge_types": ["call"],
            "color": "#f97316",
        },
        "imports": {
            "description": "Import relationships (compile-time dependencies)",
            "edge_types": ["import", "from_import", "require", "export"],
            "color": "#6366f1",
        },
        "symbols": {
            "description": "Shared symbols (classes, functions used across files)",
            "edge_types": ["symbol", "uses_symbol"],
            "color": "#8b5cf6",
        },
        "api": {
            "description": "API routes (route → handler mapping)",
            "edge_types": ["api", "route_to_service"],
            "color": "#10b981",
        },
    }
    return legends.get(filter_name, legends["all"])


# ---------------------------------------------------------------------------
# Cluster view builder
# ---------------------------------------------------------------------------

def _build_cluster_graph(
    repo_id: str,
    all_files: list,
    raw_edges: list,
    max_nodes: int,
    n_resolved: int = 0,
    n_inferred: int = 0,
    cluster_depth: int = 2,
) -> dict:
    """
    Aggregate files into folder-based clusters.
    Cluster ID = first `cluster_depth` path segments (adaptive to avoid single-cluster collapse).
    Edges = aggregated inter-cluster dependency counts.
    Inferred edges are included and marked in edge metadata.
    """
    # Build set of inferred edge types for metadata tagging
    _INFERRED_TYPES = {"inferred", "inferred_naming"}

    # Map file_id → cluster_id
    file_to_cluster: dict[str, str] = {}
    cluster_files: dict[str, list] = defaultdict(list)

    for fid, path, lang, kind, lc, is_gen, is_vendor, is_test in all_files:
        cid = _cluster_id_from_path(path, depth=cluster_depth)
        file_to_cluster[fid] = cid
        cluster_files[cid].append({
            "id": fid, "path": path, "language": lang,
            "file_kind": kind, "line_count": lc or 0,
            "is_generated": bool(is_gen), "is_vendor": bool(is_vendor), "is_test": bool(is_test),
        })

    # Aggregate edges between clusters
    # Track whether any edge in a cluster pair is resolved vs inferred
    cluster_edge_agg: dict[tuple[str, str], dict] = defaultdict(
        lambda: {"count": 0, "resolved": 0, "inferred": 0}
    )
    for src_fid, tgt_fid, etype in raw_edges:
        src_c = file_to_cluster.get(src_fid)
        tgt_c = file_to_cluster.get(tgt_fid)
        if src_c and tgt_c and src_c != tgt_c:
            agg = cluster_edge_agg[(src_c, tgt_c)]
            agg["count"] += 1
            if etype in _INFERRED_TYPES:
                agg["inferred"] += 1
            else:
                agg["resolved"] += 1

    # Compute cluster degree
    cluster_degree: dict[str, int] = defaultdict(int)
    for (sc, tc), agg in cluster_edge_agg.items():
        cluster_degree[sc] += agg["count"]
        cluster_degree[tc] += agg["count"]

    # Select top clusters by degree + file count
    # Prioritize connected clusters over isolated single-file leaf nodes.
    # Strategy: always include all connected clusters first, then fill remaining
    # budget with the largest isolated clusters (by file count).
    all_cluster_ids = list(cluster_files.keys())
    connected_clusters = [c for c in all_cluster_ids if cluster_degree.get(c, 0) > 0]
    isolated_clusters = [c for c in all_cluster_ids if cluster_degree.get(c, 0) == 0]

    # Sort connected by degree desc, isolated by file count desc
    connected_clusters.sort(key=lambda c: -cluster_degree.get(c, 0))
    isolated_clusters.sort(key=lambda c: -len(cluster_files[c]))

    # When isolated clusters dominate (>3x connected), cap isolated to avoid
    # a graph that looks like "4 connected + 47 disconnected boxes".
    # Show at most 2x the number of connected clusters as isolated ones,
    # with a minimum of 5 isolated clusters always shown.
    if connected_clusters:
        max_isolated = max(5, len(connected_clusters) * 2)
    else:
        max_isolated = max_nodes  # no connected clusters — show all

    # Apply max_nodes cap
    budget_connected = min(len(connected_clusters), max_nodes)
    budget_isolated = min(len(isolated_clusters), min(max_isolated, max_nodes - budget_connected))
    all_cluster_ids = connected_clusters[:budget_connected] + isolated_clusters[:budget_isolated]
    cluster_set = set(all_cluster_ids)

    # Build nodes
    nodes = []
    for cid in all_cluster_ids:
        files_in = cluster_files[cid]
        file_count = len(files_in)
        # Infer dominant language
        langs = [f["language"] for f in files_in if f["language"]]
        dominant_lang = max(set(langs), key=langs.count) if langs else None
        # Infer kind
        kinds = [f["file_kind"] for f in files_in if f["file_kind"]]
        dominant_kind = max(set(kinds), key=kinds.count) if kinds else "source"

        nodes.append({
            "id": cid,
            "type": "cluster",
            "label": cid.split("/")[-1] or cid,
            "path": cid,
            "cluster_id": None,
            "risk_score": 0.0,
            "size": file_count,
            "degree": cluster_degree.get(cid, 0),
            "language": dominant_lang,
            "file_kind": dominant_kind,
            "meta": {
                "file_count": file_count,
                "changed": False,
                "impacted": False,
            },
        })

    # Build edges
    edges = []
    edge_idx = 0
    for (sc, tc), agg in cluster_edge_agg.items():
        if sc in cluster_set and tc in cluster_set:
            is_inferred_only = agg["resolved"] == 0 and agg["inferred"] > 0
            edges.append({
                "id": f"ce_{edge_idx}",
                "source": sc,
                "target": tc,
                "type": "inferred" if is_inferred_only else "depends_on",
                "edge_type": "inferred" if is_inferred_only else "depends_on",
                "weight": agg["count"],
                "count": agg["count"],
                "meta": {
                    "resolved_count": agg["resolved"],
                    "inferred_count": agg["inferred"],
                    "is_inferred": is_inferred_only,
                },
            })
            edge_idx += 1

    # Sparse-repo fallback: if cluster view has no edges but file-level edges exist,
    # promote the dominant cluster to show individual file nodes with their edges.
    # This prevents the "6 disconnected boxes" problem for single-package repos.
    if not edges and raw_edges:
        # Find the cluster with the most files and edges
        dominant_cluster = max(all_cluster_ids, key=lambda c: len(cluster_files[c]))
        dominant_files = cluster_files[dominant_cluster]
        dominant_file_ids = {f["id"] for f in dominant_files}

        # Build file-level nodes for the dominant cluster
        file_nodes = []
        for f in dominant_files[:max_nodes]:
            file_nodes.append({
                "id": f["id"],
                "type": "file",
                "label": f["path"].split("/")[-1],
                "path": f["path"],
                "cluster_id": dominant_cluster,
                "risk_score": 0.0,
                "size": 1,
                "degree": 0,
                "language": f.get("language"),
                "file_kind": f.get("file_kind", "source"),
                "meta": {"file_count": 1, "changed": False, "impacted": False},
            })

        # Build file-level edges within the dominant cluster
        file_node_ids = {n["id"] for n in file_nodes}
        file_edges = []
        fe_idx = 0
        seen_fe: set[tuple[str, str]] = set()
        for src_fid, tgt_fid, etype in raw_edges:
            if src_fid in file_node_ids and tgt_fid in file_node_ids:
                pair = (src_fid, tgt_fid)
                if pair not in seen_fe:
                    seen_fe.add(pair)
                    is_inf = etype in {"inferred", "inferred_naming"}
                    file_edges.append({
                        "id": f"fe_{fe_idx}",
                        "source": src_fid,
                        "target": tgt_fid,
                        "type": etype,
                        "edge_type": etype,
                        "weight": 1,
                        "count": 1,
                        "meta": {"is_inferred": is_inf},
                    })
                    fe_idx += 1

        if file_edges:
            # Update degree on nodes
            degree_map: dict[str, int] = defaultdict(int)
            for e in file_edges:
                degree_map[e["source"]] += 1
                degree_map[e["target"]] += 1
            for n in file_nodes:
                n["degree"] = degree_map.get(n["id"], 0)

            total_files = len(all_files)
            return {
                "view": "clusters",
                "repo_id": repo_id,
                "nodes": file_nodes,
                "edges": file_edges,
                "legend": _legend("files"),
                "total_files": total_files,
                "total_resolved_edges": n_resolved,
                "total_inferred_edges": n_inferred,
                "truncated": False,
                "sparse_fallback": True,
                "graph_stats": {
                    "node_count": len(file_nodes),
                    "edge_count": len(file_edges),
                    "resolved_edge_count": n_resolved,
                    "inferred_edge_count": n_inferred,
                    "cluster_count": 1,
                    "disconnected_clusters": 0,
                    "density": round(len(file_edges) / max(len(file_nodes), 1), 3),
                    "sparse": n_resolved == 0,
                    "typed_edge_counts": {},
                },
            }

    total_files = len(all_files)

    return {
        "view": "clusters",
        "repo_id": repo_id,
        "nodes": nodes,
        "edges": edges,
        "legend": _legend("clusters"),
        "total_files": total_files,
        "total_resolved_edges": n_resolved,
        "total_inferred_edges": n_inferred,
        "truncated": len(cluster_set) < len(cluster_files),
        "graph_stats": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "resolved_edge_count": n_resolved,
            "inferred_edge_count": n_inferred,
            "cluster_count": len(all_cluster_ids),
            "disconnected_clusters": sum(1 for cid in all_cluster_ids if cluster_degree.get(cid, 0) == 0),
            "density": round(n_resolved / max(total_files, 1), 3),
            "sparse": n_resolved < total_files * 0.15,
            "typed_edge_counts": {
                et: sum(1 for _, _, e in raw_edges if e == et)
                for et in {"route_to_service", "service_to_model", "uses_symbol", "inferred_api"}
                if any(e == et for _, _, e in raw_edges)
            },
        },
    }


# ---------------------------------------------------------------------------
# File / hotspot / impact view builder
# ---------------------------------------------------------------------------

def _build_file_graph(
    repo_id: str,
    view: str,
    all_files: list,
    file_map: dict,
    raw_edges: list,
    risk_map: dict[str, float],
    changed_paths: set[str],
    impacted_ids: set[str],
    max_nodes: int,
    n_resolved: int = 0,
    n_inferred: int = 0,
) -> dict:
    """Build a file-level graph for files/hotspots/impact views.

    For sparse graphs: prioritizes connected files over isolated ones.
    Inferred edges are tagged in metadata so the UI can style them differently.
    """
    _INFERRED_TYPES = {"inferred", "inferred_naming"}

    # Aggregate edges — track resolved vs inferred per (src, tgt) pair
    edge_agg: dict[tuple[str, str], dict] = defaultdict(
        lambda: {"count": 0, "types": set(), "resolved": 0, "inferred": 0}
    )
    for src, tgt, etype in raw_edges:
        if src != tgt:
            agg = edge_agg[(src, tgt)]
            agg["count"] += 1
            agg["types"].add(etype)
            if etype in _INFERRED_TYPES:
                agg["inferred"] += 1
            else:
                agg["resolved"] += 1

    # Compute degree (all edges, resolved + inferred)
    degree: dict[str, int] = defaultdict(int)
    for (src, tgt), agg in edge_agg.items():
        degree[src] += agg["count"]
        degree[tgt] += agg["count"]

    # For impact mode: always include changed + impacted files
    path_to_id = {row[1]: row[0] for row in all_files}
    changed_ids = {path_to_id[p] for p in changed_paths if p in path_to_id}
    priority_ids = changed_ids | impacted_ids

    # Select file IDs — prefer connected files over isolated ones
    all_ids = set(degree.keys())  # files with at least one edge

    # Also include isolated files up to budget (for completeness)
    all_file_ids = {row[0] for row in all_files}
    isolated_ids = all_file_ids - all_ids

    if view == "impact" and priority_ids:
        # Ensure changed/impacted are included
        remaining_connected = sorted(all_ids - priority_ids, key=lambda fid: -degree.get(fid, 0))
        selected_ids = priority_ids | set(remaining_connected[:max(0, max_nodes - len(priority_ids))])
    elif len(all_ids) >= max_nodes:
        # Enough connected files — use top by degree
        selected_ids = set(sorted(all_ids, key=lambda fid: -degree.get(fid, 0))[:max_nodes])
    else:
        # Fill remaining budget with isolated files (sorted by path for stability)
        budget_left = max_nodes - len(all_ids)
        selected_ids = all_ids | set(
            sorted(isolated_ids, key=lambda fid: file_map.get(fid, ("", ""))[1])[:budget_left]
        )

    if not selected_ids:
        return _empty_graph(repo_id, view)

    # Build nodes
    nodes = []
    for fid in selected_ids:
        row = file_map.get(fid)
        if not row:
            continue
        fid_, path, lang, kind, lc, is_gen, is_vendor, is_test = row
        parts = path.split("/")
        name = parts[-1]
        folder = "/".join(parts[:-1]) if len(parts) > 1 else ""
        risk_score = risk_map.get(fid_, 0.0)
        is_changed = fid_ in changed_ids
        is_impacted = fid_ in impacted_ids

        nodes.append({
            "id": fid_,
            "type": "file",
            "label": name,
            "path": path,
            "name": name,
            "folder": folder,
            "cluster_id": _cluster_id_from_path(path),
            "risk_score": round(risk_score, 2),
            "size": 1,
            "degree": degree.get(fid_, 0),
            "language": lang,
            "file_kind": kind or "source",
            "line_count": lc or 0,
            "is_generated": bool(is_gen),
            "is_vendor": bool(is_vendor),
            "is_test": bool(is_test),
            "meta": {
                "file_count": 1,
                "changed": is_changed,
                "impacted": is_impacted,
            },
        })

    # Build edges — include resolved and inferred, tag each
    edges = []
    edge_type_counts: dict[str, int] = defaultdict(int)
    for (src, tgt), agg in edge_agg.items():
        if src in selected_ids and tgt in selected_ids:
            # Pick the primary edge type (prefer resolved over inferred)
            resolved_types = [t for t in agg["types"] if t not in _INFERRED_TYPES]
            inferred_types = [t for t in agg["types"] if t in _INFERRED_TYPES]
            primary_type = resolved_types[0] if resolved_types else (inferred_types[0] if inferred_types else "depends_on")
            is_inferred = agg["resolved"] == 0

            edges.append({
                "id": f"{src}_{tgt}_{primary_type}",
                "source": src,
                "target": tgt,
                "type": primary_type,
                "edge_type": primary_type,
                "weight": agg["count"],
                "count": agg["count"],
                "meta": {
                    "is_inferred": is_inferred,
                    "resolved_count": agg["resolved"],
                    "inferred_count": agg["inferred"],
                    "all_types": list(agg["types"]),
                },
            })
            edge_type_counts[primary_type] += 1

    return {
        "view": view,
        "repo_id": repo_id,
        "nodes": nodes,
        "edges": edges,
        "legend": _legend(view),
        "edge_type_counts": dict(edge_type_counts),
        "total_files": len(all_files),
        "total_resolved_edges": n_resolved,
        "total_inferred_edges": n_inferred,
        "truncated": len(selected_ids) < len(all_file_ids),
        "graph_stats": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "resolved_edge_count": n_resolved,
            "inferred_edge_count": n_inferred,
            "isolated_node_count": sum(1 for n in nodes if n.get("degree", 0) == 0),
            "density": round(n_resolved / max(len(all_files), 1), 3),
            "sparse": n_resolved < len(all_files) * 0.15,
        },
    }


# ---------------------------------------------------------------------------
# SQL-backed graph data endpoint (legacy — kept for RepoGraphCanvas)
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/graph/data")
def get_repo_graph_data(
    repo_id: str,
    edge_types: str = Query(default="import,from_import,call,require,export"),
    max_nodes: int = Query(default=120, ge=1, le=500),
    min_degree: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """
    Return a bounded file-relationship graph for the repository.

    Only includes edges where target_file_id is resolved (local file-to-file).
    Aggregates multiple edges between the same source/target into one edge with a count.
    Bounds the graph to max_nodes by selecting the highest-degree files.
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    requested_types = [t.strip() for t in edge_types.split(",") if t.strip()]

    # ── Fetch all resolved edges for this repo ───────────────────────────────
    raw_edges = list(db.execute(
        select(
            DependencyEdge.source_file_id,
            DependencyEdge.target_file_id,
            DependencyEdge.edge_type,
        ).where(
            DependencyEdge.repository_id == repo_id,
            DependencyEdge.target_file_id.isnot(None),
            DependencyEdge.source_file_id.isnot(None),
            DependencyEdge.edge_type.in_(requested_types),
        )
    ).all())

    # ── Aggregate edges: (src, tgt, type) → count ───────────────────────────
    edge_agg: dict[tuple[str, str, str], int] = defaultdict(int)
    for src, tgt, etype in raw_edges:
        if src != tgt:  # skip self-loops
            edge_agg[(src, tgt, etype)] += 1

    # ── Compute degree per file ──────────────────────────────────────────────
    degree: dict[str, int] = defaultdict(int)
    for (src, tgt, _), cnt in edge_agg.items():
        degree[src] += cnt
        degree[tgt] += cnt

    # ── Collect all file IDs involved ────────────────────────────────────────
    all_file_ids: set[str] = set()
    for src, tgt, _ in edge_agg:
        all_file_ids.add(src)
        all_file_ids.add(tgt)

    # ── Apply min_degree filter ──────────────────────────────────────────────
    if min_degree > 0:
        all_file_ids = {fid for fid in all_file_ids if degree.get(fid, 0) >= min_degree}

    # ── Bound to max_nodes by highest degree ─────────────────────────────────
    if len(all_file_ids) > max_nodes:
        all_file_ids = set(
            sorted(all_file_ids, key=lambda fid: -degree.get(fid, 0))[:max_nodes]
        )

    if not all_file_ids:
        return {
            "nodes": [],
            "edges": [],
            "total_files": 0,
            "total_resolved_edges": 0,
            "edge_type_counts": {},
            "truncated": False,
        }

    # ── Fetch file metadata ──────────────────────────────────────────────────
    file_rows = list(db.execute(
        select(
            File.id,
            File.path,
            File.language,
            File.file_kind,
            File.line_count,
            File.is_generated,
            File.is_vendor,
            File.is_test,
        ).where(
            File.repository_id == repo_id,
            File.id.in_(list(all_file_ids)),
        )
    ).all())

    file_map = {row[0]: row for row in file_rows}

    # ── Build nodes ──────────────────────────────────────────────────────────
    nodes = []
    for fid in all_file_ids:
        row = file_map.get(fid)
        if not row:
            continue
        fid_, path, lang, kind, line_count, is_gen, is_vendor, is_test = row
        # Derive display name and folder
        parts = path.split("/")
        name = parts[-1]
        folder = "/".join(parts[:-1]) if len(parts) > 1 else ""

        nodes.append({
            "id": fid_,
            "path": path,
            "name": name,
            "folder": folder,
            "language": lang,
            "file_kind": kind or "source",
            "line_count": line_count or 0,
            "is_generated": bool(is_gen),
            "is_vendor": bool(is_vendor),
            "is_test": bool(is_test),
            "degree": degree.get(fid_, 0),
        })

    # ── Build edges (only between included nodes) ────────────────────────────
    edges = []
    edge_type_counts: dict[str, int] = defaultdict(int)
    for (src, tgt, etype), cnt in edge_agg.items():
        if src in all_file_ids and tgt in all_file_ids:
            edges.append({
                "id": f"{src}_{tgt}_{etype}",
                "source": src,
                "target": tgt,
                "edge_type": etype,
                "count": cnt,
            })
            edge_type_counts[etype] += 1

    # ── Total counts for context ─────────────────────────────────────────────
    total_files = db.scalar(
        select(func.count(File.id)).where(File.repository_id == repo_id)
    ) or 0
    total_resolved = db.scalar(
        select(func.count(DependencyEdge.id)).where(
            DependencyEdge.repository_id == repo_id,
            DependencyEdge.target_file_id.isnot(None),
        )
    ) or 0

    return {
        "nodes": nodes,
        "edges": edges,
        "total_files": total_files,
        "total_resolved_edges": total_resolved,
        "edge_type_counts": dict(edge_type_counts),
        "truncated": len(all_file_ids) < len(degree),
    }


# ---------------------------------------------------------------------------
# Legacy Neo4j endpoints (kept for backward compat, return 503 gracefully)
# ---------------------------------------------------------------------------

@router.post("/repos/{repo_id}/graph/sync", status_code=status.HTTP_202_ACCEPTED)
def trigger_graph_sync(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Trigger graph rebuild using Graph Builder V2.
    
    Extracts:
    - Call edges (runtime)
    - Import edges (compile-time)
    - Symbol edges (semantic)
    - API edges (runtime)
    """
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")

    job_service = JobService(db)
    try:
        from app.workers.tasks_graph import sync_repository_graph_v2
        job = job_service.create_job(
            repository_id=repo_id,
            job_type="sync_repository_graph",
            status="queued",
            message="Graph sync queued (v2)",
        )
        task = sync_repository_graph_v2.delay(repo_id, job.id)
        job_service.update_task_id(job.id, task.id)
        
        return {
            "message": "Graph sync started (v2)",
            "repository_id": repo_id,
            "job_id": job.id,
            "task_id": task.id,
        }
    except (RuntimeError, ImportError) as e:
        # Fallback: run synchronously if Celery not available
        logger.warning(f"Celery not available, running graph sync synchronously: {e}")
        from app.services.graph_builder_v2 import GraphBuilderV2
        builder = GraphBuilderV2(db)
        result = builder.build_graph(repo_id)
        
        return {
            "message": "Graph sync completed (synchronous)",
            "repository_id": repo_id,
            "result": result,
        }


@router.get("/repos/{repo_id}/graph/summary")
def get_graph_summary(
    repo_id: str,
    db: Session = Depends(get_db),
):
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.graph.graph_service import GraphService as Neo4jGraphService
        graph_service = Neo4jGraphService(db)
        summary = graph_service.get_repository_graph_summary(repo_id)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_GRAPH_UNAVAILABLE,
        )

    return summary


# ---------------------------------------------------------------------------
# API Execution Graph endpoint
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/api-execution-graph")
def get_api_execution_graph(
    repo_id: str,
    include_unverified: bool = Query(default=False, description="Include edges with unverified/inferred provenance"),
    max_depth: int = Query(default=10, ge=1, le=25, description="Maximum traversal depth"),
    db: Session = Depends(get_db),
) -> APIExecutionGraphResponse:
    """
    Get the evidence-backed API Execution Graph for a repository.
    
    Traces: API Endpoint -> Handler -> Service -> Repository -> Database
    
    Only constructs edges with actual repository evidence from Symbol Graph and RepositoryBrain.
    Does not infer relationships from naming conventions alone.
    
    Returns structured execution graph with provenance for each edge.
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    
    import time
    start_time = time.monotonic()
    
    graph = build_api_execution_graph(
        db=db,
        repository_id=repo_id,
        include_unverified=include_unverified,
        max_depth=max_depth,
    )
    
    build_time_ms = int((time.monotonic() - start_time) * 1000)
    
    return APIExecutionGraphResponse(
        graph=graph,
        build_time_ms=build_time_ms,
        warnings=graph.metadata.get("warnings", []) if graph.metadata else [],
    )
