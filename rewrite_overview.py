import re
import sys

with open("apps/api/app/services/overview_insights_service.py", "r") as f:
    content = f.read()

# We need to replace `TECHNOLOGY_MAPPING` and `_detect_stack_with_primary`.
# Since the whole file is just these mappings and this function, we can replace the entire file!

new_code = """
\"\"\"
overview_insights_service.py — Aggregated repository overview intelligence.

Probabilistic dynamic inference model replacing static hardcoded rules.
\"\"\"

from __future__ import annotations
import logging
from collections import defaultdict
from pathlib import Path
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.db.models.file import File
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)

class OverviewInsightsService:
    def __init__(self, db: Session):
        self.db = db

    def get_overview(self, repository_id: str) -> dict:
        total_files = self.db.scalar(
            select(func.count(File.id))
            .where(File.repository_id == repository_id, File.is_generated.is_(False), File.is_vendor.is_(False))
        ) or 0

        lang_rows = self.db.execute(
            select(File.language, func.count(File.id))
            .where(File.repository_id == repository_id, File.is_generated.is_(False), File.is_vendor.is_(False))
            .group_by(File.language)
            .order_by(func.count(File.id).desc())
        ).all()

        languages = [{"name": lang or "Unknown", "files": count} for lang, count in lang_rows[:12]]

        stack, primary_framework, architecture_mode = self._detect_stack_with_primary(repository_id)

        return {
            "totalFiles": total_files,
            "primaryFramework": primary_framework,
            "languages": languages,
            "stack": stack,
            "architectureMode": architecture_mode,
        }

    def _detect_stack_with_primary(self, repository_id: str) -> tuple[dict[str, list[dict]], str | None, str]:
        # We fetch detected frameworks from repository which was computed probabilistically during ingestion
        repo = self.db.get(Repository, repository_id)
        if not repo:
            return {}, None, "unknown"
            
        detected = repo.detected_frameworks or []
        
        # Probabilistic classification based on language mix and generic file structures
        stack = defaultdict(list)
        
        backend_score = 0
        frontend_score = 0
        infra_score = 0
        
        rows = self.db.execute(
            select(File.path, File.language)
            .where(File.repository_id == repository_id, File.is_generated.is_(False))
        ).all()
        
        exts = defaultdict(int)
        for r in rows:
            p = Path(r[0])
            exts[p.suffix.lower()] += 1
            if r[1]:
                lang = r[1].lower()
                if lang in ("python", "go", "java", "ruby", "php", "rust", "c++", "c"):
                    backend_score += 1
                if lang in ("javascript", "typescript", "html", "css", "vue", "svelte"):
                    frontend_score += 1
                if lang in ("dockerfile", "yaml", "hcl", "shell"):
                    infra_score += 1

        # Populate stack probabilistically
        if backend_score > 5:
            stack["Backend"].append({"name": "Backend Services", "confidence": min(1.0, backend_score / 50.0), "evidence": [f"{backend_score} backend files"]})
        if frontend_score > 5:
            stack["Frontend"].append({"name": "Web UI", "confidence": min(1.0, frontend_score / 50.0), "evidence": [f"{frontend_score} frontend files"]})
        if infra_score > 2:
            stack["Infra"].append({"name": "Infrastructure", "confidence": min(1.0, infra_score / 20.0), "evidence": [f"{infra_score} infra files"]})

        # Inject detected frameworks generically
        for fw in detected:
            fw_lower = fw.lower()
            if fw_lower in ("backend platform", "kernel / system software"):
                stack["Backend"].append({"name": fw, "confidence": 0.9, "evidence": ["Inferred from root detection"]})
            elif fw_lower == "frontend spa":
                stack["Frontend"].append({"name": fw, "confidence": 0.9, "evidence": ["Inferred from root detection"]})
            elif fw_lower == "distributed system":
                stack["Infra"].append({"name": fw, "confidence": 0.9, "evidence": ["Inferred from root detection"]})
            else:
                stack["Ecosystem"].append({"name": fw, "confidence": 0.8, "evidence": ["Manifest Inference"]})
                
        # Primary Framework
        primary = detected[0] if detected else None
        
        # Architecture Mode
        mode = "hybrid"
        if backend_score > frontend_score * 2: mode = "backend_service"
        elif frontend_score > backend_score * 2: mode = "frontend_app"
        elif backend_score > 0 and frontend_score > 0: mode = "fullstack"
        
        if infra_score > max(backend_score, frontend_score):
            mode = "infra"

        return dict(stack), primary, mode
"""

with open("apps/api/app/services/overview_insights_service.py", "w") as f:
    f.write(new_code)
print("Rewrote overview_insights_service.py")
