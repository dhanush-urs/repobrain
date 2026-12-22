"""
blueprint.py — Evidence-Backed Repository Reconstruction Engine API (PostgreSQL persistent).

GET  /api/v1/repos/{repo_id}/blueprint                 — fetch persisted blueprint (supports ?allow_empty=true)
POST /api/v1/repos/{repo_id}/blueprint/generate        — generate / regenerate & persist
POST /api/v1/repos/{repo_id}/blueprint/regenerate      — clear persisted blueprint & rebuild
POST /api/v1/repos/{repo_id}/blueprint/validate        — validate persisted blueprint
GET  /api/v1/repos/{repo_id}/blueprint/apis            — API specification only
GET  /api/v1/repos/{repo_id}/blueprint/models          — data models only
GET  /api/v1/repos/{repo_id}/blueprint/workflows       — workflows only
GET  /api/v1/repos/{repo_id}/blueprint/risks           — risk analysis only
GET  /api/v1/repos/{repo_id}/blueprint/gaps            — gap analysis only
GET  /api/v1/repos/{repo_id}/blueprint/confidence      — confidence report only
GET  /api/v1/repos/{repo_id}/blueprint/rebuild-prompt  — rebuild prompts only
GET  /api/v1/repos/{repo_id}/blueprint/export/json     — full blueprint as JSON
GET  /api/v1/repos/{repo_id}/blueprint/export/markdown — full blueprint as Markdown
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.blueprint import Blueprint
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.models.repository import Repository
from app.schemas.blueprint import (
    BlueprintFullResponse,
    BlueprintSubSectionResponse,
    BlueprintValidationConfig,
    BlueprintValidationResult,
)
from app.services.blueprint_service import BlueprintService
from app.services.blueprint_validator import BlueprintValidator
from app.utils.path_utils import sanitize_user_text
from app.utils.time import utc_now

logger = logging.getLogger(__name__)
router = APIRouter(tags=["blueprint"])

BLUEPRINT_ANALYSIS_VERSION = "2"

_active_generations: set[str] = set()
_active_lock = threading.Lock()


def _current_commit_sha(db: Session, repo_id: str) -> Optional[str]:
    snap = db.scalars(
        select(RepoSnapshot)
        .where(RepoSnapshot.repository_id == repo_id)
        .order_by(RepoSnapshot.created_at.desc())
        .limit(1)
    ).first()
    if snap and snap.commit_sha:
        return snap.commit_sha
    return None


def invalidate_blueprint(db: Session, repo_id: str) -> None:
    """Mark any stored blueprint stale (or remove mismatch) after repository reindexing."""
    record = db.query(Blueprint).filter(Blueprint.repository_id == repo_id).first()
    if not record:
        return
    latest_sha = _current_commit_sha(db, repo_id)
    if record.commit_sha != latest_sha or record.analysis_version != BLUEPRINT_ANALYSIS_VERSION:
        record.status = "stale"
    else:
        record.status = "stale"
    db.flush()


def _load_stored_blueprint(db: Session, repo_id: str) -> tuple[Optional[Blueprint], Optional[Dict[str, Any]], bool]:
    record = db.query(Blueprint).filter(Blueprint.repository_id == repo_id).first()
    if not record or not record.result_json:
        return None, None, False
    try:
        data = json.loads(record.result_json)
        if not isinstance(data, dict):
            return record, None, False
    except Exception:
        logger.warning("Corrupt blueprint JSON for repo %s", repo_id)
        return record, None, False

    current_sha = _current_commit_sha(db, repo_id)
    is_stale = (
        record.status == "stale"
        or record.analysis_version != BLUEPRINT_ANALYSIS_VERSION
        or (current_sha is not None and record.commit_sha is not None and record.commit_sha != current_sha)
    )
    data["commit_sha"] = record.commit_sha
    data["analysis_version"] = record.analysis_version
    data["stale"] = is_stale
    data["persistence_status"] = "stale" if is_stale else record.status
    return record, data, is_stale


def _save_blueprint(db: Session, repo_id: str, blueprint: Dict[str, Any]) -> Dict[str, Any]:
    commit_sha = _current_commit_sha(db, repo_id)
    now = utc_now()
    enriched = dict(blueprint)
    enriched["commit_sha"] = commit_sha
    enriched["analysis_version"] = BLUEPRINT_ANALYSIS_VERSION
    enriched["stale"] = False
    enriched["persistence_status"] = "completed"
    serialized = json.dumps(enriched, default=str)

    record = db.query(Blueprint).filter(Blueprint.repository_id == repo_id).first()
    if not record:
        record = Blueprint(
            repository_id=repo_id,
            commit_sha=commit_sha,
            analysis_version=BLUEPRINT_ANALYSIS_VERSION,
            status="completed",
            generation_mode=enriched.get("generation_mode"),
            llm_model=(enriched.get("llm_status") or {}).get("model") if isinstance(enriched.get("llm_status"), dict) else None,
            result_json=serialized,
            generated_at=now,
        )
        db.add(record)
    else:
        record.commit_sha = commit_sha
        record.analysis_version = BLUEPRINT_ANALYSIS_VERSION
        record.status = "completed"
        record.generation_mode = enriched.get("generation_mode")
        record.llm_model = (enriched.get("llm_status") or {}).get("model") if isinstance(enriched.get("llm_status"), dict) else None
        record.result_json = serialized
        record.generated_at = now
    db.commit()
    return enriched


def _clear_stored_blueprint(db: Session, repo_id: str) -> None:
    db.query(Blueprint).filter(Blueprint.repository_id == repo_id).delete()
    db.commit()


def _get_repo_or_404(repo_id: str, db: Session) -> Repository:
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


def _get_stored_or_404(db: Session, repo_id: str, section: Optional[str] = None) -> Any:
    _, data, _ = _load_stored_blueprint(db, repo_id)
    if not data:
        raise HTTPException(
            status_code=404,
            detail="Blueprint not generated yet. POST to /blueprint/generate first.",
        )
    if section:
        return data.get(section, {})
    return data


def _blueprint_to_markdown(bp: Dict[str, Any]) -> str:
    ro = bp.get("repository_overview") or {}
    arch = bp.get("architecture_analysis") or {}
    ts = bp.get("technology_stack") or {}
    conf = (bp.get("confidence_report") or {}).get("overall", 0)
    lines = [
        f"# Blueprint: {ro.get('type') or 'Repository'}",
        "",
        f"> Generated: {bp.get('generated_at', '')} | Commit: `{bp.get('commit_sha') or 'unknown'}` | Version: `{bp.get('analysis_version', BLUEPRINT_ANALYSIS_VERSION)}` | Confidence: {conf}%",
        "",
        "## Repository Overview",
        str(ro.get("description") or ""),
        "",
        f"**Type:** {ro.get('type') or 'Unknown'} ({ro.get('type_confidence', 0)}%)",
        "",
        "## Architecture",
        f"**Pattern:** {arch.get('primary_pattern') or 'Unknown'} — {arch.get('description') or ''}",
        "",
        "## Technology Stack",
    ]
    for k, v in ts.items():
        if isinstance(v, list) and v:
            names = [str(i.get("name")) for i in v if isinstance(i, dict) and i.get("name")]
            if names:
                lines.append(f"- **{k}:** {', '.join(names)}")
    lines.extend(["", "## Core Workflows"])
    for wf in (bp.get("core_workflows") or []):
        if isinstance(wf, dict):
            lines.append(f"- **{wf.get('name') or 'Workflow'}**: {wf.get('description') or ''}")
    apis = bp.get("api_architecture") or []
    lines.extend(["", f"## API Specification ({len(apis)} endpoints)"])
    for api in apis:
        if isinstance(api, dict):
            lines.append(f"- `{api.get('method', '')} {api.get('path', '')}` — {api.get('purpose') or ''}")
    return sanitize_user_text("\n".join(lines))


# ============================================================================
# Request/Response Models
# ============================================================================

class GenerateRequest(BaseModel):
    selected_entrypoint: Optional[str] = None
    generation_mode: str = "evidence_backed"
    include_llm_enhancement: bool = True


class ValidateRequest(BaseModel):
    min_verifiable_coverage: float = 0.8
    min_overall_confidence: int = 50


# ============================================================================
# Core endpoints
# ============================================================================

@router.get("/repos/{repo_id}/blueprint")
def get_blueprint(
    repo_id: str,
    allow_empty: bool = Query(default=False, description="Return HTTP 200 {status: 'empty', blueprint: null} instead of 404"),
    db: Session = Depends(get_db),
):
    """Return persistently stored blueprint (survives restarts; reports staleness after reindex)."""
    _get_repo_or_404(repo_id, db)
    _, data, is_stale = _load_stored_blueprint(db, repo_id)
    if not data:
        if allow_empty:
            return {"repo_id": repo_id, "status": "empty", "stale": False, "blueprint": None}
        raise HTTPException(
            status_code=404,
            detail="Blueprint not generated yet. POST to /blueprint/generate first.",
        )
    if allow_empty:
        return {
            "repo_id": repo_id,
            "status": "stale" if is_stale else "completed",
            "stale": is_stale,
            "commit_sha": data.get("commit_sha"),
            "analysis_version": data.get("analysis_version"),
            "blueprint": data,
        }
    return data


@router.post("/repos/{repo_id}/blueprint/generate")
def generate_blueprint(
    repo_id: str,
    request: GenerateRequest = GenerateRequest(),
    db: Session = Depends(get_db),
):
    """Generate (or regenerate) and persistently store the full reconstruction blueprint."""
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
        return _save_blueprint(db, repo_id, blueprint)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Blueprint generation failed for repo %s", repo_id)
        raise HTTPException(status_code=500, detail="Blueprint generation failed. Please retry.")
    finally:
        with _active_lock:
            _active_generations.discard(repo_id)


@router.post("/repos/{repo_id}/blueprint/regenerate")
def regenerate_blueprint(
    repo_id: str,
    request: GenerateRequest = GenerateRequest(),
    db: Session = Depends(get_db),
):
    """Delete persisted blueprint and rebuild cleanly."""
    _get_repo_or_404(repo_id, db)
    _clear_stored_blueprint(db, repo_id)
    return generate_blueprint(repo_id, request, db)


@router.post("/repos/{repo_id}/blueprint/validate", response_model=BlueprintValidationResult)
def validate_blueprint_endpoint(
    repo_id: str,
    request: ValidateRequest = ValidateRequest(),
    db: Session = Depends(get_db),
):
    """Validate persisted blueprint against evidence-backed standards."""
    _get_repo_or_404(repo_id, db)
    cached = _get_stored_or_404(db, repo_id)
    blueprint = BlueprintFullResponse.model_validate(cached)
    config = BlueprintValidationConfig(
        min_verifiable_coverage=request.min_verifiable_coverage,
        min_overall_confidence=request.min_overall_confidence,
    )
    validator = BlueprintValidator(config)
    return validator.validate(blueprint)


# ============================================================================
# Sub-section endpoints
# ============================================================================

@router.get("/repos/{repo_id}/blueprint/apis", response_model=BlueprintSubSectionResponse)
def get_blueprint_apis(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(repo_id=repo_id, section="apis", data=_get_stored_or_404(db, repo_id, "api_architecture"))


@router.get("/repos/{repo_id}/blueprint/models", response_model=BlueprintSubSectionResponse)
def get_blueprint_models(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(repo_id=repo_id, section="models", data=_get_stored_or_404(db, repo_id, "data_models"))


@router.get("/repos/{repo_id}/blueprint/workflows", response_model=BlueprintSubSectionResponse)
def get_blueprint_workflows(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(repo_id=repo_id, section="workflows", data=_get_stored_or_404(db, repo_id, "core_workflows"))


@router.get("/repos/{repo_id}/blueprint/risks", response_model=BlueprintSubSectionResponse)
def get_blueprint_risks(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(repo_id=repo_id, section="risks", data=_get_stored_or_404(db, repo_id, "repository_risks"))


@router.get("/repos/{repo_id}/blueprint/gaps", response_model=BlueprintSubSectionResponse)
def get_blueprint_gaps(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(repo_id=repo_id, section="gaps", data=_get_stored_or_404(db, repo_id, "gap_analysis"))


@router.get("/repos/{repo_id}/blueprint/confidence", response_model=BlueprintSubSectionResponse)
def get_blueprint_confidence(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(repo_id=repo_id, section="confidence", data=_get_stored_or_404(db, repo_id, "confidence_report"))


@router.get("/repos/{repo_id}/blueprint/rebuild-prompt", response_model=BlueprintSubSectionResponse)
def get_blueprint_rebuild_prompt(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    return BlueprintSubSectionResponse(repo_id=repo_id, section="rebuild_prompt", data=_get_stored_or_404(db, repo_id, "rebuild_prompts"))


@router.get("/repos/{repo_id}/blueprint/export/json")
def export_blueprint_json(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    bp = _get_stored_or_404(db, repo_id)
    content = json.dumps(bp, indent=2, default=str)
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="blueprint-{repo_id}.json"'},
    )


@router.get("/repos/{repo_id}/blueprint/export/markdown")
def export_blueprint_markdown(repo_id: str, db: Session = Depends(get_db)):
    _get_repo_or_404(repo_id, db)
    bp = _get_stored_or_404(db, repo_id)
    content = _blueprint_to_markdown(bp)
    return Response(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="blueprint-{repo_id}.md"'},
    )
