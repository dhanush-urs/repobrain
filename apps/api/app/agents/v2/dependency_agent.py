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
from app.parsers.file_classifier import classify_source_role

logger = logging.getLogger(__name__)

_EXPECTED_CENTRAL_NAMES = {
    "config", "settings", "models", "schema", "schemas", "types",
    "constants", "exceptions", "errors", "plugin", "registry",
    "utils", "helpers", "common", "shared", "__init__", "index",
}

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
        # Only actual module-import/export edges participate in import coupling
        # and circular-dependency analysis (exclude synthetic HTTP/UI edges such
        # as inferred_api / route_responds_to_frontend).
        _MODULE_EDGE_TYPES = frozenset({"import", "AST_IMPORT", "export"})
        fwd: dict[str, set[str]] = defaultdict(set)   # src → targets (imports)
        rev: dict[str, set[str]] = defaultdict(set)   # tgt → sources (dependents)
        edge_by_src_tgt: dict[tuple[str, str], DependencyEdge] = {}

        for edge in edges:
            if (edge.edge_type or "").strip() not in _MODULE_EDGE_TYPES:
                continue
            src = file_map.get(edge.source_file_id or "")
            tgt = file_map.get(edge.target_file_id or "")
            if not src or not tgt or src.path == tgt.path:
                continue
            if classify_source_role(src.path) != "production" or classify_source_role(tgt.path) != "production":
                continue
            fwd[src.path].add(tgt.path)
            rev[tgt.path].add(src.path)
            edge_by_src_tgt[(src.path, tgt.path)] = edge

        # ── Compute metrics ────────────────────────────────────────────────────
        all_paths = {f.path for f in files}
        fan_in = {p: len(rev.get(p, set())) for p in all_paths}
        fan_out = {p: len(fwd.get(p, set())) for p in all_paths}

        # ── Cycle Detection ───────────────────────────────────────────────────
        # Simple cycle detection using DFS on forward adjacency
        def _detect_dep_cycles(adj: dict) -> list[list[str]]:
            visited: set[str] = set()
            rec_stack: set[str] = set()
            cycles: list[list[str]] = []
            def dfs(node: str, path: list[str]) -> None:
                visited.add(node)
                rec_stack.add(node)
                for neighbor in adj.get(node, set()):
                    if neighbor not in visited:
                        dfs(neighbor, path + [neighbor])
                    elif neighbor in rec_stack:
                        idx = path.index(neighbor) if neighbor in path else -1
                        if idx < 0:
                            continue
                        cycle = path[idx:] + [neighbor]
                        if len(cycle) >= 3 and all(cycle[k + 1] in adj.get(cycle[k], set()) for k in range(len(cycle) - 1)):
                            cycles.append(cycle[:6])
                rec_stack.discard(node)
            for node in list(adj.keys()):
                if node not in visited:
                    dfs(node, [node])
            seen: set[str] = set()
            unique: list[list[str]] = []
            for c in cycles:
                key = "->".join(sorted(c))
                if key not in seen:
                    seen.add(key)
                    unique.append(c)
            return unique[:10]

        cycles_found = _detect_dep_cycles(fwd)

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

        # ── Deterministic Findings (Grounded Evidence) ────────────────────────
        deterministic_findings: list[Finding] = []
        for r in blast_radius_records[:4]:
            if r["transitive_dependents"] >= 3:
                stem = r["file"].rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
                is_expected_hub = stem in _EXPECTED_CENTRAL_NAMES
                deterministic_findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=(
                        f"Central shared dependency: `{r['file'].rsplit('/', 1)[-1]}` (expected high fan-in)"
                        if is_expected_hub
                        else f"Shared hub dependency: `{r['file'].rsplit('/', 1)[-1]}` (high fan-in observation)"
                    ),
                    severity="info",
                    evidence=[Evidence(
                        file=r["file"],
                        start_line=1,
                        end_line=1,
                        reason=(
                            f"{r['transitive_dependents']} transitive dependents ({r['fan_in']} direct dependents). "
                            + ("Central config/schema/registry modules legitimately have high fan-in."
                               if is_expected_hub
                               else "High fan-in alone indicates a widely reused module, not a defect. Predicted static impact radius from directed imports.")
                        ),
                    )],
                    impact=f"Breaking interface changes in `{r['file']}` may affect {r['transitive_dependents']} downstream modules (static prediction).",
                    recommendation="Maintain backward compatibility and stable public contracts.",
                    tags=["dependency", "blast-radius", "shared-hub", "informational", "static-verified"],
                ))

        for cycle in cycles_found[:3]:
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Circular dependency chain in `{cycle[0].rsplit('/', 1)[-1]}`",
                severity="high",
                evidence=[Evidence(
                    file=cycle[0],
                    start_line=1,
                    end_line=1,
                    source_excerpt=" -> ".join([p.rsplit('/', 1)[-1] for p in cycle]),
                    reason="Circular module reference.",
                )],
                impact="Circular dependencies introduce subtle runtime initialization bugs and tightly couple modules.",
                recommendation="Decouple modules by introducing an abstract interface or event-driven communication.",
                tags=["dependency", "circular-dependency"],
            ))

        high_fanout = sorted([(p, c) for p, c in fan_out.items() if c >= _HIGH_FAN_OUT_THRESHOLD], key=lambda x: -x[1])[:5]
        for p, fo in high_fanout[:3]:
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Excessive outbound dependencies: `{p.rsplit('/', 1)[-1]}`",
                severity="medium",
                evidence=[Evidence(
                    file=p,
                    start_line=1,
                    end_line=1,
                    reason=f"Module imports {fo} dependencies directly.",
                )],
                impact="High coupling makes this module brittle to changes in any of its imported dependencies.",
                recommendation="Reduce coupling by applying dependency inversion or splitting responsibilities.",
                tags=["dependency", "coupling"],
            ))

        if not deterministic_findings and blast_radius_records:
            r = blast_radius_records[0]
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Primary dependency anchor: `{r['file'].rsplit('/', 1)[-1]}`",
                severity="low",
                evidence=[Evidence(
                    file=r["file"],
                    start_line=1,
                    end_line=1,
                    reason=f"{r['fan_in']} direct dependents, {r['transitive_dependents']} transitive dependents.",
                )],
                impact="Core anchor in the project's dependency graph.",
                recommendation="Maintain clean module boundaries and stable exports.",
                tags=["dependency", "architecture"],
            ))
        elif not deterministic_findings and files:
            first_path = files[0].path if files else ""
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding="Dependency graph verified",
                severity="info",
                evidence=[Evidence(
                    file=first_path,
                    start_line=1,
                    end_line=1,
                    reason=f"Analyzed {len(edges)} dependency edges across {len(files)} files. No severe circular dependencies or high-risk coupling hubs detected.",
                )],
                impact="Module dependency structures maintain clean architectural separation.",
                recommendation="Continue to maintain modular boundaries between components.",
                tags=["dependency", "graph", "modularity"],
            ))

        # ── Findings (LLM Synthesis with Deterministic Fallback) ──────────────
        from app.agents.v2.llm_helper import ask_llm_for_findings
        
        data_context = "Dependency Context:\n"
        data_context += "Blast Radius (Hub Files):\n"
        for r in blast_radius_records[:10]:
            data_context += f"  {r['file']}: {r['transitive_dependents']} transitive dependents ({r['fan_in']} direct)\n"
            
        data_context += "High Fan-out (Coupling):\n"
        for p, fo in high_fanout:
            data_context += f"  {p}: {fo} outbound imports\n"
            
        data_context += "Circular Dependency Chains:\n"
        for cycle in cycles_found[:5]:
            data_context += f"  {' -> '.join(cycle)}\n"
            
        system_prompt = (
            "You are an expert software dependency analyst. "
            "Review the provided dependency graph metrics. Identify severe issues such as "
            "massive blast radius hubs, highly coupled files, and circular dependencies. "
            "Base your findings STRICTLY on the provided data context."
        )
        
        findings = ask_llm_for_findings(
            self.AGENT_NAME, system_prompt, data_context, repo_id, fallback_findings=deterministic_findings
        )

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
