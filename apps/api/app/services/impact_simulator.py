"""
impact_simulator.py — Proactive Change Impact & Risk Prediction Engine.

Answers TWO questions:
  1. "If I change THIS → what breaks?"  (simulate)
  2. "What is risky RIGHT NOW?"          (hotspot_scan)

Pipeline (simulate):
1. Resolve target → seed IDs
2. Reverse BFS over DependencyEdge
3. Annotate with execution-path membership (ExecutionMapV2)
4. Score with execution-aware weights (runtime > static)
5. Sort: in_execution_path → risk_score → verified
6. Bucket high / medium / low
7. Hotspot detection on impacted nodes
8. Proactive alerts + recommended_changes
9. Confidence scoring (data-driven, never fixed)
10. Blast-radius summary, breakage predictions, next_steps

Pipeline (hotspot_scan):
1. Load ALL files + symbols for the repo
2. Score every file by: execution-path usage + API exposure + fan-in + test coverage
3. Return top-N hotspots with reasons + recommended_changes + alerts

SCORING (0-10):
  +5  direct call edge
  +4  API route handler
  +3  node is in a live execution path
  +2  import / from_import edge
  +1  edge is verified (AST-confirmed, not inferred)
  +2  bonus: node appears in > 1 execution path
  depth penalty: score × max(0.4, 1 − depth × 0.2)

CONFIDENCE:
  Based on: execution-path coverage + graph completeness + inference ratio
  Never returns a fixed value.

HARD RULES:
- NO hardcoding
- Uses real DependencyEdge + ExecutionMapV2 data
- Degrades gracefully when graph is sparse or empty
- Never crashes
"""
from __future__ import annotations

import logging
from collections import deque
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.symbol import Symbol

logger = logging.getLogger(__name__)

TargetType = Literal["file", "function", "api"]
ImpactLevel = Literal["high", "medium", "low"]

# Scoring constants
_W_CALL       = 5.0
_W_API        = 4.0
_W_EXEC_PATH  = 3.0
_W_IMPORT     = 2.0
_W_VERIFIED   = 1.0
_W_MULTI_PATH = 2.0
_MAX_DEPTH    = 3
_RISK_HIGH    = 7.0
_RISK_MEDIUM  = 4.0


def _clamp(v: float, lo: float = 0.0, hi: float = 10.0) -> float:
    return max(lo, min(hi, v))


def _impact_level(score: float) -> ImpactLevel:
    if score >= _RISK_HIGH:
        return "high"
    if score >= _RISK_MEDIUM:
        return "medium"
    return "low"


def _score_node(
    edge_type: str,
    verified: bool,
    in_execution_path: bool,
    paths_count: int,
    depth: int,
) -> float:
    """
    Execution-aware risk scoring.

    Priority order (runtime > static):
      1. Direct call edges          (+5)
      2. API route handlers         (+4)
      3. In a live execution path   (+3)
      4. Import edges               (+2)
      5. Verified by AST            (+1)
      6. Multi-path bonus           (+2 if paths_count > 1)

    Depth penalty: score x max(0.4, 1 - depth x 0.2)
    """
    raw = 0.0

    if edge_type == "call":
        raw += _W_CALL
    elif edge_type in ("api", "route_to_service"):
        raw += _W_API
    elif edge_type in ("import", "from_import", "symbol", "uses_symbol"):
        raw += _W_IMPORT

    if in_execution_path:
        raw += _W_EXEC_PATH

    if verified:
        raw += _W_VERIFIED

    if paths_count > 1:
        raw += _W_MULTI_PATH

    depth_factor = max(0.4, 1.0 - depth * 0.2)
    return round(_clamp(raw * depth_factor), 2)


def _reason_string(edge_type: str, src_ref: str | None, tgt_ref: str | None) -> str:
    tgt_name = tgt_ref.split(".")[-1] if tgt_ref else "target"
    src_name = src_ref or "this file"
    if edge_type == "call":
        return f"{src_name}() calls {tgt_name}()"
    if edge_type in ("api", "route_to_service"):
        return f"API handler {src_name}() serves route using {tgt_name}"
    if edge_type in ("import", "from_import"):
        return f"imports {tgt_name} from target"
    if edge_type in ("symbol", "uses_symbol"):
        return f"uses symbol {tgt_name} defined in target"
    return f"depends on {tgt_name} via {edge_type}"


