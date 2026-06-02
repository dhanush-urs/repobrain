"""
blueprint.py — Repository Reconstruction Engine API

GET  /api/v1/repos/{repo_id}/blueprint               — fetch cached blueprint
POST /api/v1/repos/{repo_id}/blueprint/generate      — generate / regenerate
POST /api/v1/repos/{repo_id}/blueprint/regenerate    — alias for generate

GET  /api/v1/repos/{repo_id}/blueprint/apis          — API specification only
GET  /api/v1/repos/{repo_id}/blueprint/models        — data models only
GET  /api/v1/repos/{repo_id}/blueprint/workflows     — workflows only
GET  /api/v1/repos/{repo_id}/blueprint/risks         — risk analysis only
GET  /api/v1/repos/{repo_id}/blueprint/gaps          — gap analysis only
GET  /api/v1/repos/{repo_id}/blueprint/confidence    — confidence report only
GET  /api/v1/repos/{repo_id}/blueprint/rebuild-prompt — rebuild prompts only
GET  /api/v1/repos/{repo_id}/blueprint/export/json   — full blueprint as JSON
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.repository import Repository
from app.services.blueprint_service import BlueprintService

logger = logging.getLogger(__name__)
router = APIRouter(tags=["blueprint"])

# In-memory cache keyed by repo_id
_blueprint_cache: dict[str, dict] = {}


def _get_repo_or_404(repo_id: str, db: Session) -> Repository:
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


def _get_cached_or_404(repo_id: str, section: str | None = None):
    if repo_id not in _blueprint_cache:
        raise HTTPException(
            status_code=404,
            detail="Blueprint not generated yet. POST to /blueprint/generate first.",
        )
    bp = _blueprint_cache[repo_id]
    if section:
        return bp.get(section, {})
    return bp


# ---------------------------------------------------------------------------
# Core endpoints
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/blueprint")
def get_blueprint(repo_id: str, db: Session = Depends(get_db)):
    """Return cached full blueprint."""
    _get_repo_or_404(repo_id, db)
    return _get_cached_or_404(repo_id)


@router.post("/repos/{repo_id}/blueprint/generate")
def generate_blueprint(repo_id: str, db: Session = Depends(get_db)):
    """Generate (or regenerate) the full reconstruction blueprint."""
    repo = _get_repo_or_404(repo_id, db)
    if not hasattr(repo, "default_branch"):
        raise HTTPException(status_code=409, detail="Repository has not been fully ingested yet.")
    try:
        service = BlueprintService(db)
        blueprint = service.generate(repo)
        _blueprint_cache[repo_id] = blueprint
        return blueprint
    except Exception as exc:
        logger.exception("Blueprint generation failed for repo %s", repo_id)
        raise HTTPException(status_code=500, detail=f"Blueprint generation failed: {exc}")


@router.post("/repos/{repo_id}/blueprint/regenerate")
def regenerate_blueprint(repo_id: str, db: Session = Depends(get_db)):
    """Alias for generate — clears cache and rebuilds."""
    _blueprint_cache.pop(repo_id, None)
    return generate_blueprint(repo_id, db)


# ---------------------------------------------------------------------------
# Sub-section endpoints (all require blueprint to exist)
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/blueprint/apis")
def get_blueprint_apis(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return {"repo_id": repo_id, "apis": _get_cached_or_404(repo_id, "api_specification")}


@router.get("/repos/{repo_id}/blueprint/models")
def get_blueprint_models(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return {"repo_id": repo_id, "data_models": _get_cached_or_404(repo_id, "data_models")}


@router.get("/repos/{repo_id}/blueprint/workflows")
def get_blueprint_workflows(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return {"repo_id": repo_id, "workflows": _get_cached_or_404(repo_id, "core_workflows")}


@router.get("/repos/{repo_id}/blueprint/risks")
def get_blueprint_risks(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return {"repo_id": repo_id, "risks": _get_cached_or_404(repo_id, "repository_risks")}


@router.get("/repos/{repo_id}/blueprint/gaps")
def get_blueprint_gaps(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return {"repo_id": repo_id, "gaps": _get_cached_or_404(repo_id, "gap_analysis")}


@router.get("/repos/{repo_id}/blueprint/confidence")
def get_blueprint_confidence(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return {"repo_id": repo_id, "confidence": _get_cached_or_404(repo_id, "confidence_report")}


@router.get("/repos/{repo_id}/blueprint/rebuild-prompt")
def get_blueprint_rebuild_prompt(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return {"repo_id": repo_id, "rebuild_prompts": _get_cached_or_404(repo_id, "rebuild_prompts")}


@router.get("/repos/{repo_id}/blueprint/export/json")
def export_blueprint_json(repo_id: str, db: Session = Depends(get_db)):
    """Download full blueprint as JSON file."""
    _get_repo_or_404(repo_id, db)
    bp = _get_cached_or_404(repo_id)
    content = json.dumps(bp, indent=2, default=str)
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="blueprint-{repo_id}.json"'},
    )
