"""
FlowAgent — Deterministic (NO LLM).

Analyzes execution flow using the existing FlowService.
Extracts top workflows, key paths, and entrypoints.

Returns structured JSON describing how the application executes.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.db.models.repository import Repository
from app.services.flow_service import FlowService, RepoTopology, _detect_entrypoints

logger = logging.getLogger(__name__)


class FlowAgent:
    """Deterministic execution flow analysis agent."""

    def refine(self, base: dict, context: dict) -> dict:
        """
        Pass 2 — enrich flow output using shared agent context.
        Attaches risk info to workflow steps, marks risky paths.
        NO LLM — purely deterministic cross-referencing.
        """
        try:
            if base.get("status") not in ("completed",):
                return {**base, "collaboration_status": "skipped"}

            risk = context.get("risk", {})
            test = context.get("test", {})

            # Build risk lookup by file name and path
            risk_by_name: dict[str, dict] = {}
            risk_by_path: dict[str, dict] = {}
            for r in risk.get("top_risks", []):
                risk_by_name[r.get("name", "").lower()] = r
                risk_by_path[r.get("path", "").lower()] = r

            # Build untested file set
            untested_names: set[str] = set()
            for uf in test.get("top_untested_files", []):
                untested_names.add(uf.get("name", "").lower())

            # Annotate workflow steps with risk and test signals
            refined_workflows = []
            for wf in base.get("workflows", []):
                wf_copy = dict(wf)
                refined_steps = []
                wf_risk_score = 0.0
                wf_has_untested = False
                risky_step_count = 0

                for step in wf.get("steps", []):
                    step_copy = dict(step)
                    fname = step.get("file", "").lower()
                    fpath = step.get("path", "").lower()

                    risk_info = risk_by_name.get(fname) or risk_by_path.get(fpath)
                    is_untested = fname in untested_names

                    step_copy["risk_score"] = round(risk_info["risk_score"], 1) if risk_info else 0.0
                    step_copy["risk_level"] = risk_info["risk_level"] if risk_info else "low"
                    step_copy["is_untested"] = is_untested
                    step_copy["collaboration_signals"] = []

                    if risk_info and risk_info["risk_level"] in ("high", "medium"):
                        step_copy["collaboration_signals"].append("risky_file")
                        wf_risk_score = max(wf_risk_score, risk_info["risk_score"])
                        risky_step_count += 1
                    if is_untested:
                        step_copy["collaboration_signals"].append("untested")
                        wf_has_untested = True

                    refined_steps.append(step_copy)

                wf_copy["steps"] = refined_steps
                wf_copy["workflow_risk_score"] = round(wf_risk_score, 1)
                wf_copy["risky_step_count"] = risky_step_count
                wf_copy["has_untested_steps"] = wf_has_untested
                wf_copy["risk_label"] = (
                    "high" if wf_risk_score >= 60 else
                    "medium" if wf_risk_score >= 30 else "low"
                )
                wf_copy["collaboration_signals"] = []
                if risky_step_count > 0:
                    wf_copy["collaboration_signals"].append(f"{risky_step_count}_risky_steps")
                if wf_has_untested:
                    wf_copy["collaboration_signals"].append("contains_untested_files")

                refined_workflows.append(wf_copy)

            # Sort workflows: riskiest first
            refined_workflows.sort(key=lambda w: -w["workflow_risk_score"])

            # Annotate entrypoints with risk
            refined_entrypoints = []
            for ep in base.get("entrypoints", []):
                ep_copy = dict(ep)
                fname = ep.get("name", "").lower()
                fpath = ep.get("path", "").lower()
                risk_info = risk_by_name.get(fname) or risk_by_path.get(fpath)
                ep_copy["risk_score"] = round(risk_info["risk_score"], 1) if risk_info else 0.0
                ep_copy["risk_level"] = risk_info["risk_level"] if risk_info else "low"
                refined_entrypoints.append(ep_copy)

            # Build collaboration notes
            collab_notes = []
            high_risk_wfs = [w for w in refined_workflows if w["risk_label"] == "high"]
            if high_risk_wfs:
                collab_notes.append(
                    f"{len(high_risk_wfs)} workflow(s) pass through high-risk files — "
                    "changes here could break critical execution paths."
                )
            untested_wfs = [w for w in refined_workflows if w["has_untested_steps"]]
            if untested_wfs:
                collab_notes.append(
                    f"{len(untested_wfs)} workflow(s) include untested files — "
                    "execution paths lack test coverage."
                )

            return {
                **base,
                "workflows": refined_workflows,
                "entrypoints": refined_entrypoints,
                "collaboration_notes": collab_notes,
                "collaboration_status": "refined",
                "refinement_signals": {
                    "risky_workflows": len(high_risk_wfs),
                    "untested_workflows": len(untested_wfs),
                    "total_workflows_annotated": len(refined_workflows),
                },
            }
        except Exception as e:
            logger.warning(f"FlowAgent.refine failed: {e}")
            return {**base, "collaboration_status": "error", "collaboration_error": str(e)}

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"FlowAgent failed for repo {repo_id}: {e}", exc_info=True)
            return {
                "status": "error",
                "error": str(e),
                "entrypoints": [],
                "workflows": [],
                "summary": "Flow analysis failed.",
            }

    def _analyze(self, repo_id: str, db: Session) -> dict:
        repo = db.get(Repository, repo_id)
        if not repo:
            return {"status": "error", "error": "Repository not found"}

        # Use existing FlowService for primary flow
        flow_svc = FlowService(db)

        # Get primary flow
        primary = flow_svc.get_flow(repo_id, mode="primary", depth=5)

        # Build topology for entrypoint detection
        topo = RepoTopology(db, repo_id)
        topo.load()

        if not topo.all_files():
            return {
                "status": "empty",
                "entrypoints": [],
                "workflows": [],
                "summary": "No indexed files found.",
            }

        # Detect entrypoints
        ep_candidates = _detect_entrypoints(topo)
        entrypoints = [
            {
                "path": fi["path"],
                "name": fi["name"],
                "confidence": round(conf, 2),
                "role": fi.get("role", "unknown"),
                "language": fi.get("language"),
                "outgoing_edges": len(topo.outgoing(fi["id"])),
            }
            for fi, conf in ep_candidates[:5]
        ]

        # Extract workflows from primary flow paths
        workflows = []
        for path in primary.get("paths", [])[:3]:
            nodes = path.get("nodes", [])
            edges = path.get("edges", [])
            if not nodes:
                continue

            # Build step-by-step description
            steps = []
            for node in nodes:
                steps.append({
                    "file": node.get("label", ""),
                    "path": node.get("path", ""),
                    "role": node.get("role", "unknown"),
                    "type": node.get("type", "module"),
                })

            # Count edge types
            edge_type_counts: dict[str, int] = {}
            for edge in edges:
                et = edge.get("type", "depends_on")
                edge_type_counts[et] = edge_type_counts.get(et, 0) + 1

            workflows.append({
                "id": path.get("id", "path_1"),
                "score": path.get("score", 0.0),
                "explanation": path.get("explanation", ""),
                "step_count": len(steps),
                "steps": steps,
                "edge_types": edge_type_counts,
                "confidence": primary.get("summary", {}).get("estimated_confidence", 0.0),
                "confidence_basis": primary.get("summary", {}).get("confidence_basis", "unknown"),
            })

        # Compute flow statistics
        all_files = topo.all_files()
        source_files = [f for f in all_files if not f.get("is_test") and not f.get("is_generated")]
        files_with_edges = sum(1 for f in source_files if len(topo.outgoing(f["id"])) > 0)
        connectivity_ratio = round(files_with_edges / max(len(source_files), 1), 2)

        # Role distribution
        role_counts: dict[str, int] = {}
        for f in source_files:
            role = f.get("role", "unknown")
            role_counts[role] = role_counts.get(role, 0) + 1

        summary_parts = []
        if entrypoints:
            summary_parts.append(f"Primary entrypoint: {entrypoints[0]['name']} ({int(entrypoints[0]['confidence']*100)}% confidence)")
        if workflows:
            w = workflows[0]
            summary_parts.append(f"Main flow: {w['step_count']} steps ({w['explanation'][:80]})")
        summary_parts.append(f"Connectivity: {files_with_edges}/{len(source_files)} files have outgoing edges")

        return {
            "status": "completed",
            "entrypoints": entrypoints,
            "workflows": workflows,
            "role_distribution": role_counts,
            "total_source_files": len(source_files),
            "files_with_edges": files_with_edges,
            "connectivity_ratio": connectivity_ratio,
            "confidence": primary.get("summary", {}).get("estimated_confidence", 0.0),
            "confidence_basis": primary.get("summary", {}).get("confidence_basis", "unknown"),
            "notes": primary.get("summary", {}).get("notes", []),
            "summary": ". ".join(summary_parts) if summary_parts else "Flow analysis complete.",
        }
