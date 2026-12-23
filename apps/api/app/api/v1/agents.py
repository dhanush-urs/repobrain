"""
agents.py — Multi-Agent Repo Intelligence API endpoints.

POST /api/v1/repos/{repo_id}/agents/run     — trigger analysis (supports objective/anchors)
POST /api/v1/repos/{repo_id}/agents/cancel  — cancel an in-flight analysis
POST /api/v1/repos/{repo_id}/agents/retry   — retry using previous objective/anchors
GET  /api/v1/repos/{repo_id}/agents         — get latest result (with stale-running recovery)
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.agent_result import AgentResult
from app.db.models.repository import Repository
from app.utils.path_utils import sanitize_repo_path, sanitize_user_text
from app.utils.time import utc_now

logger = logging.getLogger(__name__)

router = APIRouter(tags=["agents"])

AGENT_ANALYSIS_VERSION = "2026.12.v8"

# Active run registry (repo_id -> {"run_id", "cancel_event", "started_at", "objective", "anchors", "include_llm"})
_ACTIVE_LOCK = threading.Lock()
_ACTIVE_RUNS: dict[str, dict[str, Any]] = {}
_STALE_RUNNING_SECONDS = 210.0
_ORPHAN_RUNNING_SECONDS = 30.0

_EMPTY_RESULT = {
    "status": "idle",
    "agents": {
        "architecture": {},
        "flow": {},
        "risk": {},
        "test": {},
        "documentation": {},
        "refactor": {},
        "onboarding": {},
    },
    "coordinator": {
        "summary": "",
        "insights": [],
        "recommendations": [],
        "health_score": None,
        "health_label": None,
    },
    "generated_at": None,
}


class AgentRunRequest(BaseModel):
    objective: str | None = Field(default=None, max_length=2000)
    anchors: list[str] = Field(default_factory=list, max_length=20)
    force: bool = False
    include_llm: bool = True


def _sanitize_payload(repo_id: str, obj: Any) -> Any:
    if isinstance(obj, str):
        return sanitize_user_text(obj, repo_id=repo_id)
    if isinstance(obj, list):
        return [_sanitize_payload(repo_id, x) for x in obj]
    if isinstance(obj, dict):
        return {
            k: (sanitize_repo_path(v, repo_id=repo_id) if (k == "file" and isinstance(v, str)) else _sanitize_payload(repo_id, v))
            for k, v in obj.items()
        }
    return obj


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _run_analysis_worker(
    repo_id: str,
    run_id: str,
    cancel_event: threading.Event,
    objective: str | None,
    anchors: list[str],
    include_llm: bool,
) -> None:
    """Daemon thread worker: runs orchestrator and persists honest final status."""
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        previous_score: int | None = None
        previous_generated_at: str | None = None
        try:
            _existing = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
            if _existing and _existing.result_json:
                _prev_data = json.loads(_existing.result_json)
                previous_score = _prev_data.get("coordinator", {}).get("health_score")
                previous_generated_at = _existing.generated_at.isoformat() if _existing.generated_at else None
        except Exception:
            pass

        started_iso = utc_now().isoformat()
        record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
        if not record:
            record = AgentResult(repository_id=repo_id, status="running")
            db.add(record)
        record.status = "running"
        record.result_json = json.dumps({
            "run_id": run_id,
            "objective": objective,
            "anchors": anchors,
            "include_llm": include_llm,
            "started_at": started_iso,
            "progress": {"total_agents": 8, "completed_agents": 0, "failed_agents": 0, "running_agents": []},
        })
        db.commit()

        from app.agents.agent_orchestrator import AgentOrchestrator
        orchestrator = AgentOrchestrator(db)
        result = orchestrator.run(
            repo_id,
            objective=objective,
            anchors=anchors,
            cancel_event=cancel_event,
            run_id=run_id,
            include_llm=include_llm,
            total_timeout=150.0,
        )

        # Evolution tracking
        if previous_score is not None:
            current_score = result.get("coordinator", {}).get("health_score")
            if current_score is not None:
                delta = current_score - previous_score
                if delta > 5:
                    trend, msg = "improved", f"Confidence improved: {previous_score}% → {current_score}% (+{delta})"
                elif delta < -5:
                    trend, msg = "declined", f"Confidence declined: {previous_score}% → {current_score}% ({delta})"
                else:
                    trend, msg = "stable", f"Confidence stable: {previous_score}% → {current_score}% ({delta:+d})"
                result["confidence_evolution"] = {
                    "has_previous": True,
                    "previous_score": previous_score,
                    "current_score": current_score,
                    "delta": delta,
                    "trend": trend,
                    "message": msg,
                    "previous_run_at": previous_generated_at,
                }

        # Ignore stale write if superseded by a newer run
        with _ACTIVE_LOCK:
            active = _ACTIVE_RUNS.get(repo_id)
            if active and active["run_id"] != run_id:
                logger.info(f"[agents] Discarding superseded run {run_id} for repo {repo_id}")
                return

        result["run_id"] = run_id
        result["include_llm"] = include_llm
        result["analysis_version"] = AGENT_ANALYSIS_VERSION
        final_status = result.get("status", "failed")
        if cancel_event.is_set() and final_status not in ("cancelled",):
            final_status = "cancelled"
            result["status"] = "cancelled"

        record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
        if record:
            record.status = final_status
            record.result_json = json.dumps(_sanitize_payload(repo_id, result))
            record.llm_used = bool(result.get("coordinator", {}).get("llm_used", False))
            record.llm_model = result.get("coordinator", {}).get("llm_model")
            record.generated_at = utc_now()
            db.commit()

        logger.info(f"Agent analysis finished for repo {repo_id} run={run_id} status={final_status}")

    except Exception as e:
        logger.error(f"Agent analysis failed for repo {repo_id}: {e}", exc_info=True)
        try:
            with _ACTIVE_LOCK:
                active = _ACTIVE_RUNS.get(repo_id)
                if active and active["run_id"] != run_id:
                    return
            record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
            if record:
                record.status = "failed"
                record.result_json = json.dumps({
                    "run_id": run_id,
                    "status": "failed",
                    "objective": objective,
                    "anchors": anchors,
                    "include_llm": include_llm,
                    "error": sanitize_user_text(str(e), repo_id=repo_id),
                    "agents": {},
                    "agents_v2": {},
                    "coordinator": {
                        "summary": "Analysis failed.",
                        "insights": [],
                        "recommendations": [],
                        "health_score": None,
                        "health_label": None,
                    },
                    "generated_at": utc_now().isoformat(),
                })
                record.generated_at = utc_now()
                db.commit()
        except Exception:
            pass
    finally:
        with _ACTIVE_LOCK:
            active = _ACTIVE_RUNS.get(repo_id)
            if active and active["run_id"] == run_id:
                _ACTIVE_RUNS.pop(repo_id, None)
        db.close()


def _schedule_run(
    db: Session,
    repo_id: str,
    *,
    objective: str | None = None,
    anchors: list[str] | None = None,
    force: bool = False,
    include_llm: bool = True,
) -> dict[str, Any]:
    clean_anchors = [a.strip() for a in (anchors or []) if a and a.strip()][:20]
    with _ACTIVE_LOCK:
        existing = _ACTIVE_RUNS.get(repo_id)
        if existing and not force:
            return {
                "repo_id": repo_id,
                "run_id": existing["run_id"],
                "status": "running",
                "message": "Multi-agent analysis is already running. Poll GET /agents for progress.",
            }
        if existing:
            existing["cancel_event"].set()
        run_id = uuid.uuid4().hex
        cancel_event = threading.Event()
        _ACTIVE_RUNS[repo_id] = {
            "run_id": run_id,
            "cancel_event": cancel_event,
            "started_at": time.monotonic(),
            "objective": objective,
            "anchors": clean_anchors,
            "include_llm": include_llm,
        }

    started_iso = utc_now().isoformat()
    record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
    initial_payload = {
        "run_id": run_id,
        "status": "running",
        "objective": objective,
        "anchors": clean_anchors,
        "include_llm": include_llm,
        "started_at": started_iso,
        "progress": {"total_agents": 8, "completed_agents": 0, "failed_agents": 0, "running_agents": []},
    }
    if not record:
        record = AgentResult(repository_id=repo_id, status="running", result_json=json.dumps(initial_payload))
        db.add(record)
    else:
        record.status = "running"
        record.result_json = json.dumps(initial_payload)
    db.commit()

    worker = threading.Thread(
        target=_run_analysis_worker,
        args=(repo_id, run_id, cancel_event, objective, clean_anchors, include_llm),
        name=f"agents-{repo_id[:8]}-{run_id[:6]}",
        daemon=True,
    )
    worker.start()

    return {
        "repo_id": repo_id,
        "run_id": run_id,
        "status": "running",
        "objective": objective,
        "anchors": clean_anchors,
        "message": "Multi-agent analysis started. Poll GET /agents for results.",
    }


@router.post("/repos/{repo_id}/agents/run", status_code=202)
def run_agents(
    repo_id: str,
    payload: AgentRunRequest | None = Body(default=None),
    db: Session = Depends(get_db),
):
    """Trigger multi-agent analysis for a repository with optional objective/anchors."""
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    req = payload or AgentRunRequest()
    return _schedule_run(
        db,
        repo_id,
        objective=req.objective,
        anchors=req.anchors,
        force=req.force,
        include_llm=req.include_llm,
    )


@router.post("/repos/{repo_id}/agents/cancel", status_code=200)
def cancel_agents(repo_id: str, db: Session = Depends(get_db)):
    """Cancel an in-flight multi-agent analysis run."""
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    cancelled_run_id: str | None = None
    with _ACTIVE_LOCK:
        active = _ACTIVE_RUNS.pop(repo_id, None)
        if active:
            cancelled_run_id = active["run_id"]
            active["cancel_event"].set()

    record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
    if record and record.status == "running":
        prev: dict[str, Any] = {}
        try:
            if record.result_json:
                prev = json.loads(record.result_json)
        except Exception:
            pass
        prev["status"] = "cancelled"
        prev["error"] = "Cancelled by user."
        prev["generated_at"] = utc_now().isoformat()
        record.status = "cancelled"
        record.result_json = json.dumps(prev)
        record.generated_at = utc_now()
        db.commit()
        return {"repo_id": repo_id, "run_id": cancelled_run_id or prev.get("run_id"), "status": "cancelled"}

    return {"repo_id": repo_id, "run_id": cancelled_run_id, "status": record.status if record else "idle"}


@router.post("/repos/{repo_id}/agents/retry", status_code=202)
def retry_agents(
    repo_id: str,
    payload: AgentRunRequest | None = Body(default=None),
    db: Session = Depends(get_db),
):
    """Retry multi-agent analysis, reusing the previous objective/anchors unless overridden."""
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    prev_obj: str | None = None
    prev_anchors: list[str] = []
    prev_llm: bool = True
    record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
    if record and record.result_json:
        try:
            prev = json.loads(record.result_json)
            prev_obj = prev.get("objective")
            prev_anchors = prev.get("anchors") or []
            if "include_llm" in prev:
                prev_llm = bool(prev.get("include_llm"))
        except Exception:
            pass

    req = payload or AgentRunRequest(objective=prev_obj, anchors=prev_anchors, force=True, include_llm=prev_llm)
    return _schedule_run(
        db,
        repo_id,
        objective=req.objective if req.objective is not None else prev_obj,
        anchors=req.anchors if req.anchors else prev_anchors,
        force=True,
        include_llm=req.include_llm,
    )


@router.get("/repos/{repo_id}/agents")
def get_agents(repo_id: str, db: Session = Depends(get_db)):
    """Get latest multi-agent analysis result with automatic stale-running recovery."""
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
    if not record:
        return {"repo_id": repo_id, **_EMPTY_RESULT}

    data: dict[str, Any] = {}
    if record.result_json:
        try:
            parsed = json.loads(record.result_json)
            if isinstance(parsed, dict):
                data = parsed
        except Exception as e:
            logger.error(f"Failed to parse agent result JSON for repo {repo_id}: {e}")

    # Automatic stale-running timeout recovery (survives API restarts and stuck threads)
    if record.status == "running":
        with _ACTIVE_LOCK:
            is_tracked = repo_id in _ACTIVE_RUNS
            elapsed_mono = (time.monotonic() - _ACTIVE_RUNS[repo_id]["started_at"]) if is_tracked else None
        started_dt = _parse_iso(data.get("started_at")) or record.generated_at
        elapsed_wall = (datetime.now(timezone.utc) - started_dt).total_seconds() if started_dt else _STALE_RUNNING_SECONDS + 1

        if (is_tracked and elapsed_mono is not None and elapsed_mono > _STALE_RUNNING_SECONDS) or (
            not is_tracked and elapsed_wall > _ORPHAN_RUNNING_SECONDS
        ):
            with _ACTIVE_LOCK:
                active = _ACTIVE_RUNS.pop(repo_id, None)
                if active:
                    active["cancel_event"].set()
            record.status = "timed_out"
            data["status"] = "timed_out"
            data["error"] = "Previous agent run was interrupted or exceeded timeout. Click Retry to run again."
            data["generated_at"] = utc_now().isoformat()
            record.result_json = json.dumps(data)
            record.generated_at = utc_now()
            db.commit()

    stored_ver = data.get("analysis_version")
    is_stale = bool(record.status in ("completed", "partial") and stored_ver != AGENT_ANALYSIS_VERSION)
    merged = {
        "repo_id": repo_id,
        **_EMPTY_RESULT,
        **data,
        "status": record.status,
        "analysis_version": stored_ver,
        "current_analysis_version": AGENT_ANALYSIS_VERSION,
        "is_stale": is_stale,
    }
    return _sanitize_payload(repo_id, merged)
