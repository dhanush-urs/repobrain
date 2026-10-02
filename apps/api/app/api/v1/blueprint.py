"""
blueprint.py — Evidence-Backed Repository Reconstruction Engine API

GET  /api/v1/repos/{repo_id}/blueprint               — fetch cached blueprint
POST /api/v1/repos/{repo_id}/blueprint/generate      — generate / regenerate (evidence-backed)
POST /api/v1/repos/{repo_id}/blueprint/regenerate    — alias for generate
POST /api/v1/repos/{repo_id}/blueprint/validate      — validate blueprint evidence standards

GET  /api/v1/repos/{repo_id}/blueprint/apis          — API specification only
GET  /api/v1/repos/{repo_id}/blueprint/models        — data models only
GET  /api/v1/repos/{repo_id}/blueprint/workflows     — workflows only
GET  /api/v1/repos/{repo_id}/blueprint/risks         — risk analysis only
GET  /api/v1/repos/{repo_id}/blueprint/gaps          — gap analysis only
GET  /api/v1/repos/{repo_id}/blueprint/confidence    — confidence report only
GET  /api/v1/repos/{repo_id}/blueprint/rebuild-prompt — rebuild prompts only
GET  /api/v1/repos/{repo_id}/blueprint/export/json   — full blueprint as JSON

NOTE: In-memory cache is used for blueprint results. In multi-worker deployments,
consider Redis or distributed cache for consistency.
"""
from __future__ import annotations

import json
import logging
import threading
from functools import lru_cache
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.repository import Repository
from app.schemas.blueprint import (
    BlueprintFullResponse,
    BlueprintGenerateRequest,
    BlueprintSubSectionResponse,
    BlueprintValidationConfig,
    BlueprintValidationResult,
)
from app.services.blueprint_service import BlueprintService
from app.services.blueprint_validator import BlueprintValidator, validate_blueprint

logger = logging.getLogger(__name__)
router = APIRouter(tags=["blueprint"])

# In-memory cache with LRU eviction to prevent memory leaks
# Max 100 entries, approx 10MB per blueprint = 1GB max memory
_blueprint_cache: Dict[str, Dict] = {}
_active_generations: set[str] = set()
_active_lock = threading.Lock()


@lru_cache(maxsize=100)
def _get_cached_blueprint_lru(repo_id: str) -> bool:
    """LRU cache wrapper for tracking access."""
    return True


def _get_cached_blueprint(repo_id: str) -> Optional[Dict]:
    """Get cached blueprint or None if not cached."""
    return _blueprint_cache.get(repo_id)


def _set_cached_blueprint(repo_id: str, blueprint: Dict) -> None:
    """Cache blueprint result with LRU tracking."""
    _blueprint_cache[repo_id] = blueprint
    _get_cached_blueprint_lru(repo_id)  # Update LRU
    # Evict oldest if over limit
    if len(_blueprint_cache) > 100:
        oldest_key = next(iter(_blueprint_cache))
        del _blueprint_cache[oldest_key]


def _clear_cached_blueprint(repo_id: str) -> None:
    """Clear cached blueprint for a repository."""
    _blueprint_cache.pop(repo_id, None)


def _get_repo_or_404(repo_id: str, db: Session) -> Repository:
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


def _get_cached_or_404(repo_id: str, section: Optional[str] = None) -> Any:
    cached = _get_cached_blueprint(repo_id)
    if not cached:
        raise HTTPException(
            status_code=404,
            detail="Blueprint not generated yet. POST to /blueprint/generate first.",
        )
    if section:
        return cached.get(section, {})
    return cached


# ============================================================================
# Request/Response Models for API
# ============================================================================

class GenerateRequest(BaseModel):
    """Request to generate blueprint."""
    selected_entrypoint: Optional[str] = None
    generation_mode: str = "evidence_backed"
    include_llm_enhancement: bool = True


class ValidateRequest(BaseModel):
    """Request to validate blueprint."""
    min_verifiable_coverage: float = 0.8
    min_overall_confidence: int = 50


# ============================================================================
# Core endpoints
# ============================================================================

@router.get("/repos/{repo_id}/blueprint", response_model=BlueprintFullResponse)
def get_blueprint(repo_id: str, db: Session = Depends(get_db)):
    """Return cached full blueprint."""
    _get_repo_or_404(repo_id, db)
    return _get_cached_or_404(repo_id)


