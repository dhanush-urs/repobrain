"""
agents/v2/workflow_agent.py — Agent 4

Traces application execution workflows using the DependencyEdge graph.
Labels every step with its evidence type:

  STATIC_IMPORT   — import statement verified in source (edge.basis = 'import')
  ROUTE_DEFINED   — HTTP route definition found in source
  FUNCTION_CALL   — call edge in symbol/dependency graph
  UNVERIFIED      — inferred from naming patterns, no direct code evidence

Never calls a static import "runtime execution".
Workflow confidence is based on what fraction of steps are verified.
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repository import Repository
from app.parsers.file_classifier import classify_source_role
from app.services.canonical_intelligence import build_canonical_intelligence
from app.services.route_inventory import build_route_inventory, extract_langgraph_workflows

logger = logging.getLogger(__name__)

_ROUTE_PATTERNS = [
    re.compile(r'@(?:app|router|blueprint)\.(get|post|put|patch|delete|head)\s*\(["\']([^"\']+)', re.IGNORECASE),
    re.compile(r'router\.(get|post|put|patch|delete)\s*\(["\']([^"\']+)', re.IGNORECASE),
    re.compile(r'@(Get|Post|Put|Patch|Delete|Controller)\s*\(["\']([^"\']*)', re.IGNORECASE),
    re.compile(r'app\.(get|post|put|delete)\s*\(["\']([^"\']+)', re.IGNORECASE),
]

_ENTRY_PATTERNS = [
    re.compile(r'FastAPI\s*\(', re.IGNORECASE),
    re.compile(r'Flask\s*\(', re.IGNORECASE),
    re.compile(r'express\s*\(\)', re.IGNORECASE),
    re.compile(r'createApp|createServer', re.IGNORECASE),
    re.compile(r'func main\s*\(\)', re.IGNORECASE),
    re.compile(r'if\s+__name__\s*==\s*["\']__main__["\']', re.IGNORECASE),
]


def _evidence_type(edge: DependencyEdge) -> str:
    """Classify an edge's evidence type based on its basis field."""
    basis = (edge.basis or "").lower()
    if basis in ("import", "static_import", "direct_import"):
        return "STATIC_IMPORT"
    if basis in ("call", "call_graph", "function_call"):
        return "FUNCTION_CALL"
    if basis in ("route", "http_route", "http"):
        return "ROUTE_DEFINED"
    return "UNVERIFIED"


def _workflow_confidence(steps: list[dict]) -> tuple[str, str]:
    """Return (confidence_level, basis) based on step evidence types."""
    if not steps:
        return "low", "no_steps"
    verified = sum(1 for s in steps if s.get("evidence_type") != "UNVERIFIED")
    ratio = verified / len(steps)
    if ratio >= 0.8:
        return "high", "mostly_verified"
    if ratio >= 0.4:
        return "medium", "partially_verified"
    return "low", "mostly_unverified"


