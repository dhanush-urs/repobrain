"""
agents/v2/dependency_agent.py — Agent 3

Computes real blast radius for every important module using the DependencyEdge graph.
- Fan-in / fan-out from actual edges
- Transitive dependents via BFS
- Cycles with full chain
- Hub files and their impact surface

Evidence: all numbers come from DependencyEdge rows, never estimated by LLM.
"""
from __future__ import annotations

import logging
from collections import defaultdict, deque

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)

_HUB_FAN_IN_THRESHOLD = 8     # files with more inbound deps than this are "hubs"
_HIGH_FAN_OUT_THRESHOLD = 12  # files importing more than this are "highly coupled"
_MAX_FINDINGS = 20            # cap findings list


def _bfs_reachable(adj: dict[str, set[str]], start: str, max_depth: int = 4) -> set[str]:
    """BFS: returns all nodes reachable from `start` within max_depth hops."""
    visited: set[str] = set()
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    while queue:
        node, depth = queue.popleft()
        if node in visited or depth > max_depth:
            continue
        visited.add(node)
        for neighbor in adj.get(node, set()):
            if neighbor not in visited:
                queue.append((neighbor, depth + 1))
    visited.discard(start)
    return visited


class DependencyAgentV2:
    """
    Agent 3 — Dependency + Blast Radius.
    Uses actual DependencyEdge table. No estimates.
    """

    AGENT_NAME = "dependency"

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"DependencyAgentV2 failed for {repo_id}: {e}", exc_info=True)
            return {"status": "error", "error": str(e), "agent": self.AGENT_NAME, "findings": []}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        files = db.execute(
            select(File).where(File.repository_id == repo_id)
        ).scalars().all()
        file_map: dict[str, File] = {f.id: f for f in files}

        edges = db.execute(
            select(DependencyEdge).where(DependencyEdge.repository_id == repo_id)
        ).scalars().all()

        if not files or not edges:
            return {
                "status": "completed",
                "agent": self.AGENT_NAME,
                "findings": [],
                "blast_radius_top": [],
                "note": "No dependency edges found — ingestion may be incomplete",
            }

        # ── Build forward and reverse adjacency lists ─────────────────────────
        fwd: dict[str, set[str]] = defaultdict(set)   # src → targets (imports)
        rev: dict[str, set[str]] = defaultdict(set)   # tgt → sources (dependents)
        edge_by_src_tgt: dict[tuple[str, str], DependencyEdge] = {}

        for edge in edges:
            src = file_map.get(edge.source_file_id or "")
            tgt = file_map.get(edge.target_file_id or "")
            if not src or not tgt:
                continue
            fwd[src.path].add(tgt.path)
            rev[tgt.path].add(src.path)
            edge_by_src_tgt[(src.path, tgt.path)] = edge

        # ── Compute metrics ────────────────────────────────────────────────────
        all_paths = {f.path for f in files}
        fan_in = {p: len(rev.get(p, set())) for p in all_paths}
        fan_out = {p: len(fwd.get(p, set())) for p in all_paths}

        # Transitive blast radius for top hub files
        top_hubs = sorted(
            [p for p, fi in fan_in.items() if fi >= _HUB_FAN_IN_THRESHOLD],
            key=lambda p: -fan_in[p],
        )[:15]

        blast_radius_records: list[dict] = []
        for path in top_hubs:
            transitive_affected = _bfs_reachable(rev, path, max_depth=3)
            blast_radius_records.append({
                "file": path,
                "fan_in": fan_in[path],
                "fan_out": fan_out.get(path, 0),
                "transitive_dependents": len(transitive_affected),
                "direct_dependents": sorted(rev.get(path, set()))[:5],
                "blast_radius_sample": sorted(transitive_affected)[:8],
            })
        blast_radius_records.sort(key=lambda r: -r["transitive_dependents"])

        # ── Findings ──────────────────────────────────────────────────────────
        findings: list[Finding] = []

        # Finding: Hub files (high fan-in = high blast radius)
        for record in blast_radius_records[:8]:
            path = record["file"]
            fi = record["fan_in"]
            trans = record["transitive_dependents"]
            # Find a representative inbound edge for evidence
            dep_path = next(iter(rev.get(path, set())), None)
            rep_edge = edge_by_src_tgt.get((dep_path, path)) if dep_path else None

            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"`{path.rsplit('/',1)[-1]}` — blast radius {trans} files ({fi} direct dependents)",
                severity="high" if trans > 20 else "medium",
                evidence=[Evidence(
                    file=path,
                    start_line=rep_edge.line_start or 1 if rep_edge else 1,
                    end_line=rep_edge.line_end or 1 if rep_edge else 1,
                    source_excerpt=rep_edge.code_snippet if rep_edge else None,
                    reason=f"{fi} files directly import this; {trans} files transitively affected by any change",
                )],
                impact=f"Any breaking change here affects {trans} files — high regression risk",
                recommendation="Add integration tests for all callers. Consider API versioning or a stability contract.",
                tags=["dependency", "blast-radius", "hub-file"],
            ))

        # Finding: Highly coupled files (high fan-out)
        high_fanout = sorted(
            [(p, c) for p, c in fan_out.items() if c >= _HIGH_FAN_OUT_THRESHOLD],
            key=lambda x: -x[1],
        )[:5]
        for path, fo in high_fanout:
            dep_path = next(iter(fwd.get(path, set())), None)
            rep_edge = edge_by_src_tgt.get((path, dep_path)) if dep_path else None

            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"`{path.rsplit('/',1)[-1]}` imports from {fo} modules — high coupling",
                severity="medium",
                evidence=[Evidence(
                    file=path,
                    start_line=rep_edge.line_start or 1 if rep_edge else 1,
                    end_line=rep_edge.line_end or 1 if rep_edge else 1,
                    source_excerpt=rep_edge.code_snippet if rep_edge else None,
                    reason=f"fan-out = {fo}: this file depends on {fo} other modules",
                )],
                impact="Testing this file requires mocking many dependencies; any dependency change may cascade here",
                recommendation="Break into smaller, focused modules with fewer dependencies",
                tags=["dependency", "high-coupling", "fan-out"],
            ))

        # Finding: Cycle chains
        # Detect simple cycles from the fwd graph
        visited: set[str] = set()
        cycles_found: list[list[str]] = []

        def dfs_cycle(node: str, path: list[str], path_set: set[str]) -> None:
            if len(cycles_found) >= 5:
                return
            visited.add(node)
            path_set.add(node)
            for neighbor in fwd.get(node, set()):
                if neighbor in path_set:
                    idx = path.index(neighbor)
                    cycle = path[idx:] + [neighbor]
                    key = "->".join(sorted(set(cycle)))
                    if key not in {"->" .join(sorted(set(c))) for c in cycles_found}:
                        cycles_found.append(cycle[:6])
                elif neighbor not in visited:
                    dfs_cycle(neighbor, path + [neighbor], path_set | {neighbor})

        for p in list(fwd.keys())[:200]:  # limit DFS scope
            if p not in visited:
                dfs_cycle(p, [p], {p})

        for cycle in cycles_found:
            if len(cycle) < 2:
                continue
            src, tgt = cycle[0], cycle[1]
            rep_edge = edge_by_src_tgt.get((src, tgt))
            ev = Evidence(
                file=src,
                start_line=rep_edge.line_start or 1 if rep_edge else 1,
                end_line=rep_edge.line_end or 1 if rep_edge else 1,
                source_excerpt=rep_edge.code_snippet if rep_edge else None,
                reason=f"Circular chain: {' → '.join(n.rsplit('/',1)[-1] for n in cycle)}",
            )
            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Circular dependency: {' → '.join(n.rsplit('/',1)[-1] for n in cycle)}",
                severity="high",
                evidence=[ev],
                impact="Circular imports can cause import errors at runtime and prevent modular testing",
                recommendation=f"Extract shared logic from `{cycle[0].rsplit('/',1)[-1]}` into a common utility module",
                tags=["dependency", "circular-dependency"],
            ))

        severity_counts = count_by_severity(findings)

        return {
            "status": "completed",
            "agent": self.AGENT_NAME,
            "findings": [f.to_dict() for f in findings[:_MAX_FINDINGS]],
            "findings_count": min(len(findings), _MAX_FINDINGS),
            "severity_counts": severity_counts,
            "blast_radius_top": blast_radius_records[:10],
            "total_edges": len(edges),
            "total_files_with_deps": len([p for p in all_paths if fan_in.get(p,0) + fan_out.get(p,0) > 0]),
            "cycles_found": len(cycles_found),
            "stats": {
                "max_fan_in": max(fan_in.values()) if fan_in else 0,
                "max_fan_out": max(fan_out.values()) if fan_out else 0,
                "hub_file_count": len(top_hubs),
            },
        }

    def get_blast_radius(self, repo_id: str, db: Session, file_path: str) -> dict:
        """
        Compute blast radius for a specific file.
        Used by the /blast-radius API endpoint.
        """
        try:
            files = db.execute(
                select(File).where(File.repository_id == repo_id)
            ).scalars().all()
            file_map = {f.id: f for f in files}
            target_file = next((f for f in files if f.path == file_path), None)
            if not target_file:
                return {"error": f"File not found: {file_path}"}

            edges = db.execute(
                select(DependencyEdge).where(DependencyEdge.repository_id == repo_id)
            ).scalars().all()

            rev: dict[str, set[str]] = defaultdict(set)
            for edge in edges:
                src = file_map.get(edge.source_file_id or "")
                tgt = file_map.get(edge.target_file_id or "")
                if src and tgt:
                    rev[tgt.path].add(src.path)

            direct = sorted(rev.get(file_path, set()))
            transitive = sorted(_bfs_reachable(rev, file_path, max_depth=4))

            return {
                "file": file_path,
                "direct_dependents": direct,
                "direct_count": len(direct),
                "transitive_dependents": transitive,
                "transitive_count": len(transitive),
                "risk": "critical" if len(transitive) > 30 else
                        "high" if len(transitive) > 15 else
                        "medium" if len(transitive) > 5 else "low",
                "reason": f"{len(direct)} files directly import this; "
                          f"{len(transitive)} files transitively affected",
            }
        except Exception as e:
            return {"error": str(e)}