@router.post("/repos/{repo_id}/blueprint/generate", response_model=BlueprintFullResponse)
def generate_blueprint(
    repo_id: str,
    request: GenerateRequest = GenerateRequest(),
    db: Session = Depends(get_db),
):
    """Generate (or regenerate) the full reconstruction blueprint from RepositoryBrain."""
    repo = _get_repo_or_404(repo_id, db)
    if not hasattr(repo, "default_branch") or not repo.default_branch:
        raise HTTPException(status_code=409, detail="Repository has not been fully ingested yet.")

    with _active_lock:
        if repo_id in _active_generations:
            raise HTTPException(status_code=429, detail="Blueprint generation is already in progress.")
        _active_generations.add(repo_id)

    try:
        service = BlueprintService(db)
        blueprint = service.generate(
            repo,
            selected_entrypoint=request.selected_entrypoint,
            generation_mode=request.generation_mode,
            include_llm_enhancement=request.include_llm_enhancement,
        )
        _set_cached_blueprint(repo_id, blueprint)
        return blueprint
    except Exception as exc:
        logger.exception("Blueprint generation failed for repo %s", repo_id)
        raise HTTPException(status_code=500, detail=f"Blueprint generation failed: {exc}")
    finally:
        with _active_lock:
            _active_generations.discard(repo_id)


@router.post("/repos/{repo_id}/blueprint/regenerate", response_model=BlueprintFullResponse)
def regenerate_blueprint(
    repo_id: str,
    request: GenerateRequest = GenerateRequest(),
    db: Session = Depends(get_db),
):
    """Alias for generate — clears cache and rebuilds."""
    _clear_cached_blueprint(repo_id)
    return generate_blueprint(repo_id, request, db)


@router.post("/repos/{repo_id}/blueprint/validate", response_model=BlueprintValidationResult)
def validate_blueprint_endpoint(
    repo_id: str,
    request: ValidateRequest = ValidateRequest(),
    db: Session = Depends(get_db),
):
    """Validate cached blueprint against evidence-backed standards."""
    _get_repo_or_404(repo_id, db)
    cached = _get_cached_blueprint(repo_id)
    if not cached:
        raise HTTPException(
            status_code=404,
            detail="Blueprint not generated yet. POST to /blueprint/generate first.",
        )

    # Parse cached blueprint
    blueprint = BlueprintFullResponse.model_validate(cached)

    # Validate with custom config
    config = BlueprintValidationConfig(
        min_verifiable_coverage=request.min_verifiable_coverage,
        min_overall_confidence=request.min_overall_confidence,
    )
    validator = BlueprintValidator(config)
    return validator.validate(blueprint)


# ============================================================================
# Sub-section endpoints (all require blueprint to exist)
# ============================================================================

@router.get("/repos/{repo_id}/blueprint/apis", response_model=BlueprintSubSectionResponse)
def get_blueprint_apis(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(
        repo_id=repo_id,
        section="apis",
        data=_get_cached_or_404(repo_id, "api_architecture"),
    )


@router.get("/repos/{repo_id}/blueprint/models", response_model=BlueprintSubSectionResponse)
def get_blueprint_models(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(
        repo_id=repo_id,
        section="models",
        data=_get_cached_or_404(repo_id, "data_models"),
    )


@router.get("/repos/{repo_id}/blueprint/workflows", response_model=BlueprintSubSectionResponse)
def get_blueprint_workflows(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(
        repo_id=repo_id,
        section="workflows",
        data=_get_cached_or_404(repo_id, "core_workflows"),
    )


@router.get("/repos/{repo_id}/blueprint/risks", response_model=BlueprintSubSectionResponse)
def get_blueprint_risks(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(
        repo_id=repo_id,
        section="risks",
        data=_get_cached_or_404(repo_id, "repository_risks"),
    )


@router.get("/repos/{repo_id}/blueprint/gaps", response_model=BlueprintSubSectionResponse)
def get_blueprint_gaps(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(
        repo_id=repo_id,
        section="gaps",
        data=_get_cached_or_404(repo_id, "gap_analysis"),
    )


@router.get("/repos/{repo_id}/blueprint/confidence", response_model=BlueprintSubSectionResponse)
def get_blueprint_confidence(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(
        repo_id=repo_id,
        section="confidence",
        data=_get_cached_or_404(repo_id, "confidence_report"),
    )


@router.get("/repos/{repo_id}/blueprint/rebuild-prompt", response_model=BlueprintSubSectionResponse)
def get_blueprint_rebuild_prompt(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(
        repo_id=repo_id,
        section="rebuild_prompt",
        data=_get_cached_or_404(repo_id, "rebuild_prompts"),
    )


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