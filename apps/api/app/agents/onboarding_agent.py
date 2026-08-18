"""
onboarding_agent.py — Generates a structured onboarding path for new developers.

Reads from DB: Files (file_kind, path), DependencyEdges (target_ref fan-in).
Identifies: entrypoints, core models, service layer, and a recommended reading order.
No LLM required.
"""
from __future__ import annotations
import logging
from sqlalchemy.orm import Session
from sqlalchemy import select, func

from app.db.models.file import File
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)


class OnboardingAgent:
    """Deterministic onboarding path generation agent."""

    def refine(self, base: dict, context: dict) -> dict:
        """Pass 2 — flag reading path steps that are also high-risk."""
        try:
            risk = context.get("risk", {})
            top_risks = risk.get("top_risks", [])
            risk_files = {r.get("path", r.get("file", "")) for r in top_risks if r.get("path") or r.get("file")}

            for step in base.get("reading_path", []):
                if step.get("file") in risk_files:
                    step["is_high_risk"] = True
                    step["reason"] += " ⚠️ This file is flagged as high-risk — be careful when modifying it."

            return {**base, "collaboration_status": "refined"}
        except Exception as e:
            logger.warning(f"OnboardingAgent.refine failed: {e}")
            return {**base, "collaboration_status": "error", "collaboration_error": str(e)}

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error("[OnboardingAgent] failed repo=%s: %s", repo_id, e, exc_info=True)
            return {"status": "error", "error": str(e), "summary": "Onboarding analysis failed."}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        repo = db.get(Repository, repo_id)
        if not repo:
            return {"status": "error", "summary": "Repository not found."}

        # Get all files sorted by inbound dependency count (most depended-on = most important)
        # Use target_ref (string path references) for fan-in
        fan_in_rows = db.execute(
            select(DependencyEdge.target_ref, func.count(DependencyEdge.id).label("cnt"))
            .where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.target_ref.isnot(None),
            )
            .group_by(DependencyEdge.target_ref)
            .order_by(func.count(DependencyEdge.id).desc())
            .limit(30)
        ).all()
        fan_in_map = {row[0]: row[1] for row in fan_in_rows}

        # Get entrypoint files via EntrypointService
        from app.services.entrypoint_service import EntrypointService
        ep_result = EntrypointService(db).detect_entrypoints(repo_id, limit=50)
        entrypoints = [
            db.get(File, ep["file_id"]) 
            for ep in ep_result.get("candidate_entrypoints", [])[:5]
            if ep.get("file_id")
        ]
        entrypoints = [f for f in entrypoints if f is not None]

        # Get config files
        configs = db.scalars(
            select(File)
            .where(
                File.repository_id == repo_id,
                File.file_kind == "config",
                File.is_generated.is_(False),
            )
            .limit(5)
        ).all()

        # Get model/schema files
        models = db.scalars(
            select(File)
            .where(
                File.repository_id == repo_id,
                File.file_kind == "source",
                File.path.ilike("%model%"),
                File.is_generated.is_(False),
            )
            .limit(8)
        ).all()
        if not models:
            models = db.scalars(
                select(File)
                .where(
                    File.repository_id == repo_id,
                    File.file_kind == "source",
                    File.path.ilike("%schema%"),
                    File.is_generated.is_(False),
                )
                .limit(8)
            ).all()

        # Build a recommended reading path
        reading_path = []

        step = 1
        entrypoint_paths = {f.path for f in entrypoints}
        for f in list(entrypoints)[:2]:
            reading_path.append({
                "step": step,
                "label": "START HERE",
                "file": f.path,
                "reason": "This is the application entrypoint — reading it shows how the app bootstraps and what it wires together.",
            })
            step += 1

        # Most-imported source file (not entrypoint, not config) = core utility
        for path, cnt in fan_in_rows[:5]:
            if path not in entrypoint_paths and cnt > 2:
                reading_path.append({
                    "step": step,
                    "label": "CORE DEPENDENCY",
                    "file": path,
                    "reason": f"Imported by {cnt} modules — understanding this file unlocks most of the codebase.",
                })
                step += 1
                break

        for f in list(models)[:2]:
            reading_path.append({
                "step": step,
                "label": "INSPECT THE DATA LAYER",
                "file": f.path,
                "reason": "This model/schema file defines the data structures — understanding it reveals how the application stores and validates information.",
            })
            step += 1

        for f in list(configs)[:1]:
            reading_path.append({
                "step": step,
                "label": "UNDERSTAND CONFIGURATION",
                "file": f.path,
                "reason": "Configuration file — shows how the app is parameterized for different environments.",
            })
            step += 1

        # Add high fan-in files not yet in path
        in_path = {item["file"] for item in reading_path}
        for path, cnt in fan_in_rows[:15]:
            if path not in in_path and cnt >= 3 and step <= 8:
                reading_path.append({
                    "step": step,
                    "label": "EXPLORE FURTHER",
                    "file": path,
                    "reason": f"High-importance file with {cnt} inbound dependencies.",
                })
                in_path.add(path)
                step += 1

        if not reading_path:
            summary = "Not enough structural data to generate onboarding path. Re-index the repository."
        else:
            first_file = reading_path[0]["file"].split("/")[-1] if reading_path else "unknown"
            summary = (
                f"Onboarding path generated with {len(reading_path)} steps. "
                f"Start at: {first_file}."
            )

        return {
            "status": "completed",
            "summary": summary,
            "reading_path": reading_path,
            "entrypoint_count": len(entrypoints),
            "model_count": len(models),
            "config_count": len(configs),
        }