class ImpactSimulator:
    """
    Execution-Aware Change Impact Simulation Engine.

    Usage:
        sim = ImpactSimulator(db)
        result = sim.simulate(repo_id, {"type": "file", "value": "backend/auth.py"})
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self._exec_map = None

    def _get_exec_map(self):
        if self._exec_map is None:
            from app.services.execution_map_v2 import ExecutionMapV2
            self._exec_map = ExecutionMapV2(self.db)
        return self._exec_map

    # Public API

    def simulate(self, repo_id: str, target: dict) -> dict:
        """
        Run execution-aware impact simulation for a given target.

        Args:
            repo_id:  Repository UUID
            target:   {"type": "file"|"function"|"api", "value": "<path or name>"}

        Returns:
            Structured impact report (always safe, never raises).
        """
        logger.info(f"[IMPACT] TARGET: {target}")
        try:
            return self._run(repo_id, target)
        except Exception as exc:
            logger.exception("[IMPACT] Unexpected error during simulation")
            return self._empty_response(target, warning=f"Simulation failed: {exc}")

    def hotspot_scan(self, repo_id: str, top_n: int = 10) -> dict:
        """
        Proactive hotspot detection — no user query needed.

        Scans ALL files in the repository and ranks them by risk:
          - execution-path usage (how many live paths touch this file)
          - API exposure (does it contain route handlers)
          - dependency fan-in (how many files depend on it)
          - test coverage proxy (is there a test file for it)

        Returns hotspots, alerts, recommended_changes, and confidence.
        Always safe — returns empty lists if graph is sparse.
        """
        logger.info(f"[IMPACT] HOTSPOT SCAN: repo={repo_id} top_n={top_n}")
        try:
            return self._run_hotspot_scan(repo_id, top_n)
        except Exception as exc:
            logger.exception("[IMPACT] Hotspot scan failed")
            return {
                "hotspots":            [],
                "alerts":              [],
                "recommended_changes": [],
                "confidence":          0.0,
                "warning":             f"Hotspot scan failed: {exc}",
            }

    def what_if(self, repo_id: str, simulations: list[str]) -> dict:
        """
        What-if simulation for multiple simultaneous changes.

        Args:
            repo_id:      Repository UUID
            simulations:  List of target values to simulate together
                          e.g. ["remove validate_user", "modify login"]

        Returns:
            Combined predicted_impact, merged breakages, and per-target results.
        """
        logger.info(f"[IMPACT] WHAT-IF: {simulations}")
        try:
            return self._run_what_if(repo_id, simulations)
        except Exception as exc:
            logger.exception("[IMPACT] What-if simulation failed")
            return {
                "simulations":      simulations,
                "predicted_impact": [f"Simulation failed: {exc}"],
                "per_target":       [],
                "merged_breakages": [],
                "confidence":       0.0,
                "warning":          str(exc),
            }

    # Internal orchestration

    def _run(self, repo_id: str, target: dict) -> dict:
        target_type: str = (target.get("type") or "file").lower()
        target_value: str = (target.get("value") or "").strip()

        if not target_value:
            return self._empty_response(target, warning="target.value is empty")

        # Step 1: resolve target
        seed_file_ids, seed_symbol_names = self._resolve_target(
            repo_id, target_type, target_value
        )

        if not seed_file_ids and not seed_symbol_names:
            logger.info(f"[IMPACT] IMPACTED COUNT: 0 (target not found in graph)")
            return self._empty_response(
                target,
                warning=(
                    f"Target '{target_value}' not found in repository index. "
                    "Ensure the graph has been built."
                ),
            )

        # Step 2: reverse BFS
        raw_nodes = self._reverse_bfs(repo_id, seed_file_ids, seed_symbol_names)

        # Step 3: annotate with execution-path membership
        exec_index = self._build_execution_index(repo_id)
        nodes = self._annotate_execution(raw_nodes, exec_index)
        
        # Calculate blast radius metrics
        direct_dependents = sum(1 for n in nodes if n["depth"] == 1)
        transitive_dependents = len(nodes) - direct_dependents
        affected_files = len({n["file_id"] for n in nodes})
        affected_symbols = len({n["function"] for n in nodes if n.get("function")})
        affected_endpoints = sum(1 for n in nodes if n["edge_type"] in ("api", "route_to_service"))
        affected_tests = sum(1 for n in nodes if n["is_test"])
        
        blast_radius = {
            "direct_dependents": direct_dependents,
            "transitive_dependents": transitive_dependents,
            "affected_files": affected_files,
            "affected_symbols": affected_symbols,
            "affected_endpoints": affected_endpoints,
            "affected_tests": affected_tests,
        }

        # Step 10: confidence (data-driven, never fixed)
        from sqlalchemy import func as _sqlfunc
        total_edges = self.db.scalar(
            select(_sqlfunc.count(DependencyEdge.id)).where(
                DependencyEdge.repository_id == repo_id
            )
        ) or 0
        
        confidence = self._compute_confidence(
            nodes=nodes,
            exec_index=exec_index,
            total_edges=total_edges,
        )

        if not nodes:
            # Case A: Target exists, but has 0 dependents
            return {
                "target":          target,
                "status":          "TARGET_FOUND_NO_IMPACT",
                "impact_summary":  "No dependent components were found.",
                "summary":         "No dependent components were found.",
                "total_impacted":  0,
                "high_impact":     [],
                "medium_impact":   [],
                "low_impact":      [],
                "execution_impact": {
                    "paths_affected":  0,
                    "critical_flows":  [],
                    "execution_aware": True,
                },
                "hotspots":            [],
                "alerts":              [],
                "recommended_changes": [],
                "priority_actions":    [],
                "fix_first":           [],
                "evidence":            [
                    {"file": target_value, "line": None, "reason": "Target has no incoming dependency edges.", "verified": True}
                ],
                "next_steps":       [
                    "Target has no direct or indirect dependents in the current graph."
                ],
                "likely_breakages": [],
                "confidence":       confidence,
                "graph":            {"nodes": [{"id": "target", "label": target_value, "type": "target", "impact_level": "target"}], "edges": [], "impact_level": "low"},
                "blast_radius":     blast_radius,
                "debug":            {
                    "seed_file_ids":        seed_file_ids,
                    "seed_symbols":         seed_symbol_names,
                    "depth_limit":          3,
                    "total_impacted":       0,
                    "execution_paths_used": True,
                    "exec_index_size":      len(exec_index),
                    "total_edges":          total_edges,
                },
            }

        # Step 4: execution-aware scoring
        for n in nodes:
            n["risk_score"] = _score_node(
                edge_type=n["edge_type"],
                verified=n["verified"],
                in_execution_path=n["in_execution_path"],
                paths_count=n["paths_count"],
                depth=n["depth"],
            )
            n["impact_level"] = _impact_level(n["risk_score"])

        # Step 5: sort — execution-path nodes first, then risk_score, then verified
        nodes.sort(
            key=lambda n: (
                not n["in_execution_path"],
                -n["risk_score"],
                not n["verified"],
            )
        )

        logger.info(f"[IMPACT] IMPACTED COUNT: {len(nodes)}")

        # Step 6: bucket
        high, medium, low = self._bucket(nodes)
        logger.info(f"[IMPACT] HIGH: {len(high)}  MEDIUM: {len(medium)}  LOW: {len(low)}")

        # Step 7: blast-radius summary
        total_paths = len({pid for n in nodes for pid in n.get("path_ids", [])})
        critical_flows = self._critical_flow_names(nodes, exec_index)
        impact_summary = self._build_impact_summary(
            target_value, nodes, high, medium, total_paths, critical_flows
        )

        # Step 8: evidence, breakages, next_steps
        evidence = self._build_evidence(nodes)
        likely_breakages = self._likely_breakages(high, medium, target_value, critical_flows)
        next_steps = self._next_steps(high, medium, low, target_value, critical_flows)

        # Step 9: proactive hotspots + alerts + recommendations on impacted nodes
        hotspots = self._detect_hotspots_from_nodes(nodes, exec_index)
        alerts = self._build_alerts(nodes, hotspots, target_value, critical_flows)
        recommended_changes = self._build_recommendations(hotspots, target_value)

        # Step 10: priority engine — ranked action plan
        priority_actions = self._build_priority_actions(hotspots)
        fix_first = priority_actions[:3]

        # Step 11: graph structure
        graph = self._build_graph(nodes, target_value)

        return {
            "target":          target,
            "impact_summary":  impact_summary,
            "summary":         impact_summary,
            "total_impacted":  len(nodes),
            "high_impact":     high,
            "medium_impact":   medium,
            "low_impact":      low,
            "execution_impact": {
                "paths_affected":  total_paths,
                "critical_flows":  critical_flows,
                "execution_aware": True,
            },
            "hotspots":            hotspots,
            "alerts":              alerts,
            "recommended_changes": recommended_changes,
            "evidence":            evidence,
            "likely_breakages":    likely_breakages,
            "next_steps":          next_steps,
            "priority_actions":    priority_actions,
            "fix_first":           fix_first,
            "confidence":          confidence,
            "graph":               graph,
            "blast_radius":        blast_radius,
            "debug": {
                "seed_file_ids":        seed_file_ids,
                "seed_symbols":         seed_symbol_names,
                "depth_limit":          _MAX_DEPTH,
                "total_impacted":       len(nodes),
                "execution_paths_used": True,
                "exec_index_size":      len(exec_index),
                "total_edges":          total_edges,
            },
        }

    # Step 1: Resolve target

    def _resolve_target(
        self,
        repo_id: str,
        target_type: str,
        target_value: str,
    ) -> tuple[list[str], list[str]]:
        file_ids: list[str] = []
        symbol_names: list[str] = []

        # Phase 5: Robust Target Resolution
        # Normalize target_value (strip leading slashes, ./)
        target_value = target_value.lstrip("/")
        if target_value.startswith("./"):
            target_value = target_value[2:]
        
        # Handle file:function or file::function or module.function
        extracted_func = None
        if target_type == "file" and ":" in target_value:
            parts = target_value.split(":")
            target_value = parts[0]
            extracted_func = parts[-1]

        if target_type == "file":
            rows = self.db.execute(
                select(File.id, File.path).where(
                    File.repository_id == repo_id,
                    File.path.ilike(f"%{target_value}%"),
                )
            ).all()
            
            if rows:
                # Prioritize exact match or exact suffix match
                best_match = None
                for r in rows:
                    path = r[1]
                    if path == target_value or path.endswith(f"/{target_value}"):
                        if best_match is None or len(path) < len(best_match[1]):
                            best_match = r
                
                if best_match:
                    file_ids = [best_match[0]]
                else:
                    # Fallback to shortest match
                    rows.sort(key=lambda x: len(x[1]))
                    file_ids = [rows[0][0]]
                
                if extracted_func:
                    symbol_names = [extracted_func]

        elif target_type == "function":
            # Can also be Class.method
            func_name = target_value.split(".")[-1]
            rows = self.db.execute(
                select(Symbol.name, Symbol.file_id).where(
                    Symbol.repository_id == repo_id,
                    Symbol.name.ilike(f"%{func_name}%"),
                )
            ).all()
            if rows:
                # Prioritize exact match
                exact = [r for r in rows if r[0] == func_name]
                if exact:
                    rows = exact
                symbol_names = list({r[0] for r in rows})
                file_ids     = list({r[1] for r in rows if r[1]})

        elif target_type == "api":
            rows = self.db.execute(
                select(DependencyEdge.source_file_id, DependencyEdge.target_ref).where(
                    DependencyEdge.repository_id == repo_id,
                    DependencyEdge.edge_type == "api",
                    DependencyEdge.source_ref.ilike(f"%{target_value}%"),
                )
            ).all()
            if rows:
                file_ids     = list({r[0] for r in rows if r[0]})
                symbol_names = list({r[1] for r in rows if r[1]})

        return file_ids, symbol_names

    # Step 2: Reverse BFS

    def _reverse_bfs(
        self,
        repo_id: str,
        seed_file_ids: list[str],
        seed_symbol_names: list[str],
    ) -> list[dict]:
        """
        Traverse the dependency graph in reverse (inbound edges) up to _MAX_DEPTH.
        Returns raw node dicts without execution-path annotation.
        """
        all_file_rows = self.db.execute(
            select(File.id, File.path, File.is_test, File.file_kind, File.line_count).where(
                File.repository_id == repo_id
            )
        ).all()
        file_meta: dict[str, dict] = {
            r[0]: {"path": r[1], "is_test": r[2], "file_kind": r[3], "line_count": r[4]}
            for r in all_file_rows
        }

        all_edges = self.db.execute(
            select(
                DependencyEdge.source_file_id,
                DependencyEdge.target_file_id,
                DependencyEdge.source_ref,
                DependencyEdge.target_ref,
                DependencyEdge.edge_type,
                DependencyEdge.line_start,
                DependencyEdge.source_line,
                DependencyEdge.http_method,
                DependencyEdge.code_snippet,
                DependencyEdge.verified,
                DependencyEdge.basis,
            ).where(DependencyEdge.repository_id == repo_id)
        ).all()

        reverse_map: dict[str, list[tuple]] = {}
        for edge in all_edges:
            tgt = edge[1]
            if tgt:
                reverse_map.setdefault(tgt, []).append(edge)

        reverse_by_ref: dict[str, list[tuple]] = {}
        for edge in all_edges:
            tref = edge[3]
            if tref:
                key = tref.split(".")[-1]
                reverse_by_ref.setdefault(key, []).append(edge)

        visited: set[str] = set(seed_file_ids)
        queue: deque[tuple] = deque()

        for fid in seed_file_ids:
            queue.append((fid, None, 0))
        for sym in seed_symbol_names:
            queue.append((None, sym, 0))

        impacted: list[dict] = []

        while queue:
            current_file, current_sym, depth = queue.popleft()

            if depth >= _MAX_DEPTH:
                continue

            candidate_edges: list[tuple] = []
            if current_file and current_file in reverse_map:
                candidate_edges.extend(reverse_map[current_file])
            if current_sym:
                sym_key = current_sym.split(".")[-1]
                candidate_edges.extend(reverse_by_ref.get(sym_key, []))

            for edge in candidate_edges:
                (
                    src_file_id, tgt_file_id,
                    src_ref, tgt_ref,
                    edge_type,
                    line_start, source_line,
                    http_method, code_snippet,
                    verified, basis,
                ) = edge

                if not src_file_id:
                    continue

                node_key = f"{src_file_id}::{src_ref or ''}"
                if node_key in visited:
                    continue
                visited.add(node_key)

                meta = file_meta.get(src_file_id, {})
                file_path = meta.get("path", "unknown")
                reason = _reason_string(edge_type, src_ref, tgt_ref)

                node = {
                    "file":              file_path,
                    "file_id":           src_file_id,
                    "function":          src_ref,
                    "edge_type":         edge_type,
                    "line":              line_start or source_line,
                    "http_method":       http_method,
                    "code_snippet":      code_snippet,
                    "verified":          bool(verified),
                    "basis":             basis or "inferred_import",
                    "depth":             depth + 1,
                    "reason":            reason,
                    "is_test":           meta.get("is_test", False),
                    "file_kind":         meta.get("file_kind", "unknown"),
                    # placeholders filled by _annotate_execution
                    "in_execution_path": False,
                    "paths_count":       0,
                    "path_ids":          [],
                    "risk_score":        0.0,
                    "impact_level":      "low",
                }
                impacted.append(node)

                if src_file_id not in {n["file_id"] for n in impacted[:-1]}:
                    queue.append((src_file_id, src_ref, depth + 1))

        return impacted

    # Step 3: Execution-path annotation

    def _build_execution_index(self, repo_id: str) -> dict[str, dict]:
        """
        Build index: function_name -> {path_ids, path_names, files}.

        Queries all API-route entry points and traces their execution paths.
        Falls back to main() if no API routes exist.
        """
        exec_map = self._get_exec_map()
        index: dict[str, dict] = {}

        try:
            api_rows = self.db.execute(
                select(
                    DependencyEdge.source_ref,
                    DependencyEdge.target_ref,
                ).where(
                    DependencyEdge.repository_id == repo_id,
                    DependencyEdge.edge_type == "api",
                    DependencyEdge.target_ref.isnot(None),
                )
            ).all()

            entry_points: list[tuple[str, str]] = [
                (row[0] or "unknown_route", row[1]) for row in api_rows
            ]

            if not entry_points:
                entry_points = [("main_flow", "main")]

            for path_id, (route_name, handler) in enumerate(entry_points):
                try:
                    result = exec_map.get_execution_path(
                        repository_id=repo_id,
                        start_function=handler,
                        max_depth=12,
                    )
                    path_fns: list[str] = result.get("path", [])
                    path_files: list[str] = result.get("files", [])

                    for fn in path_fns:
                        if fn not in index:
                            index[fn] = {
                                "path_ids":   [],
                                "path_names": [],
                                "files":      path_files,
                            }
                        index[fn]["path_ids"].append(path_id)
                        index[fn]["path_names"].append(route_name)

                except Exception as e:
                    logger.debug(f"[IMPACT] exec path failed for {handler}: {e}")

        except Exception as e:
            logger.warning(f"[IMPACT] Could not build execution index: {e}")

        logger.info(f"[IMPACT] Execution index: {len(index)} functions across paths")
        return index

    def _annotate_execution(
        self,
        nodes: list[dict],
        exec_index: dict[str, dict],
    ) -> list[dict]:
        """
        For each node, check if its function or file appears in any execution path.
        Sets: in_execution_path, paths_count, path_ids.
        """
        for n in nodes:
            fn = n.get("function")
            matched = exec_index.get(fn) if fn else None

            if not matched:
                file_path = n.get("file", "")
                for fn_name, info in exec_index.items():
                    if file_path in info.get("files", []):
                        matched = info
                        break

            if matched:
                n["in_execution_path"] = True
                n["paths_count"]       = len(set(matched["path_ids"]))
                n["path_ids"]          = list(set(matched["path_ids"]))
            else:
                n["in_execution_path"] = False
                n["paths_count"]       = 0
                n["path_ids"]          = []

        return nodes

    # Step 4: Bucket

    def _bucket(
        self, nodes: list[dict]
    ) -> tuple[list[dict], list[dict], list[dict]]:
        high   = [n for n in nodes if n["impact_level"] == "high"]
        medium = [n for n in nodes if n["impact_level"] == "medium"]
        low    = [n for n in nodes if n["impact_level"] == "low"]
        return high, medium, low

    # Step 5: Blast-radius summary

    def _critical_flow_names(
        self,
        nodes: list[dict],
        exec_index: dict[str, dict],
    ) -> list[str]:
        names: set[str] = set()
        for n in nodes:
            if n["in_execution_path"]:
                fn = n.get("function")
                info = exec_index.get(fn) if fn else None
                if info:
                    names.update(info.get("path_names", []))
        return sorted(names)[:5]

    def _build_impact_summary(
        self,
        target_value: str,
        nodes: list[dict],
        high: list[dict],
        medium: list[dict],
        total_paths: int,
        critical_flows: list[str],
    ) -> str:
        total = len(nodes)
        exec_nodes = sum(1 for n in nodes if n["in_execution_path"])

        parts = [
            f"Changing '{target_value}' will impact {total} component"
            f"{'s' if total != 1 else ''}."
        ]

        if exec_nodes:
            parts.append(
                f"{exec_nodes} component{'s are' if exec_nodes != 1 else ' is'} "
                f"in live execution path{'s' if total_paths != 1 else ''}."
            )

        if total_paths:
            flow_str = (
                f" ({', '.join(critical_flows[:2])})" if critical_flows else ""
            )
            parts.append(
                f"Affects {total_paths} execution path{'s' if total_paths != 1 else ''}"
                f"{flow_str}."
            )

        if high:
            parts.append(
                f"High risk: {len(high)} critical component{'s' if len(high) != 1 else ''}."
            )

        return " ".join(parts)

    # Step 6: Evidence

    def _build_evidence(self, nodes: list[dict]) -> list[dict]:
        evidence = []
        seen: set[str] = set()

        for n in nodes:
            key = f"{n['file']}:{n['line']}:{n['function']}"
            if key in seen:
                continue
            seen.add(key)

            evidence.append({
                "file":              n["file"],
                "line":              n["line"],
                "function":          n["function"],
                "reason":            n["reason"],
                "verified":          n["verified"],
                "basis":             n["basis"],
                "edge_type":         n["edge_type"],
                "in_execution_path": n["in_execution_path"],
                "paths_count":       n["paths_count"],
            })

        return evidence

    # Step 7: Breakage predictions

    def _likely_breakages(
        self,
        high: list[dict],
        medium: list[dict],
        target_value: str,
        critical_flows: list[str],
    ) -> list[str]:
        breakages: list[str] = []

        api_nodes = [
            n for n in high + medium
            if n["edge_type"] in ("api", "route_to_service")
        ]
        if api_nodes:
            handlers = list({n["function"] for n in api_nodes if n.get("function")})[:3]
            handler_str = (
                ", ".join(f"{h}()" for h in handlers) if handlers else "unknown handler"
            )
            breakages.append(f"API endpoint(s) may fail: {handler_str}")

        exec_high = [n for n in high if n["in_execution_path"]]
        if exec_high:
            flow_str = (
                f" ({', '.join(critical_flows[:2])})" if critical_flows else ""
            )
            breakages.append(
                f"User request flow may break{flow_str} — "
                f"{len(exec_high)} runtime component{'s' if len(exec_high) != 1 else ''} affected"
            )

        call_high = [n for n in high if n["edge_type"] == "call"]
        if call_high:
            callers = list({n["function"] for n in call_high if n.get("function")})[:3]
            caller_str = (
                ", ".join(f"{c}()" for c in callers) if callers else "unknown caller"
            )
            breakages.append(f"Direct callers may break: {caller_str}")

        import_nodes = [
            n for n in high + medium
            if n["edge_type"] in ("import", "from_import")
        ]
        if import_nodes:
            files = list({n["file"] for n in import_nodes})[:3]
            breakages.append(
                "Import-dependent files may fail to load: " + ", ".join(files)
            )

        if not breakages:
            breakages.append(
                f"No high-confidence breakages predicted — "
                f"graph coverage may be limited for '{target_value}'"
            )

        return breakages

    # Step 8: Next steps

    def _next_steps(
        self,
        high: list[dict],
        medium: list[dict],
        low: list[dict],
        target_value: str,
        critical_flows: list[str],
    ) -> list[str]:
        steps: list[str] = []

        if high:
            top = high[0]
            line_ref = f":{top['line']}" if top.get("line") else ""
            fn_ref   = f" — {top['function']}()" if top.get("function") else ""
            steps.append(f"Review HIGH impact: {top['file']}{line_ref}{fn_ref}")
            steps.append(f"Add or update tests before modifying '{target_value}'")

        exec_high = [n for n in high if n["in_execution_path"]]
        if exec_high:
            flow_str = (
                f" ({', '.join(critical_flows[:2])})" if critical_flows else ""
            )
            steps.append(
                f"Trace execution path{flow_str} — "
                f"{len(exec_high)} runtime node{'s' if len(exec_high) != 1 else ''} at risk"
            )

        if any(n["edge_type"] in ("api", "route_to_service") for n in high + medium):
            steps.append("Run API integration tests — route handlers are affected")

        if medium:
            steps.append(
                f"Check {len(medium)} medium-impact component"
                f"{'s' if len(medium) != 1 else ''} for indirect breakage"
            )

        if not high and not medium:
            steps.append(f"Low-risk change — verify {len(low)} indirect dependent(s)")

        steps.append(
            f"Rebuild graph after modifying '{target_value}' to refresh impact data"
        )

        return steps[:6]

    # Step 9: Graph structure

    def _build_graph(self, nodes: list[dict], target_value: str) -> dict:
        graph_nodes: list[dict] = [
            {
                "id":           "target",
                "label":        target_value,
                "type":         "target",
                "impact_level": "target",
            }
        ]
        graph_edges: list[dict] = []
        seen_ids: set[str] = {"target"}

        for n in nodes:
            node_id = f"{n['file_id']}::{n['function'] or ''}"
            if node_id in seen_ids:
                continue
            seen_ids.add(node_id)

            label = n["function"] or n["file"].split("/")[-1]
            graph_nodes.append({
                "id":                node_id,
                "label":             label,
                "file":              n["file"],
                "line":              n["line"],
                "type":              n["edge_type"],
                "impact_level":      n["impact_level"],
                "risk_score":        n["risk_score"],
                "verified":          n["verified"],
                "in_execution_path": n["in_execution_path"],
                "paths_count":       n["paths_count"],
            })

            graph_edges.append({
                "source":            node_id,
                "target":            "target",
                "type":              n["edge_type"],
                "verified":          n["verified"],
                "depth":             n["depth"],
                "in_execution_path": n["in_execution_path"],
            })

        overall_level = nodes[0]["impact_level"] if nodes else "low"
        return {
            "nodes":        graph_nodes,
            "edges":        graph_edges,
            "impact_level": overall_level,
        }

    # ── Priority Engine ───────────────────────────────────────────────────────

    def _compute_priority_score(
        self,
        risk_score: float,
        in_execution_path: bool,
        fan_in: int,
        api_exposed: bool,
        whatif_boost: float = 0.0,
    ) -> float:
        """
        Compute priority score (0–10) from four independent signals.

        Formula:
            priority = (risk_score   * 0.50)
                     + (exec_weight  * 0.20)   # 10 if in exec path, else 0
                     + (fanin_weight * 0.20)   # normalised fan-in (0–10)
                     + (api_weight   * 0.10)   # 10 if API-exposed, else 0
                     + whatif_boost            # extra weight from what-if sim

        All inputs normalised to 0–10 before weighting.
        """
        exec_weight  = 10.0 if in_execution_path else 0.0
        fanin_weight = _clamp(fan_in * 1.0)          # 1 pt per dependent, cap 10
        api_weight   = 10.0 if api_exposed else 0.0

        raw = (
            risk_score   * 0.50
            + exec_weight  * 0.20
            + fanin_weight * 0.20
            + api_weight   * 0.10
            + whatif_boost
        )
        return round(_clamp(raw), 2)

    @staticmethod
    def _estimate_effort(symbol_count: int) -> str:
        """
        Estimate time-to-fix effort from symbol count.

        < 5  symbols → low   (quick fix)
        5–15 symbols → medium
        > 15 symbols → high  (significant refactor)
        """
        if symbol_count < 5:
            return "low"
        if symbol_count <= 15:
            return "medium"
        return "high"

    @staticmethod
    def _impact_vs_effort(impact_level: str, effort: str) -> str:
        """
        Classify the impact-vs-effort quadrant.

        HIGH impact + LOW effort   → fix_immediately  🔥
        HIGH impact + HIGH effort  → plan_carefully   ⚠️
        LOW  impact + LOW effort   → optional         ✅
        LOW  impact + HIGH effort  → ignore           ⏭
        """
        high_impact = impact_level in ("high", "critical")
        low_effort  = effort == "low"

        if high_impact and low_effort:
            return "fix_immediately"
        if high_impact and not low_effort:
            return "plan_carefully"
        if not high_impact and low_effort:
            return "optional"
        return "ignore"

    @staticmethod
    def _priority_recommendation(
        hotspot: dict,
        impact_vs_effort: str,
        priority_score: float,
    ) -> str:
        """Build a one-line developer recommendation for a hotspot."""
        fname = hotspot.get("file", "").split("/")[-1]
        fn    = hotspot.get("function")
        fn_str = f" — {fn}()" if fn else ""

        if impact_vs_effort == "fix_immediately":
            return (
                f"Fix immediately: {fname}{fn_str} — "
                f"high risk, low effort, critical path"
            )
        if impact_vs_effort == "plan_carefully":
            return (
                f"Plan carefully: {fname}{fn_str} — "
                f"high risk but significant effort required"
            )
        if impact_vs_effort == "optional":
            return f"Optional: {fname}{fn_str} — low risk, easy to address"
        return f"Defer: {fname}{fn_str} — low impact, high effort"

    def _build_priority_actions(
        self,
        hotspots: list[dict],
        whatif_affected: set[str] | None = None,
    ) -> list[dict]:
        """
        Convert hotspots into a ranked, line-level priority action plan.

        Each action is enriched with:
          - location:         exact file + function + line
          - code_context:     decorator + signature + first body lines
          - fix_suggestions:  signal-driven, specific to this node
          - safe_change_plan: ordered steps for safe modification
          - why_this_matters: human-readable impact explanation

        Args:
            hotspots:        List of hotspot dicts.
            whatif_affected: Optional set of file paths boosted by a what-if
                             simulation — these get +1.5 priority boost.

        Returns:
            List of priority_action dicts, sorted by priority_score descending.
        """
        whatif_affected = whatif_affected or set()
        actions: list[dict] = []

        for h in hotspots:
            file_path    = h.get("file", "")
            risk         = float(h.get("risk", 0.0))
            in_exec      = bool(h.get("in_execution_path", False))
            fan_in       = int(h.get("fan_in", 0))
            api_exposed  = bool(h.get("api_exposed", False))
            sym_count    = int(h.get("symbol_count", 0))
            has_test     = bool(h.get("has_test", True))
            risk_level   = h.get("risk_level", _impact_level(risk))

            whatif_boost = 1.5 if file_path in whatif_affected else 0.0

            priority = self._compute_priority_score(
                risk_score=risk,
                in_execution_path=in_exec,
                fan_in=fan_in,
                api_exposed=api_exposed,
                whatif_boost=whatif_boost,
            )

            effort         = self._estimate_effort(sym_count)
            ive            = self._impact_vs_effort(risk_level, effort)
            recommendation = self._priority_recommendation(h, ive, priority)

            # Build reason string
            reason_parts: list[str] = []
            if in_exec:
                paths_count = h.get("paths_count", h.get("path_count", 0))
                reason_parts.append(
                    f"Used in {paths_count} execution path{'s' if paths_count != 1 else ''}"
                )
            if api_exposed:
                reason_parts.append("API-exposed")
            if fan_in >= 2:
                reason_parts.append(f"{fan_in} dependents")
            if not has_test:
                reason_parts.append("no test coverage")
            if whatif_boost:
                reason_parts.append("affected by what-if simulation")
            reason = "; ".join(reason_parts) if reason_parts else h.get("reason", "")

            action = {
                "target":            file_path,
                "function":          h.get("function"),
                "line":              h.get("line"),
                "priority":          priority,
                "impact":            risk_level,
                "effort":            effort,
                "impact_vs_effort":  ive,
                "recommendation":    recommendation,
                "reason":            reason,
                "risk_score":        risk,
                "in_execution_path": in_exec,
                "api_exposed":       api_exposed,
                "fan_in":            fan_in,
                "has_test":          has_test,
                "whatif_boosted":    bool(whatif_boost),
            }

            # ── Line-level enrichment ─────────────────────────────────────
            action = self._enrich_priority_action(action, h)

            actions.append(action)

        # Sort: fix_immediately first, then by priority_score descending
        _order = {"fix_immediately": 0, "plan_carefully": 1, "optional": 2, "ignore": 3}
        actions.sort(
            key=lambda a: (_order.get(a["impact_vs_effort"], 9), -a["priority"])
        )
        return actions

    # ── Line-level enrichment ─────────────────────────────────────────────────

    def _enrich_priority_action(self, action: dict, hotspot: dict) -> dict:
        """
        Upgrade a priority_action dict with line-level guidance.

        Adds:
          location         — {file, function, line_start, line_end}
          code_context     — decorator + signature + first body lines
          fix_suggestions  — signal-driven, specific to this node
          safe_change_plan — ordered steps for safe modification
          why_this_matters — human-readable impact explanation
        """
        file_path   = action.get("target", "")
        function    = action.get("function")
        line        = action.get("line")
        in_exec     = action.get("in_execution_path", False)
        api_exposed = action.get("api_exposed", False)
        fan_in      = action.get("fan_in", 0)
        has_test    = action.get("has_test", True)
        paths_count = hotspot.get("paths_count", hotspot.get("path_count", 0))
        risk_level  = action.get("impact", "low")
        ive         = action.get("impact_vs_effort", "optional")

        # ── Location ──────────────────────────────────────────────────────
        location = self._resolve_location(file_path, function, line, hotspot)
        action["location"] = location

        # ── Code context ──────────────────────────────────────────────────
        action["code_context"] = self._extract_code_context(
            file_path=file_path,
            function=function,
            line_start=location.get("line_start"),
            hotspot=hotspot,
        )

        # ── Fix suggestions ───────────────────────────────────────────────
        action["fix_suggestions"] = self._build_fix_suggestions(
            file_path=file_path,
            function=function,
            in_exec=in_exec,
            api_exposed=api_exposed,
            fan_in=fan_in,
            has_test=has_test,
            risk_level=risk_level,
            hotspot=hotspot,
        )

        # ── Safe change plan ──────────────────────────────────────────────
        action["safe_change_plan"] = self._build_safe_change_plan(
            file_path=file_path,
            function=function,
            in_exec=in_exec,
            api_exposed=api_exposed,
            has_test=has_test,
            ive=ive,
            paths_count=paths_count,
        )

        # ── Why this matters ──────────────────────────────────────────────
        action["why_this_matters"] = self._build_why_this_matters(
            file_path=file_path,
            function=function,
            in_exec=in_exec,
            api_exposed=api_exposed,
            fan_in=fan_in,
            has_test=has_test,
            paths_count=paths_count,
            risk_level=risk_level,
        )

        return action

    def _resolve_location(
        self,
        file_path: str,
        function: str | None,
        line: int | None,
        hotspot: dict,
    ) -> dict:
        """
        Resolve the most precise location available for this hotspot.

        Priority:
        1. Symbol table (exact line_start / line_end from DB)
        2. DependencyEdge evidence fields (line_start, decorator_line)
        3. Hotspot dict fields
        4. Fallback to file-level only
        """
        location: dict = {
            "file":       file_path,
            "function":   function,
            "line_start": line,
            "line_end":   None,
        }

        # Try symbol table first — most accurate
        if function:
            try:
                sym = self.db.execute(
                    select(
                        Symbol.start_line,
                        Symbol.end_line,
                        Symbol.signature,
                    ).join(File, File.id == Symbol.file_id)
                    .where(
                        Symbol.name == function,
                        File.path.like(f"%{file_path}%"),
                    )
                    .limit(1)
                ).first()

                if sym:
                    location["line_start"] = sym[0] or line
                    location["line_end"]   = sym[1]
                    location["signature"]  = sym[2]
            except Exception:
                pass

        # Fill from hotspot dict if still missing
        if not location["line_start"]:
            location["line_start"] = (
                hotspot.get("line")
                or hotspot.get("line_start")
            )
        if not location["line_end"]:
            location["line_end"] = hotspot.get("line_end")

        return location

    def _extract_code_context(
        self,
        file_path: str,
        function: str | None,
        line_start: int | None,
        hotspot: dict,
    ) -> str:
        """
        Extract a short code snippet for the target location.

        Sources (in priority order):
        1. code_snippet stored on the DependencyEdge (already extracted by AST)
        2. File.content sliced at line_start (live DB content)
        3. Synthetic placeholder from signature
        """
        # Source 1: pre-extracted snippet from graph edge
        snippet = hotspot.get("code_snippet") or hotspot.get("code_context")
        if snippet and snippet.strip():
            return snippet.strip()

        # Source 2: slice from File.content
        if line_start:
            try:
                file_row = self.db.execute(
                    select(File.content).where(File.path.like(f"%{file_path}%"))
                    .limit(1)
                ).first()

                if file_row and file_row[0]:
                    lines = file_row[0].splitlines()
                    # 0-indexed; grab decorator line (if any) + signature + 3 body lines
                    start = max(0, line_start - 2)   # one line before for decorator
                    end   = min(len(lines), line_start + 4)
                    excerpt = "\n".join(lines[start:end])
                    if excerpt.strip():
                        return excerpt.strip()
            except Exception:
                pass

        # Source 3: synthetic from signature
        sig = hotspot.get("signature") or (f"def {function}(...)" if function else None)
        if sig:
            return sig

        return f"# {file_path}" + (f" — {function}()" if function else "")

    def _build_fix_suggestions(
        self,
        file_path: str,
        function: str | None,
        in_exec: bool,
        api_exposed: bool,
        fan_in: int,
        has_test: bool,
        risk_level: str,
        hotspot: dict,
    ) -> list[str]:
        """
        Build signal-driven, specific fix suggestions.

        Each suggestion is tied to a concrete signal — no generic advice.
        """
        suggestions: list[str] = []
        fname = file_path.split("/")[-1]
        fn_str = f"{function}()" if function else fname

        # No test coverage → highest priority suggestion
        if not has_test:
            suggestions.append(
                f"Add unit tests for {fn_str} before any modification — "
                f"no test file detected for {fname}"
            )

        # API handler → input validation
        if api_exposed:
            suggestions.append(
                f"Validate all input schemas for the API endpoint in {fn_str} — "
                f"invalid input will propagate to all callers"
            )

        # High fan-in → refactoring risk
        if fan_in >= 5:
            suggestions.append(
                f"Consider extracting a stable interface from {fn_str} — "
                f"{fan_in} files depend on it; changes break all of them"
            )
        elif fan_in >= 2:
            suggestions.append(
                f"Review the {fan_in} files that import {fname} before modifying"
            )

        # In execution path → integration test
        if in_exec:
            paths_count = hotspot.get("paths_count", hotspot.get("path_count", 0))
            suggestions.append(
                f"Run integration tests covering the execution path"
                f"{'s' if paths_count != 1 else ''} that include {fn_str}"
            )

        # Inferred edges → verify graph
        if not hotspot.get("verified", True):
            suggestions.append(
                f"Rebuild the dependency graph — edges for {fn_str} are inferred, "
                f"not AST-verified; actual callers may differ"
            )

        # High risk + no test → critical warning
        if risk_level == "high" and not has_test:
            suggestions.append(
                f"CRITICAL: {fn_str} is high-risk and untested — "
                f"do not modify without test coverage"
            )

        return suggestions[:5]  # cap at 5 specific suggestions

    def _build_safe_change_plan(
        self,
        file_path: str,
        function: str | None,
        in_exec: bool,
        api_exposed: bool,
        has_test: bool,
        ive: str,
        paths_count: int,
    ) -> list[str]:
        """
        Build an ordered, step-by-step safe change plan.

        Steps are derived from the node's signals — not generic boilerplate.
        """
        fname  = file_path.split("/")[-1]
        fn_str = f"{function}()" if function else fname
        steps: list[str] = []
        step = 1

        # Step 1: always understand before touching
        steps.append(
            f"Step {step}: Read {fn_str} and map all callers "
            f"(check dependency graph for {fname})"
        )
        step += 1

        # Step 2: test coverage gate
        if not has_test:
            steps.append(
                f"Step {step}: Write tests for {fn_str} covering "
                f"normal, edge, and error cases"
            )
            step += 1
        else:
            steps.append(
                f"Step {step}: Run existing tests for {fname} to establish baseline"
            )
            step += 1

        # Step 3: make the change
        steps.append(
            f"Step {step}: Apply the change to {fn_str} in isolation — "
            f"keep the diff minimal"
        )
        step += 1

        # Step 4: execution-path verification
        if in_exec:
            steps.append(
                f"Step {step}: Run execution-path tests "
                f"({paths_count} path{'s' if paths_count != 1 else ''} affected)"
            )
            step += 1

        # Step 5: API smoke test
        if api_exposed:
            steps.append(
                f"Step {step}: Run API integration tests for the endpoint "
                f"handled by {fn_str}"
            )
            step += 1

        # Step 6: final verification
        steps.append(
            f"Step {step}: Rebuild the dependency graph and re-run impact simulation "
            f"to confirm blast radius is reduced"
        )

        return steps[:6]  # cap at 6 steps

    def _build_why_this_matters(
        self,
        file_path: str,
        function: str | None,
        in_exec: bool,
        api_exposed: bool,
        fan_in: int,
        has_test: bool,
        paths_count: int,
        risk_level: str,
    ) -> str:
        """
        Build a human-readable explanation of why this node is high priority.

        Written for a developer who needs to understand the risk quickly.
        No generic text — every sentence is tied to a real signal.
        """
        fname  = file_path.split("/")[-1]
        fn_str = f"{function}()" if function else fname
        parts: list[str] = []

        # Core identity
        if api_exposed and in_exec:
            parts.append(
                f"{fn_str} is an API handler that sits inside "
                f"{paths_count} live execution path{'s' if paths_count != 1 else ''}."
            )
        elif api_exposed:
            parts.append(
                f"{fn_str} is an API handler — changes here are immediately "
                f"visible to external callers."
            )
        elif in_exec:
            parts.append(
                f"{fn_str} is part of {paths_count} live execution "
                f"path{'s' if paths_count != 1 else ''} — it runs on every request that touches it."
            )
        else:
            parts.append(f"{fn_str} is a shared component in {fname}.")

        # Fan-in impact
        if fan_in >= 5:
            parts.append(
                f"It has {fan_in} direct dependents — a breaking change here "
                f"cascades to all of them simultaneously."
            )
        elif fan_in >= 2:
            parts.append(
                f"{fan_in} other files depend on it; changes must be backward-compatible."
            )

        # Test coverage
        if not has_test:
            parts.append(
                f"There is no test file for {fname}, so regressions will not be "
                f"caught automatically."
            )

        # Risk summary
        if risk_level == "high":
            parts.append(
                f"Overall risk is HIGH — this is one of the most dangerous "
                f"components to modify without preparation."
            )

        return " ".join(parts)

    def _run_hotspot_scan(self, repo_id: str, top_n: int) -> dict:
        """
        Scan ALL files in the repo and rank by risk without a user query.

        Hotspot score per file (0–10):
          +4  file is in ≥1 execution path
          +2  file contains API route handlers
          +2  file has high inbound dependency fan-in (≥5 dependents)
          +1  file has no test file counterpart (untested proxy)
          +1  file has high symbol count (complexity proxy)
        """
        from sqlalchemy import func as _sqlfunc

        exec_index = self._build_execution_index(repo_id)

        # Files in execution paths
        exec_files: set[str] = set()
        for info in exec_index.values():
            exec_files.update(info.get("files", []))

        # API-handler files
        api_rows = self.db.execute(
            select(DependencyEdge.source_file_id).where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.edge_type == "api",
                DependencyEdge.source_file_id.isnot(None),
            )
        ).all()
        api_file_ids: set[str] = {r[0] for r in api_rows}

        # Inbound fan-in per file
        fanin_rows = self.db.execute(
            select(
                DependencyEdge.target_file_id,
                _sqlfunc.count(DependencyEdge.id).label("cnt"),
            ).where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.target_file_id.isnot(None),
            ).group_by(DependencyEdge.target_file_id)
        ).all()
        fanin: dict[str, int] = {r[0]: r[1] for r in fanin_rows}

        # Symbol count per file
        sym_rows = self.db.execute(
            select(
                Symbol.file_id,
                _sqlfunc.count(Symbol.id).label("cnt"),
            ).where(Symbol.repository_id == repo_id)
            .group_by(Symbol.file_id)
        ).all()
        sym_count: dict[str, int] = {r[0]: r[1] for r in sym_rows}

        # All files
        all_files = self.db.execute(
            select(File.id, File.path, File.is_test, File.file_kind).where(
                File.repository_id == repo_id,
                File.is_test == False,  # noqa: E712 — skip test files themselves
                File.is_doc == False,
                File.is_vendor == False,
            )
        ).all()

        # Test-file paths for coverage proxy
        test_paths = {
            r[1] for r in self.db.execute(
                select(File.path).where(
                    File.repository_id == repo_id,
                    File.is_test == True,  # noqa: E712
                )
            ).all()
        }

        hotspots: list[dict] = []

        for file_id, file_path, is_test, file_kind in all_files:
            score = 0.0
            reasons: list[str] = []

            # Execution-path membership
            in_exec = file_path in exec_files
            if in_exec:
                # Count how many distinct paths touch this file
                path_count = sum(
                    1 for info in exec_index.values()
                    if file_path in info.get("files", [])
                )
                score += 4.0
                reasons.append(
                    f"Used in {path_count} execution path{'s' if path_count != 1 else ''}"
                )

            # API exposure
            if file_id in api_file_ids:
                score += 2.0
                reasons.append("Contains API route handlers")

            # High fan-in
            fi = fanin.get(file_id, 0)
            if fi >= 5:
                score += 2.0
                reasons.append(f"High dependency fan-in ({fi} dependents)")
            elif fi >= 2:
                score += 1.0
                reasons.append(f"Moderate dependency fan-in ({fi} dependents)")

            # Untested proxy
            base_name = file_path.split("/")[-1].replace(".py", "").replace(".ts", "").replace(".js", "")
            has_test = any(base_name in tp for tp in test_paths)
            if not has_test and file_kind not in ("test", "doc", "config"):
                score += 1.0
                reasons.append("No test file detected")

            # Complexity proxy
            sc = sym_count.get(file_id, 0)
            if sc >= 10:
                score += 1.0
                reasons.append(f"High symbol count ({sc} symbols)")

            score = round(_clamp(score), 2)

            if score >= 3.0:  # only surface meaningful hotspots
                hotspots.append({
                    "file":              file_path,
                    "file_id":           file_id,
                    "risk":              score,
                    "risk_level":        _impact_level(score),
                    "in_execution_path": in_exec,
                    "api_exposed":       file_id in api_file_ids,
                    "fan_in":            fi,
                    "has_test":          has_test,
                    "symbol_count":      sc,
                    "reason":            "; ".join(reasons) if reasons else "Moderate risk",
                })

        # Sort: execution-path first, then risk score
        hotspots.sort(key=lambda h: (not h["in_execution_path"], -h["risk"]))
        hotspots = hotspots[:top_n]

        logger.info(f"[IMPACT] HOTSPOTS: {len(hotspots)}")

        alerts = self._build_alerts_from_hotspots(hotspots)
        recommended_changes = self._build_recommendations_from_hotspots(hotspots)
        priority_actions = self._build_priority_actions(hotspots)
        fix_first = priority_actions[:3]
        confidence = self._compute_confidence(
            nodes=[],
            exec_index=exec_index,
            total_edges=sum(fanin.values()),
        )

        return {
            "hotspots":            hotspots,
            "alerts":              alerts,
            "recommended_changes": recommended_changes,
            "priority_actions":    priority_actions,
            "fix_first":           fix_first,
            "confidence":          confidence,
            "debug": {
                "total_files_scanned": len(all_files),
                "exec_index_size":     len(exec_index),
                "exec_files":          len(exec_files),
                "api_files":           len(api_file_ids),
            },
        }

    def _run_what_if(self, repo_id: str, simulations: list[str]) -> dict:
        """
        Simulate multiple simultaneous changes and merge their impact.

        Each entry in `simulations` is treated as a file/function value.
        The system auto-detects type (file if contains '/', else function).
        """
        per_target: list[dict] = []
        all_breakages: list[str] = []
        all_high_nodes: list[dict] = []
        exec_index = self._build_execution_index(repo_id)

        for sim_value in simulations:
            sim_value = sim_value.strip()
            # Strip common action prefixes: "remove X", "modify X", "delete X"
            for prefix in ("remove ", "modify ", "delete ", "change ", "update "):
                if sim_value.lower().startswith(prefix):
                    sim_value = sim_value[len(prefix):]
                    break

            # Auto-detect type
            target_type = "file" if ("/" in sim_value or "." in sim_value) else "function"
            target = {"type": target_type, "value": sim_value}

            result = self._run(repo_id, target)
            per_target.append({
                "target":          target,
                "total_impacted":  result.get("total_impacted", 0),
                "high_impact":     result.get("high_impact", []),
                "likely_breakages": result.get("likely_breakages", []),
                "confidence":      result.get("confidence", 0.0),
            })
            all_breakages.extend(result.get("likely_breakages", []))
            all_high_nodes.extend(result.get("high_impact", []))

        # Deduplicate breakages
        merged_breakages = list(dict.fromkeys(all_breakages))

        # Build predicted_impact narrative
        predicted_impact = self._build_predicted_impact(
            per_target, all_high_nodes, exec_index
        )

        # Overall confidence = min of individual confidences
        confidences = [t["confidence"] for t in per_target if t["confidence"] > 0]
        overall_confidence = round(min(confidences), 2) if confidences else 0.0

        # Priority engine — collect all affected files as what-if boost set
        whatif_affected: set[str] = {
            n["file"] for n in all_high_nodes if n.get("file")
        }
        # Build hotspots from all high-impact nodes for priority ranking
        all_hotspots = self._detect_hotspots_from_nodes(all_high_nodes, exec_index)
        priority_actions = self._build_priority_actions(all_hotspots, whatif_affected)
        fix_first = priority_actions[:3]

        return {
            "simulations":      simulations,
            "predicted_impact": predicted_impact,
            "per_target":       per_target,
            "merged_breakages": merged_breakages,
            "priority_actions": priority_actions,
            "fix_first":        fix_first,
            "confidence":       overall_confidence,
        }

    def _build_predicted_impact(
        self,
        per_target: list[dict],
        all_high_nodes: list[dict],
        exec_index: dict[str, dict],
    ) -> list[str]:
        """Build a narrative list of predicted impacts from combined simulation."""
        impacts: list[str] = []

        # API failures
        api_nodes = [n for n in all_high_nodes if n.get("edge_type") in ("api", "route_to_service")]
        if api_nodes:
            handlers = list({n["function"] for n in api_nodes if n.get("function")})[:3]
            impacts.append(
                "API endpoint(s) will likely fail: "
                + ", ".join(f"{h}()" for h in handlers)
            )

        # Execution-path breaks
        exec_nodes = [n for n in all_high_nodes if n.get("in_execution_path")]
        if exec_nodes:
            flow_names: set[str] = set()
            for n in exec_nodes:
                fn = n.get("function")
                info = exec_index.get(fn) if fn else None
                if info:
                    flow_names.update(info.get("path_names", []))
            if flow_names:
                impacts.append(
                    "User request flow will break: "
                    + ", ".join(sorted(flow_names)[:3])
                )
            else:
                impacts.append(
                    f"Runtime execution paths affected ({len(exec_nodes)} components)"
                )

        # Direct callers
        call_nodes = [n for n in all_high_nodes if n.get("edge_type") == "call"]
        if call_nodes:
            callers = list({n["function"] for n in call_nodes if n.get("function")})[:3]
            impacts.append(
                "Direct callers will break: "
                + ", ".join(f"{c}()" for c in callers)
            )

        # Summary
        total_impacted = sum(t["total_impacted"] for t in per_target)
        if total_impacted:
            impacts.append(
                f"Combined: {total_impacted} component{'s' if total_impacted != 1 else ''} "
                f"affected across {len(per_target)} change{'s' if len(per_target) != 1 else ''}"
            )

        if not impacts:
            impacts.append(
                "No high-confidence breakages predicted — "
                "graph coverage may be limited for these targets"
            )

        return impacts

    # Proactive helpers (used by both simulate and hotspot_scan)

    def _detect_hotspots_from_nodes(
        self,
        nodes: list[dict],
        exec_index: dict[str, dict],
    ) -> list[dict]:
        """
        Identify the highest-risk nodes within the impacted set.
        Returns top-5 hotspots with structured reason strings.
        """
        # Group by file, take max risk_score per file
        file_best: dict[str, dict] = {}
        for n in nodes:
            fp = n["file"]
            if fp not in file_best or n["risk_score"] > file_best[fp]["risk_score"]:
                file_best[fp] = n

        hotspots: list[dict] = []
        for fp, n in file_best.items():
            reasons: list[str] = []
            if n["in_execution_path"]:
                reasons.append(
                    f"Used in {n['paths_count']} execution path{'s' if n['paths_count'] != 1 else ''}"
                )
            if n["edge_type"] in ("api", "route_to_service"):
                reasons.append("API route handler")
            if n["edge_type"] == "call":
                reasons.append("Direct call dependency")
            if not n["verified"]:
                reasons.append("Edge inferred (not AST-verified)")

            hotspots.append({
                "file":              fp,
                "function":          n.get("function"),
                "line":              n.get("line"),
                "risk":              n["risk_score"],
                "risk_level":        n["impact_level"],
                "in_execution_path": n["in_execution_path"],
                "paths_count":       n["paths_count"],
                "reason":            "; ".join(reasons) if reasons else n["reason"],
            })

        hotspots.sort(key=lambda h: (not h["in_execution_path"], -h["risk"]))
        return hotspots[:5]

    def _build_alerts(
        self,
        nodes: list[dict],
        hotspots: list[dict],
        target_value: str,
        critical_flows: list[str],
    ) -> list[str]:
        """Generate proactive alert strings from impacted nodes."""
        alerts: list[str] = []

        # Coupling alert
        high_fanin = [n for n in nodes if n.get("paths_count", 0) >= 2]
        if high_fanin:
            files = list({n["file"].split("/")[-1] for n in high_fanin})[:2]
            alerts.append(
                f"'{target_value}' is highly coupled — "
                f"changes ripple into {', '.join(files)} and more"
            )

        # Untested critical path
        exec_nodes = [n for n in nodes if n["in_execution_path"]]
        if exec_nodes and critical_flows:
            alerts.append(
                f"'{target_value}' is part of {len(critical_flows)} critical flow"
                f"{'s' if len(critical_flows) != 1 else ''}: "
                + ", ".join(critical_flows[:2])
            )

        # API exposure
        api_nodes = [n for n in nodes if n["edge_type"] in ("api", "route_to_service")]
        if api_nodes:
            handlers = list({n["function"] for n in api_nodes if n.get("function")})[:2]
            alerts.append(
                "API handler"
                + ("s" if len(handlers) != 1 else "")
                + " affected: "
                + ", ".join(f"{h}()" for h in handlers)
            )

        # Inferred edges warning
        inferred = [n for n in nodes if not n["verified"]]
        if len(inferred) > len(nodes) // 2 and nodes:
            pct = round(100 * len(inferred) / len(nodes))
            alerts.append(
                f"{pct}% of dependency edges are inferred (not AST-verified) — "
                "rebuild graph for higher confidence"
            )

        return alerts[:5]

    def _build_alerts_from_hotspots(self, hotspots: list[dict]) -> list[str]:
        """Generate proactive alerts from a hotspot scan result."""
        alerts: list[str] = []
        for h in hotspots[:3]:
            fname = h["file"].split("/")[-1]
            alerts.append(
                f"{fname} is high-risk: {h['reason']}"
            )
        return alerts

    def _build_recommendations(
        self,
        hotspots: list[dict],
        target_value: str,
    ) -> list[dict]:
        """Build recommended_changes for the top hotspots."""
        recs: list[dict] = []

        for h in hotspots[:5]:
            actions: list[str] = []

            if h["in_execution_path"]:
                actions.append("add integration tests covering execution paths")
            if h.get("risk_level") == "high":
                actions.append("review before any modification")
            if not h.get("verified", True):
                actions.append("rebuild graph to verify dependency edges")

            action_str = "; ".join(actions) if actions else "review carefully before modifying"

            recs.append({
                "target": h["file"],
                "function": h.get("function"),
                "action": action_str,
                "reason": h["reason"],
                "risk": h["risk"],
            })

        # Always add a recommendation for the target itself
        recs.append({
            "target": target_value,
            "function": None,
            "action": "add tests before modification",
            "reason": "target of this change simulation",
            "risk": None,
        })

        return recs

    def _build_recommendations_from_hotspots(self, hotspots: list[dict]) -> list[dict]:
        """Build recommended_changes from a hotspot scan (no specific target)."""
        recs: list[dict] = []
        for h in hotspots[:5]:
            actions: list[str] = []
            if h["in_execution_path"]:
                actions.append("add integration tests covering execution paths")
            if not h.get("has_test", True):
                actions.append("create a test file")
            if h.get("api_exposed"):
                actions.append("run API integration tests before modifying")
            action_str = "; ".join(actions) if actions else "review carefully before modifying"
            recs.append({
                "target":   h["file"],
                "function": None,
                "action":   action_str,
                "reason":   h["reason"],
                "risk":     h["risk"],
            })
        return recs

    def _compute_confidence(
        self,
        nodes: list[dict],
        exec_index: dict[str, dict],
        total_edges: int,
    ) -> float:
        """
        Compute honest confidence score based on data quality.

        Factors:
          - Execution-path coverage: more paths traced = higher confidence
          - Graph completeness: more edges = better coverage
          - Inference ratio: more inferred edges = lower confidence

        Returns a float in [0.0, 1.0]. Never returns a fixed value.
        """
        score = 0.0

        # Factor 1: execution-path coverage (0–0.4)
        path_count = len({
            pid
            for info in exec_index.values()
            for pid in info.get("path_ids", [])
        })
        if path_count >= 5:
            score += 0.40
        elif path_count >= 2:
            score += 0.25
        elif path_count >= 1:
            score += 0.15

        # Factor 2: graph completeness (0–0.35)
        if total_edges >= 500:
            score += 0.35
        elif total_edges >= 200:
            score += 0.28
        elif total_edges >= 50:
            score += 0.20
        elif total_edges >= 10:
            score += 0.10

        # Factor 3: inference ratio (0–0.25)
        # More verified edges = higher confidence
        if nodes:
            verified_count = sum(1 for n in nodes if n.get("verified", False))
            verified_ratio = verified_count / len(nodes)
            score += verified_ratio * 0.25
        else:
            # No nodes to check — give partial credit if graph exists
            score += 0.10 if total_edges > 0 else 0.0

        return round(min(score, 1.0), 2)

    # Helpers

    def _empty_response(self, target: dict, warning: str = "") -> dict:
        target_val = target.get("value", "unknown")
        return {
            "target":          target,
            "status":          "TARGET_NOT_FOUND",
            "impact_summary":  "Target could not be resolved in the graph.",
            "summary":         "Target could not be resolved.",
            "total_impacted":  0,
            "high_impact":     [],
            "medium_impact":   [],
            "low_impact":      [],
            "execution_impact": {
                "paths_affected":  0,
                "critical_flows":  [],
                "execution_aware": True,
            },
            "hotspots":            [],
            "alerts":              [],
            "recommended_changes": [],
            "priority_actions":    [],
            "fix_first":           [],
            "evidence":         [],
            "next_steps":       [
                "Verify the target path/function name is correct",
                "Graph may be incomplete — run graph sync first",
            ],
            "likely_breakages": [],
            "confidence":       0.0,
            "graph":            {"nodes": [], "edges": [], "impact_level": "low"},
            "blast_radius": {
                "direct_dependents": 0,
                "transitive_dependents": 0,
                "affected_files": 0,
                "affected_symbols": 0,
                "affected_endpoints": 0,
                "affected_tests": 0,
            },
            "warning":          warning,
            "suggested_matches": [],
            "debug":            {
                "warning":              warning,
                "execution_paths_used": True,
            },
        }
