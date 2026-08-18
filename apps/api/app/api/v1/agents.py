"""
agents.py — Multi-Agent Repo Intelligence API endpoints.

POST /api/v1/repos/{repo_id}/agents/run  — trigger analysis
GET  /api/v1/repos/{repo_id}/agents      — get latest result
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.agent_result import AgentResult
from app.db.models.repository import Repository
from app.utils.time import utc_now

logger = logging.getLogger(__name__)

router = APIRouter(tags=["agents"])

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


def _get_or_create_record(db: Session, repo_id: str) -> AgentResult:
    """Get existing agent result record or create a new one."""
    record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
    if not record:
        record = AgentResult(repository_id=repo_id, status="idle")
        db.add(record)
        db.commit()
        db.refresh(record)
    return record


def _run_analysis_background(repo_id: str) -> None:
    """Background task: run all agents and persist result."""
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        # Capture previous score as a plain Python value BEFORE any DB modification
        # SQLAlchemy identity map means record and _existing are the same object —
        # we must extract the raw string value immediately.
        previous_score: int | None = None
        previous_generated_at: str | None = None
        try:
            _existing = db.query(AgentResult).filter(
                AgentResult.repository_id == repo_id,
            ).first()
            if _existing:
                # Extract raw string value NOW before any modification
                _raw_json: str | None = _existing.result_json
                _raw_generated = _existing.generated_at
                if _raw_json:
                    _prev_data = json.loads(_raw_json)
                    previous_score = _prev_data.get("coordinator", {}).get("health_score")
                    previous_generated_at = (
                        _raw_generated.isoformat() if _raw_generated else None
                    )
        except Exception:
            pass

        # Mark as running (AFTER extracting previous score)
        record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
        if not record:
            record = AgentResult(repository_id=repo_id, status="running")
            db.add(record)
        else:
            record.status = "running"
            record.result_json = None  # This also clears _existing.result_json (same object)
        db.commit()

        # Run orchestrator
        from app.agents.agent_orchestrator import AgentOrchestrator
        orchestrator = AgentOrchestrator(db)
        result = orchestrator.run(repo_id)

        # Inject evolution tracking using the captured previous score
        logger.info(f"[agents] Evolution: previous_score={previous_score}, repo={repo_id}")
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
        elif result.get("confidence_evolution", {}).get("has_previous") is False:
            result["confidence_evolution"] = {
                "has_previous": False,
                "message": "First analysis run — no previous data to compare.",
            }

        # Persist result
        record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
        if record:
            # Check for failed or timed out agents to determine if partial
            has_error = False
            for agent_result in result.get("agents_v2", {}).values():
                if agent_result.get("status") in ("error", "timeout"):
                    has_error = True
                    break
            for agent_result in result.get("agents", {}).values():
                if agent_result.get("status") in ("error", "timeout"):
                    has_error = True
                    break

            record.status = "partial" if has_error else "completed"
            record.result_json = json.dumps(result)
            record.llm_used = result.get("coordinator", {}).get("llm_used", False)
            record.llm_model = result.get("coordinator", {}).get("llm_model")
            record.generated_at = utc_now()
            db.commit()

        logger.info(f"Agent analysis completed for repo {repo_id}")

    except Exception as e:
        logger.error(f"Agent analysis failed for repo {repo_id}: {e}", exc_info=True)
        try:
            record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
            if record:
                record.status = "failed"
                record.result_json = json.dumps({
                    "status": "failed",
                    "error": str(e),
                    "agents": {"architecture": {}, "flow": {}, "risk": {}, "test": {}},
                    "coordinator": {
                        "summary": "Analysis failed.",
                        "insights": [],
                        "recommendations": [],
                        "health_score": None,
                        "health_label": None,
                    },
                    "generated_at": utc_now().isoformat(),
                })
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


@router.post("/repos/{repo_id}/agents/run", status_code=202)
def run_agents(
    repo_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Trigger multi-agent analysis for a repository.
    Runs asynchronously — poll GET /agents for results.
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # Check if already running
    record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
    if record and record.status == "running":
        # Check if it has been running for more than 5 minutes (stuck)
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc)
        
        # We don't have an explicitly updated timestamp, but generated_at might be old or null
        # Actually, let's just let the user force restart if they click it again after 3 minutes.
        # The frontend poll timeout is 3 minutes (180000ms).
        # We can just ignore the 'running' state check if we want to allow force restarts.
        # But a safer approach:
        # Instead of completely blocking, we can just start it anyway if forced, or check time.
        # Since we don't track start_time, let's just reset if it's "running".
        pass # Allow force restart by falling through

    # Create/update record to running state
    # Do NOT clear result_json here — the background task reads it for evolution tracking
    if not record:
        record = AgentResult(repository_id=repo_id, status="running")
        db.add(record)
    else:
        record.status = "running"
        # Keep result_json intact — background task will read it before clearing
    db.commit()

    # Dispatch background task
    background_tasks.add_task(_run_analysis_background, repo_id)

    return {
        "repo_id": repo_id,
        "status": "running",
        "message": "Multi-agent analysis started. Poll GET /agents for results.",
    }


@router.get("/repos/{repo_id}/agents")
def get_agents(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Get latest multi-agent analysis result for a repository.
    Returns cached result if available, otherwise idle state.
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    record = db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()

    if not record:
        return {
            "repo_id": repo_id,
            **_EMPTY_RESULT,
        }

    if record.status in ("idle", "running"):
        base = {
            "repo_id": repo_id,
            "status": record.status,
        }
        if record.result_json:
            try:
                data = json.loads(record.result_json)
                base.update(data)
            except Exception:
                pass
        
        # Merge missing from _EMPTY_RESULT
        for k, v in _EMPTY_RESULT.items():
            if k not in base:
                base[k] = v
        
        return base

    if record.status in ("failed", "partial") and record.result_json:
        try:
            data = json.loads(record.result_json)
            # Ensure status matches the DB
            data["status"] = record.status
            return {"repo_id": repo_id, **data}
        except Exception:
            pass
        return {"repo_id": repo_id, "status": record.status, **_EMPTY_RESULT}

    if record.result_json:
        try:
            data = json.loads(record.result_json)
            return {"repo_id": repo_id, **data}
        except Exception as e:
            logger.error(f"Failed to parse agent result JSON for repo {repo_id}: {e}")

    return {"repo_id": repo_id, **_EMPTY_RESULT}