class WorkflowAgentV2:
    """
    Agent 4 — Execution / Workflow Analyzer.
    Traces workflows from entrypoints through dependency edges.
    Labels each step with its evidence type.
    """

    AGENT_NAME = "workflow"

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"WorkflowAgentV2 failed for {repo_id}: {e}", exc_info=True)
            return {"status": "error", "error": str(e), "agent": self.AGENT_NAME, "findings": []}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        files = db.execute(
            select(File).where(File.repository_id == repo_id)
        ).scalars().all()
        file_map: dict[str, File] = {f.id: f for f in files}
        path_to_file: dict[str, File] = {f.path: f for f in files}

        edges = db.execute(
            select(DependencyEdge).where(DependencyEdge.repository_id == repo_id)
        ).scalars().all()

        # ── Extract HTTP routes via canonical framework-aware route inventory ────
        # Excludes tests, docs, examples, logs, data JSONs, and unittest.mock.patch.
        rinv = build_route_inventory(db, repo_id)
        routes: list[dict] = [
            {
                "method": r["method"],
                "path": r["effective_path"],
                "file": r["file_path"],
                "line": r.get("start_line") or 1,
                "category": r.get("category", "backend"),
                "proxy_target": r.get("proxy_target"),
                "source_excerpt": f"{r['method']} {r['effective_path']} ({r.get('category', 'backend')})",
            }
            for r in (rinv.get("routes") or [])
        ]

        # ── Detect production entrypoints via canonical intelligence ─────────────
        intel = build_canonical_intelligence(db, repo_id)
        ep_bundle = intel.get("entrypoints") or {}
        ep_paths: set[str] = set()
        if isinstance(ep_bundle, dict):
            prim = ep_bundle.get("primary_entrypoint")
            if isinstance(prim, dict) and prim.get("path"):
                ep_paths.add(prim["path"])
            for grp in ("backend_entrypoints", "frontend_entrypoints"):
                for item in (ep_bundle.get(grp) or []):
                    if isinstance(item, dict) and item.get("path"):
                        ep_paths.add(item["path"])
        entrypoints: list[File] = [path_to_file[p] for p in sorted(ep_paths) if p in path_to_file]
        if not entrypoints:
            for f in files:
                if not f.content or classify_source_role(f.path) != "production":
                    continue
                for pat in _ENTRY_PATTERNS:
                    if pat.search(f.content):
                        entrypoints.append(f)
                        break

        # ── Build forward dep graph (production files only) ──────────────────────
        fwd: dict[str, list[tuple[str, DependencyEdge]]] = defaultdict(list)
        for edge in edges:
            src = file_map.get(edge.source_file_id or "")
            tgt = file_map.get(edge.target_file_id or "")
            if not src or not tgt or src.path == tgt.path:
                continue
            if classify_source_role(src.path) != "production" or classify_source_role(tgt.path) != "production":
                continue
            fwd[src.path].append((tgt.path, edge))

        # ── Build workflows from routes ────────────────────────────────────────
        # Group routes by file, then trace each route file's dependency chain
        workflows: list[dict] = []
        seen_workflow_keys: set[str] = set()

        for route in routes[:30]:  # cap at 30 route workflows
            route_file = route["file"]
            wf_key = f"{route.get('category', 'backend')}:{route['method']}:{route['path']}"
            if wf_key in seen_workflow_keys:
                continue
            seen_workflow_keys.add(wf_key)

            steps: list[dict] = []
            # Step 1: route definition
            steps.append({
                "step": 1,
                "file": route_file,
                "symbol": f"{route['method']} {route['path']}",
                "line": route["line"],
                "evidence_type": "ROUTE_DEFINED",
                "source_excerpt": route["source_excerpt"],
            })

            # Step 2+: follow dependency edges (max 4 hops)
            visited_files = {route_file}
            frontier = [(route_file, 1)]
            while frontier and len(steps) < 8:
                current_file, depth = frontier.pop(0)
                if depth > 4:
                    break
                for tgt_path, edge in fwd.get(current_file, [])[:4]:
                    if tgt_path in visited_files:
                        continue
                    visited_files.add(tgt_path)
                    ev_type = _evidence_type(edge)
                    steps.append({
                        "step": len(steps) + 1,
                        "file": tgt_path,
                        "symbol": edge.target_ref or tgt_path.rsplit("/", 1)[-1],
                        "line": edge.line_start or 1,
                        "evidence_type": ev_type,
                        "source_excerpt": edge.code_snippet,
                    })
                    frontier.append((tgt_path, depth + 1))

            conf_level, conf_basis = _workflow_confidence(steps)
            workflows.append({
                "id": wf_key.replace(" ", "_").replace("/", "_").lower(),
                "name": f"{route['method']} {route['path']}",
                "type": "http_route",
                "steps": steps,
                "confidence": conf_level,
                "confidence_basis": conf_basis,
                "evidence_note": (
                    "Steps labeled STATIC_IMPORT/ROUTE_DEFINED are code-verified. "
                    "UNVERIFIED steps are inferred from naming patterns."
                ),
            })

        # ── Fallback: build generic workflows from entrypoints if no routes ────
        if not workflows and entrypoints:
            for ep in entrypoints[:5]:
                steps = [{
                    "step": 1,
                    "file": ep.path,
                    "symbol": ep.path.rsplit("/", 1)[-1],
                    "line": 1,
                    "evidence_type": "STATIC_IMPORT",
                    "source_excerpt": None,
                }]
                visited = {ep.path}
                for tgt_path, edge in fwd.get(ep.path, [])[:6]:
                    if tgt_path in visited:
                        continue
                    visited.add(tgt_path)
                    steps.append({
                        "step": len(steps) + 1,
                        "file": tgt_path,
                        "symbol": edge.target_ref or tgt_path.rsplit("/", 1)[-1],
                        "line": edge.line_start or 1,
                        "evidence_type": _evidence_type(edge),
                        "source_excerpt": edge.code_snippet,
                    })
                conf_level, conf_basis = _workflow_confidence(steps)
                workflows.append({
                    "id": f"entrypoint_{ep.path.rsplit('/',1)[-1]}",
                    "name": f"Application entry: {ep.path.rsplit('/',1)[-1]}",
                    "type": "entrypoint",
                    "steps": steps,
                    "confidence": conf_level,
                    "confidence_basis": conf_basis,
                    "evidence_note": "Traced from application entrypoint via static import graph.",
                })

        # ── Append statically extracted LangGraph orchestration workflows ────────
        lg_workflows = extract_langgraph_workflows(db, repo_id)
        for lg in lg_workflows:
            fpath = lg.get("file_path") or ""
            lg_steps = [
                {
                    "step": idx,
                    "file": fpath,
                    "symbol": f"{e['source']} -> {e['target']}",
                    "line": e.get("line") or 1,
                    "evidence_type": "WORKFLOW_TRANSITION",
                    "source_excerpt": "add_edge (STATIC_VERIFIED)",
                }
                for idx, e in enumerate(lg.get("edges") or [], 1)
            ]
            cond_edges = lg.get("conditional_edges") or []
            for ce in cond_edges:
                lg_steps.append({
                    "step": len(lg_steps) + 1,
                    "file": fpath,
                    "symbol": f"{ce.get('source')} -> {ce.get('router_fn') or 'dynamic'}",
                    "line": ce.get("line") or 1,
                    "evidence_type": "DYNAMIC_POSSIBLE",
                    "source_excerpt": "add_conditional_edges (DYNAMIC_POSSIBLE)",
                })
            workflows.append({
                "id": f"langgraph_{fpath.replace('/', '_')}",
                "name": f"LangGraph StateGraph ({fpath.rsplit('/', 1)[-1]})",
                "type": "langgraph_workflow",
                "nodes": lg.get("nodes") or [],
                "steps": lg_steps[:25],
                "confidence": "medium" if cond_edges else "high",
                "confidence_basis": "static_stategraph_extraction",
                "evidence_note": (
                    "Nodes and unconditional edges are STATIC_VERIFIED from StateGraph registration. "
                    "Conditional edges are DYNAMIC_POSSIBLE (exact runtime branch is unknown statically)."
                ),
            })

        # ── Deterministic Findings (Grounded Evidence) ────────────────────────
        deterministic_findings: list[Finding] = []
        for w in workflows[:4]:
            if w["confidence"] == "low":
                deterministic_findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=f"Low confidence workflow: `{w['name']}`",
                    severity="medium",
                    evidence=[Evidence(
                        file=w["steps"][0]["file"] if w["steps"] else (files[0].path if files else ""),
                        start_line=w["steps"][0].get("line", 1) if w["steps"] else 1,
                        end_line=w["steps"][0].get("line", 1) if w["steps"] else 1,
                        reason=f"Workflow relies on unverified static inferences ({w['confidence_basis']}).",
                    )],
                    impact="Runtime execution flow cannot be statically verified through call graphs.",
                    recommendation="Add explicit interface definitions or route contracts to ensure verifiable execution paths.",
                    tags=["workflow", "unverified-flow", "reliability"],
                ))

        for ep in entrypoints[:2]:
            outbound = fwd.get(ep.path, [])
            if not outbound:
                deterministic_findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=f"Isolated entrypoint: `{ep.path.rsplit('/', 1)[-1]}`",
                    severity="low",
                    evidence=[Evidence(
                        file=ep.path,
                        start_line=1,
                        end_line=1,
                        reason="No outbound dependency edges detected from this entrypoint in the graph.",
                    )],
                    impact="Entrypoint does not connect to internal application modules in the dependency graph.",
                    recommendation="Verify whether this is a standalone script, CLI tool, or missing imports.",
                    tags=["workflow", "entrypoint"],
                ))

        if not deterministic_findings and workflows:
            w = workflows[0]
            first_file = w["steps"][0]["file"] if w["steps"] else (files[0].path if files else "")
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Primary execution workflow: `{w['name']}`",
                severity="low",
                evidence=[Evidence(
                    file=first_file,
                    start_line=w["steps"][0].get("line", 1) if w["steps"] else 1,
                    end_line=w["steps"][0].get("line", 1) if w["steps"] else 1,
                    reason=f"{len(w['steps'])} verified steps with {w['confidence']} confidence.",
                )],
                impact="Main execution pipeline through application components.",
                recommendation="Document key steps in architecture documentation.",
                tags=["workflow", "execution-path"],
            ))

        # ── Findings (LLM Synthesis with Deterministic Fallback) ──────────────
        from app.agents.v2.llm_helper import ask_llm_for_findings
        
        data_context = "Workflow Context:\n"
        data_context += f"Routes Found: {len(routes)}\n"
        data_context += f"Entrypoints Found: {len(entrypoints)}\n"
        
        data_context += "Traced Workflows (Sample):\n"
        for w in workflows[:10]:
            data_context += f"  Workflow: {w['name']} (Confidence: {w['confidence']})\n"
            for s in w["steps"]:
                data_context += f"    Step {s['step']}: {s['file']} - {s['evidence_type']}\n"
                
        system_prompt = (
            "You are an expert system analyst tracking execution workflows. "
            "Review the provided workflow execution traces. Identify issues such as "
            "low confidence traces (where execution paths cannot be verified statically), "
            "over-reliance on unverified steps, or critical entrypoints that do not connect to the rest of the application. "
            "Base your findings STRICTLY on the provided data context."
        )
        
        findings = ask_llm_for_findings(
            self.AGENT_NAME, system_prompt, data_context, repo_id, fallback_findings=deterministic_findings
        )

        return {
            "status": "completed",
            "agent": self.AGENT_NAME,
            "workflows": workflows,
            "findings": [f.to_dict() for f in findings],
            "findings_count": len(findings),
            "severity_counts": count_by_severity(findings),
            "routes_found": len(routes),
            "entrypoints_found": len(entrypoints),
            "total_workflows": len(workflows),
            "evidence_legend": {
                "STATIC_IMPORT": "Verified by import statement in source code",
                "ROUTE_DEFINED": "HTTP route definition found in source code",
                "FUNCTION_CALL": "Function call edge in symbol/dependency graph",
                "UNVERIFIED": "Inferred from naming patterns — NOT code-verified",
            },
        }
