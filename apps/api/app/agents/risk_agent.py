"""
RiskAgent — Deterministic (NO LLM).

Analyzes repository risk using:
  - Existing RiskService (hotspots, complexity, dependency scores)
  - File centrality (inbound dependency count)
  - Test coverage proximity

Returns structured JSON with top risky files, reasons, and risk scores.
"""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repository import Repository
from app.services.risk_service import RiskService

logger = logging.getLogger(__name__)

_RISK_REASONS: dict[str, str] = {
    "high_complexity":    "High cyclomatic complexity — many symbols and long file",
    "high_inbound":       "High inbound dependencies — many files depend on this",
    "high_outbound":      "High outbound dependencies — depends on many other files",
    "no_test_coverage":   "No adjacent test file found",
    "large_file":         "Very large file (>500 lines) — harder to maintain",
    "central_hub":        "Central hub — changes here ripple across the codebase",
    "config_file":        "Configuration file — changes affect entire system",
}


class RiskAgent:
    """Deterministic risk analysis agent."""

    def refine(self, base: dict, context: dict) -> dict:
        """
        Pass 2 — enrich risk output using shared agent context.
        Connects risks to workflows and explains impact paths.
        NO LLM — purely deterministic cross-referencing.
        """
        try:
            if base.get("status") not in ("completed",):
                return {**base, "collaboration_status": "skipped"}

            flow = context.get("flow", {})
            test = context.get("test", {})

            # Build workflow file index: file_name → [workflow_ids]
            file_in_workflows: dict[str, list[str]] = {}
            for wf in flow.get("workflows", []):
                wf_id = wf.get("id", "")
                for step in wf.get("steps", []):
                    fname = step.get("file", "").lower()
                    fpath = step.get("path", "").lower()
                    for key in (fname, fpath):
                        if key:
                            file_in_workflows.setdefault(key, []).append(wf_id)

            # Build untested file set
            untested_paths: set[str] = set()
            for uf in test.get("top_untested_files", []):
                untested_paths.add(uf.get("path", "").lower())
                untested_paths.add(uf.get("name", "").lower())

            # Annotate each risk with workflow and test context
            refined_risks = []
            for risk in base.get("top_risks", []):
                risk_copy = dict(risk)
                fname = risk.get("name", "").lower()
                fpath = risk.get("path", "").lower()

                # Find which workflows this risky file appears in
                wf_ids = list(set(
                    file_in_workflows.get(fname, []) +
                    file_in_workflows.get(fpath, [])
                ))
                is_untested = fname in untested_paths or fpath in untested_paths

                risk_copy["appears_in_workflows"] = wf_ids
                risk_copy["is_on_critical_path"] = len(wf_ids) > 0
                risk_copy["is_untested"] = is_untested
                risk_copy["collaboration_signals"] = []

                if wf_ids:
                    risk_copy["collaboration_signals"].append(f"on_{len(wf_ids)}_workflow(s)")
                    risk_copy["impact_explanation"] = (
                        f"This file is on {len(wf_ids)} execution path(s). "
                        "A defect here could break critical application workflows."
                    )
                else:
                    risk_copy["impact_explanation"] = (
                        "This file is not on a detected execution path, "
                        "but its high complexity/dependency score warrants attention."
                    )

                if is_untested:
                    risk_copy["collaboration_signals"].append("no_matching_test_file")
                    risk_copy["impact_explanation"] += " No matching test file detected (runtime code coverage not measured)."

                # Compound risk: on critical path AND untested
                if wf_ids and is_untested:
                    risk_copy["compound_risk"] = True
                    risk_copy["collaboration_signals"].append("compound_risk")
                else:
                    risk_copy["compound_risk"] = False

                refined_risks.append(risk_copy)

            # Sort: compound risk first, then by risk score
            refined_risks.sort(key=lambda r: (
                0 if r.get("compound_risk") else 1,
                -r.get("risk_score", 0)
            ))

            # Build collaboration notes
            collab_notes = []
            compound = [r for r in refined_risks if r.get("compound_risk")]
            on_path = [r for r in refined_risks if r.get("is_on_critical_path")]
            if compound:
                names = ", ".join(r["name"] for r in compound[:3])
                collab_notes.append(
                    f"{len(compound)} file(s) are high-risk, on critical execution paths, "
                    f"AND untested: {names}. These are the highest-priority items to address."
                )
            elif on_path:
                collab_notes.append(
                    f"{len(on_path)} high-risk file(s) appear on active execution paths — "
                    "failures here would directly impact application behavior."
                )

            return {
                **base,
                "top_risks": refined_risks,
                "compound_risks": compound[:5],
                "collaboration_notes": collab_notes,
                "collaboration_status": "refined",
                "refinement_signals": {
                    "risks_on_critical_path": len(on_path),
                    "compound_risks": len(compound),
                    "total_risks_annotated": len(refined_risks),
                },
            }
        except Exception as e:
            logger.warning(f"RiskAgent.refine failed: {e}")
            return {**base, "collaboration_status": "error", "collaboration_error": str(e)}

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"RiskAgent failed for repo {repo_id}: {e}", exc_info=True)
            return {
                "status": "error",
                "error": str(e),
                "top_risks": [],
                "risk_distribution": {},
                "summary": "Risk analysis failed.",
            }

    def _analyze(self, repo_id: str, db: Session) -> dict:
        repo = db.get(Repository, repo_id)
        if not repo:
            return {"status": "error", "error": "Repository not found"}

        risk_svc = RiskService(db)
        hotspots = risk_svc.get_hotspots(repo_id, limit=50)

        if not hotspots:
            return {
                "status": "empty",
                "top_risks": [],
                "risk_distribution": {"high": 0, "medium": 0, "low": 0},
                "summary": "No files found for risk analysis.",
            }

        # Build top risks with human-readable reasons
        top_risks = []
        for h in hotspots[:10]:
            reasons = []

            if h["complexity_score"] >= 60:
                reasons.append(_RISK_REASONS["high_complexity"])
            if h["inbound_dependencies"] >= 5:
                reasons.append(_RISK_REASONS["high_inbound"])
            if h["outbound_dependencies"] >= 8:
                reasons.append(_RISK_REASONS["high_outbound"])
            if h["test_proximity_score"] >= 60:
                reasons.append(_RISK_REASONS["no_test_coverage"])
            if h.get("line_count", 0) and h.get("line_count", 0) > 500:
                reasons.append(_RISK_REASONS["large_file"])
            if h["inbound_dependencies"] >= 8:
                reasons.append(_RISK_REASONS["central_hub"])
            if h["file_kind"] == "config":
                reasons.append(_RISK_REASONS["config_file"])

            if not reasons:
                reasons.append("Elevated risk score from combined metrics")

            top_risks.append({
                "file_id": h["file_id"],
                "path": h["path"],
                "name": h["path"].split("/")[-1],
                "language": h["language"],
                "risk_score": round(h["risk_score"], 1),
                "risk_level": h["risk_level"],
                "complexity_score": h["complexity_score"],
                "dependency_score": h["dependency_score"],
                "inbound_dependencies": h["inbound_dependencies"],
                "outbound_dependencies": h["outbound_dependencies"],
                "symbol_count": h["symbol_count"],
                "reasons": reasons[:3],  # top 3 reasons
            })

        # Risk distribution
        risk_dist = {"high": 0, "medium": 0, "low": 0}
        for h in hotspots:
            level = h["risk_level"]
            if level in risk_dist:
                risk_dist[level] += 1

        # Overall risk assessment
        high_count = risk_dist["high"]
        total = len(hotspots)
        high_ratio = high_count / max(total, 1)

        if high_ratio >= 0.3:
            overall_risk = "high"
            risk_summary = f"{high_count} high-risk files ({int(high_ratio*100)}% of analyzed files)"
        elif high_ratio >= 0.1:
            overall_risk = "medium"
            risk_summary = f"{high_count} high-risk files — moderate risk profile"
        else:
            overall_risk = "low"
            risk_summary = f"Low overall risk — only {high_count} high-risk files"

        # Most central file (highest inbound)
        most_central = max(hotspots, key=lambda h: h["inbound_dependencies"], default=None)
        central_note = ""
        if most_central and most_central["inbound_dependencies"] > 0:
            central_note = (
                f" Most depended-on file: {most_central['path'].split('/')[-1]} "
                f"({most_central['inbound_dependencies']} inbound dependencies)."
            )

        summary = (
            f"Risk analysis of {total} files: {risk_summary}.{central_note} "
            f"Top risk: {top_risks[0]['path'].split('/')[-1]} "
            f"(score: {top_risks[0]['risk_score']})." if top_risks else "No risks detected."
        )

        return {
            "status": "completed",
            "total_analyzed": total,
            "overall_risk": overall_risk,
            "risk_distribution": risk_dist,
            "top_risks": top_risks,
            "most_central_file": {
                "path": most_central["path"],
                "inbound_dependencies": most_central["inbound_dependencies"],
            } if most_central else None,
            "summary": summary,
        }
