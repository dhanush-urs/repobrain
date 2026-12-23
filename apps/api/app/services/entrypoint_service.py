"""
entrypoint_service.py — Production entrypoint detection backed by CanonicalIntelligenceService.

Never selects logs, generated data/JSON artifacts, tests, or debug scripts as production entrypoints.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class EntrypointService:
    def __init__(self, db: Session):
        self.db = db

    def detect_entrypoints(
        self,
        repository_id: str,
        archetype: str = "generic_codebase",
        limit: int = 200,
    ) -> dict[str, Any]:
        try:
            from app.services.canonical_intelligence import build_canonical_intelligence
            ci = build_canonical_intelligence(self.db, repository_id)
            ep = ci.get("entrypoints") or {}
            cands = ep.get("candidates") or []
            primary = ep.get("primary_entrypoint")
            return {
                "primary_entrypoint": primary,
                "candidate_entrypoints": cands[:5],
                "backend_entrypoints": ep.get("backend_entrypoints") or [],
                "frontend_entrypoints": ep.get("frontend_entrypoints") or [],
                "analysis_quality": "high" if primary and primary.get("confidence") == "high" else ("medium" if cands else "low"),
            }
        except Exception as e:
            logger.error("Entrypoint detection failed for repo %s: %s", repository_id, e)
            return {"primary_entrypoint": None, "candidate_entrypoints": [], "analysis_quality": "low"}
