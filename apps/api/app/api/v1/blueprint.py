"""
blueprint.py — Repo Blueprint Generator API

GET  /api/v1/repos/{repo_id}/blueprint          — fetch cached blueprint
POST /api/v1/repos/{repo_id}/blueprint/generate — generate (or regenerate) blueprint
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.repository import Repository
from app.services.blueprint_service import BlueprintService

logger = logging.getLogger(__name__)
router = APIRouter(tags=["blueprint"])

# Simple in-memory cache keyed by repo_id (sufficient for this feature)
_blueprint_cache: dict[str, dict] = {}


def _get_repo_or_404(repo_id: str, db: Session) -> Repository:
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


@router.get("/repos/{repo_id}/blueprint")
def get_blueprint(repo_id: str, db: Session = Depends(get_db)):
    """Return cached blueprint if available, else 404."""
    _get_repo_or_404(repo_id, db)

    if repo_id in _blueprint_cache:
        return _blueprint_cache[repo_id]

    raise HTTPException(
        status_code=404,
        detail="Blueprint not generated yet. POST to /blueprint/generate first.",
    )


@router.post("/repos/{repo_id}/blueprint/generate")
def generate_blueprint(repo_id: str, db: Session = Depends(get_db)):
    """Generate (or regenerate) a full architecture blueprint for the repo."""
    repo = _get_repo_or_404(repo_id, db)

    if not hasattr(repo, "default_branch"):
        raise HTTPException(
            status_code=409,
            detail="Repository has not been fully ingested yet.",
        )

    try:
        service = BlueprintService(db)
        blueprint = service.generate(repo)
        _blueprint_cache[repo_id] = blueprint
        return blueprint
    except Exception as exc:
        logger.exception("Blueprint generation failed for repo %s", repo_id)
        raise HTTPException(status_code=500, detail=f"Blueprint generation failed: {exc}")
