"""
self_heal.py — Self-Healing System API endpoints.

POST /repos/{id}/self-heal
  Diagnoses the repository's current state, computes a system health score,
  identifies specific failure modes, and triggers targeted recovery actions.

GET  /repos/{id}/system-health
  Returns a structured health report without triggering any recovery.

GET  /repos/{id}/score-breakdown
  Returns explainable score factors — WHY the score is what it is.

GET  /repos/{id}/limitations
  Returns honest system limitations panel.

Design:
  - Never crashes — all errors caught, always returns a valid response
  - Deterministic — no LLM, no external calls
  - Targeted — only re-runs the stages that actually failed
  - Explainable — every score deduction has a named factor and reason
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.file import File
from app.db.models.repository import Repository
from app.utils.time import utc_now

logger = logging.getLogger(__name__)

router = APIRouter(tags=["self-heal"])

# ---------------------------------------------------------------------------
# Health score thresholds
# ---------------------------------------------------------------------------

_GRAPH_DENSITY_GOOD   = 0.5
_GRAPH_DENSITY_SPARSE = 0.15   # unified threshold
_FLOW_CONF_HIGH       = 0.70
_FLOW_CONF_LOW        = 0.40
_TEST_RATIO_GOOD      = 0.20
_TEST_RATIO_LOW       = 0.05


# ---------------------------------------------------------------------------
# Diagnostic helpers
# ---------------------------------------------------------------------------

def _compute_system_health(repo_id: str, db: Session) -> dict:
    """
    Compute a 0–100 system health score from real DB signals.
    Returns structured health report with explainable score_factors.
    Never raises.
    """
    try:
        repo = db.get(Repository, repo_id)
        if not repo:
            return _empty_health(repo_id, "Repository not found")

        issues: list[str] = []
        signals: dict = {}
        score = 100
        # Explainability: track every deduction as a named factor
        score_factors: list[dict] = []

        def _deduct(name: str, impact: int, reason: str) -> None:
            nonlocal score
            score += impact  # impact is negative
            score_factors.append({"name": name, "impact": impact, "reason": reason})

        # ── 1. Indexing status ────────────────────────────────────────────────
        status = repo.status or "unknown"
        failure_type = repo.failure_type or None
        retry_count = repo.retry_count or 0

        if status == "failed":
            _deduct("indexing_failed", -40, f"Repository indexing failed ({failure_type or 'unknown error'})")
            if failure_type == "auth":
                issues.append("Authentication failed — GITHUB_TOKEN required for private repositories.")
            elif failure_type == "not_found":
                issues.append("Repository not found — check the URL or set GITHUB_TOKEN for private repos.")
            elif failure_type == "timeout":
                issues.append("Indexing timed out — network or resource issue during clone.")
            elif failure_type == "storage_error":
                issues.append("Storage permission error — /app/data/repos may not be writable.")
            else:
                issues.append(f"Indexing failed: {repo.last_error[:120] if repo.last_error else 'unknown error'}.")
        elif status in ("pending", "retrying"):
            _deduct("indexing_pending", -10, f"Repository is queued for indexing (status: {status})")
            issues.append(f"Repository is queued for indexing (status: {status}).")
        elif status in ("indexing", "parsing", "embedding"):
            _deduct("indexing_in_progress", -5, "Analysis pipeline is running")
        elif status == "indexed":
            _deduct("embeddings_missing", -15, "Files indexed but embeddings not generated")
            issues.append("Files indexed but embeddings not generated — semantic search unavailable.")

        signals["indexing_status"] = status
        signals["failure_type"] = failure_type
        signals["retry_count"] = retry_count

        # ── 2. File inventory ─────────────────────────────────────────────────
        file_count = db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repo_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
        ) or 0
        signals["file_count"] = file_count

        if file_count == 0 and status not in ("pending", "indexing", "retrying"):
            _deduct("no_files", -20, "No files indexed — repository may be empty")
            issues.append("No files indexed — repository may be empty or indexing did not complete.")

        # ── 3. Embedding coverage ─────────────────────────────────────────────
        chunk_count = db.scalar(
            select(func.count(EmbeddingChunk.id)).where(
                EmbeddingChunk.repository_id == repo_id
            )
        ) or 0
        signals["chunk_count"] = chunk_count

        if file_count > 0 and chunk_count == 0:
            _deduct("no_embeddings", -15, "Embedding step did not execute — Ask Repo unavailable")
            issues.append("Embedding step did not execute — Ask Repo and semantic search are unavailable.")
        elif file_count > 0:
            embed_ratio = chunk_count / max(file_count, 1)
            if embed_ratio < 0.3:
                _deduct("low_embedding_coverage", -8,
                        f"Low embedding coverage ({int(embed_ratio*100)}%) — some files not embedded")
                issues.append(f"Low embedding coverage ({int(embed_ratio*100)}%) — some files were not embedded.")

        # ── 4. Dependency graph ───────────────────────────────────────────────
        edge_count = db.scalar(
            select(func.count(DependencyEdge.id)).where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.source_file_id.isnot(None),
                DependencyEdge.target_file_id.isnot(None),
            )
        ) or 0
        signals["edge_count"] = edge_count

        graph_density = edge_count / max(file_count, 1)
        signals["graph_density"] = round(graph_density, 3)

        if file_count > 5 and edge_count == 0:
            _deduct("graph_empty", -20, "Dependency graph is empty — no file relationships detected")
            issues.append("Dependency graph is empty — re-index to build file relationship graph.")
        elif file_count > 5 and edge_count < 5:
            _deduct("graph_too_sparse", -15,
                    f"Only {edge_count} edges for {file_count} files — too sparse for analysis")
            issues.append(f"Dependency graph has only {edge_count} edges — too sparse for reliable analysis.")
        elif graph_density < _GRAPH_DENSITY_SPARSE and file_count > 5:
            _deduct("graph_sparse", -8,
                    f"Graph density {int(graph_density*100)}% < 15% threshold")
            issues.append(
                f"Dependency graph is sparse ({edge_count} edges / {file_count} files = "
                f"{int(graph_density*100)}% density) — graph-based features have limited accuracy."
            )

        # ── 5. Flow confidence ────────────────────────────────────────────────
        flow_confidence = 0.0
        flow_basis = "unknown"
        try:
            from app.db.models.agent_result import AgentResult
            agent_row = db.query(AgentResult).filter(
                AgentResult.repository_id == repo_id,
                AgentResult.status == "completed",
            ).first()
            if agent_row and agent_row.result_json:
                import json as _json
                agent_data = _json.loads(agent_row.result_json)
                flow_agent = agent_data.get("refined_agents", {}).get("flow") or \
                             agent_data.get("agents", {}).get("flow", {})
                flow_confidence = flow_agent.get("confidence", 0.0) or 0.0
                flow_basis = flow_agent.get("confidence_basis", "unknown")
        except Exception:
            pass

        signals["flow_confidence"] = round(flow_confidence, 2)
        signals["flow_basis"] = flow_basis

        if flow_basis in ("import", "inferred", "no_edges") and file_count > 0:
            _deduct("flow_basis_import", -8,
                    f"Flow derived from {flow_basis.replace('_', ' ')} only — runtime behavior not verified")
            issues.append(
                f"Execution flow is based on {flow_basis.replace('_', ' ')} signals only — "
                "runtime behavior is not verified."
            )
        elif flow_confidence < _FLOW_CONF_LOW and file_count > 0:
            _deduct("flow_low_confidence", -10,
                    f"Flow confidence {int(flow_confidence*100)}% < 40% threshold")
            issues.append(
                f"Execution flow confidence is low ({int(flow_confidence*100)}%) — "
                "flow analysis is based on limited signals."
            )
        elif flow_confidence < _FLOW_CONF_HIGH and file_count > 0:
            _deduct("flow_partial_confidence", -4,
                    f"Flow confidence {int(flow_confidence*100)}% < 70% threshold")
            issues.append(
                f"Execution flow is partially inferred ({int(flow_confidence*100)}% confidence)."
            )

        # ── 6. Test coverage ──────────────────────────────────────────────────
        test_count = db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repo_id,
                File.is_test.is_(True),
            )
        ) or 0
        source_count = db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repo_id,
                File.is_test.is_(False),
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
        ) or 0
        test_ratio = test_count / max(test_count + source_count, 1)
        signals["test_count"] = test_count
        signals["test_ratio"] = round(test_ratio, 3)

        if test_count == 0 and source_count > 5:
            _deduct("test_coverage_zero", -15,
                    "Zero test files — reliability cannot be verified automatically")
            issues.append("No test files detected — reliability cannot be verified automatically.")
        elif test_ratio < _TEST_RATIO_LOW and source_count > 10:
            _deduct("test_coverage_very_low", -8,
                    f"Test coverage {int(test_ratio*100)}% < 5% — most code untested")
            issues.append(f"Very low test coverage ({int(test_ratio*100)}%) — most code is untested.")
        elif test_ratio < _TEST_RATIO_GOOD and source_count > 10:
            _deduct("test_coverage_low", -4,
                    f"Test coverage {int(test_ratio*100)}% < 20% recommended threshold")
            issues.append(f"Test coverage is {int(test_ratio*100)}% — below recommended 20% threshold.")

        # ── Clamp and label ───────────────────────────────────────────────────
        score = max(0, min(100, score))
        if score >= 80:
            health_label = "good"
            health_color = "green"
        elif score >= 55:
            health_label = "fair"
            health_color = "yellow"
        else:
            health_label = "degraded"
            health_color = "red"

        # ── Truthful status ───────────────────────────────────────────────────
        if status == "failed" or file_count == 0:
            truthful_status = "incomplete"
        elif chunk_count == 0 and file_count > 0:
            truthful_status = "incomplete"
        elif edge_count < 10 or flow_confidence < 0.70:
            truthful_status = "degraded"
        else:
            truthful_status = "ready"

        signals["truthful_status"] = truthful_status

        # ── Explainability reasoning ──────────────────────────────────────────
        top_factors = sorted(score_factors, key=lambda f: f["impact"])[:3]
        if top_factors:
            factor_names = ", ".join(f["name"].replace("_", " ") for f in top_factors)
            reasoning = f"Score reduced by: {factor_names}."
        else:
            reasoning = "No significant issues detected."

        # ── Jarvis-tone status message ────────────────────────────────────────
        if status == "failed":
            jarvis_message = "System analysis incomplete. Recovery is required before features are available."
        elif status in ("indexing", "parsing", "embedding"):
            jarvis_message = "Analysis pipeline is running. Features will be available shortly."
        elif score >= 80:
            jarvis_message = "System analysis is complete and reliable. All features are operational."
        elif score >= 55:
            jarvis_message = "Analysis is partially complete. Some features may have reduced accuracy."
        else:
            jarvis_message = "Execution signals are partial. Reconstructing graph and flow data is recommended."

        return {
            "repo_id": repo_id,
            "health_score": score,
            "health_label": health_label,
            "health_color": health_color,
            "status": status,
            "issues": issues,
            "signals": signals,
            "score_factors": score_factors,
            "reasoning": reasoning,
            "jarvis_message": jarvis_message,
            "computed_at": utc_now().isoformat(),
        }

    except Exception as e:
        logger.error(f"_compute_system_health failed for {repo_id}: {e}", exc_info=True)
        return _empty_health(repo_id, str(e))


def _empty_health(repo_id: str, error: str) -> dict:
    return {
        "repo_id": repo_id,
        "health_score": 0,
        "health_label": "degraded",
        "health_color": "red",
        "status": "unknown",
        "issues": [error],
        "signals": {},
        "jarvis_message": "System health check failed. Please try again.",
        "computed_at": utc_now().isoformat(),
    }


def _determine_recovery_actions(health: dict, repo: Repository) -> list[dict]:
    """
    Decide which recovery actions to take based on health signals.
    Priority-based: only re-runs the stages that actually failed.
    Returns a list of action dicts with: action, reason, recovery_reason, priority.
    """
    actions = []
    signals = health.get("signals", {})
    status = health.get("status", "unknown")
    failure_type = signals.get("failure_type")

    # Terminal failures — no auto-recovery possible
    if failure_type in ("auth", "not_found"):
        return []

    # Full reindex needed
    if status == "failed" or signals.get("file_count", 0) == 0:
        actions.append({
            "action": "reindex",
            "reason": "Repository indexing failed or no files found",
            "recovery_reason": (
                f"Full re-index triggered because: status={status}, "
                f"files={signals.get('file_count', 0)}. "
                "This will re-clone, re-parse, and re-embed the repository."
            ),
            "priority": 1,
        })
        return actions  # reindex covers everything

    # Embedding missing — targeted embed only
    if signals.get("file_count", 0) > 0 and signals.get("chunk_count", 0) == 0:
        actions.append({
            "action": "embed",
            "reason": "Embedding step did not execute — semantic search unavailable",
            "recovery_reason": (
                f"Re-embedding triggered because: {signals.get('file_count', 0)} files exist "
                "but 0 embedding chunks found. "
                "Only the embedding stage will run — no re-clone or re-parse needed."
            ),
            "priority": 2,
        })

    # Graph sparse — targeted parse only
    edge_count = signals.get("edge_count", 0)
    file_count = signals.get("file_count", 0)
    graph_density = signals.get("graph_density", 0)
    if edge_count == 0 and file_count > 5:
        actions.append({
            "action": "parse",
            "reason": "Dependency graph is empty — re-parsing to rebuild relationships",
            "recovery_reason": (
                f"Semantic parse triggered because: graph has 0 edges for {file_count} files. "
                "Only the parse stage will run — symbols and dependency edges will be rebuilt."
            ),
            "priority": 3,
        })
    elif graph_density < _GRAPH_DENSITY_SPARSE and file_count > 5:
        actions.append({
            "action": "parse",
            "reason": f"Graph density {int(graph_density*100)}% < 15% threshold",
            "recovery_reason": (
                f"Semantic parse triggered because: graph density is {int(graph_density*100)}% "
                f"({edge_count} edges / {file_count} files), below the 15% threshold. "
                "Re-parsing will rebuild the dependency graph with improved edge extraction."
            ),
            "priority": 3,
        })

    # Low flow confidence — re-parse improves it
    flow_confidence = signals.get("flow_confidence", 0)
    flow_basis = signals.get("flow_basis", "unknown")
    if flow_confidence < _FLOW_CONF_LOW and file_count > 0:
        if not any(a["action"] == "parse" for a in actions):
            actions.append({
                "action": "parse",
                "reason": f"Flow confidence {int(flow_confidence*100)}% < 40% threshold",
                "recovery_reason": (
                    f"Semantic parse triggered because: flow confidence is {int(flow_confidence*100)}% "
                    f"(basis: {flow_basis}). "
                    "Re-parsing will improve symbol extraction and execution path analysis."
                ),
                "priority": 4,
            })

    return sorted(actions, key=lambda a: a["priority"])


def _run_self_heal_background(repo_id: str, actions: list[dict]) -> None:
    """Background task: execute recovery actions in priority order."""
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        repo = db.get(Repository, repo_id)
        if not repo:
            return

        results = []
        for action_item in actions:
            action = action_item["action"]
            try:
                if action == "reindex":
                    from app.services.job_service import JobService
                    from app.workers.tasks_ingest import index_repository
                    from app.workers.celery_app import celery_app

                    job_svc = JobService(db)
                    job = job_svc.create_job(
                        repository_id=repo_id,
                        job_type="index_repository",
                        status="queued",
                        message="Self-heal: full re-index triggered",
                    )
                    repo.status = "pending"
                    repo.retry_count = (repo.retry_count or 0) + 1
                    db.commit()
                    index_repository.apply_async(args=[repo_id, job.id], countdown=2)
                    results.append(f"reindex queued (job {job.id[:8]})")

                elif action == "embed":
                    from app.services.job_service import JobService
                    from app.workers.tasks_embed import embed_repository
                    from app.workers.celery_app import celery_app

                    job_svc = JobService(db)
                    job = job_svc.create_job(
                        repository_id=repo_id,
                        job_type="embed_repository",
                        status="queued",
                        message="Self-heal: embedding re-triggered",
                    )
                    repo.status = "embedding"
                    db.commit()
                    embed_repository.apply_async(args=[repo_id, job.id], countdown=2)
                    results.append(f"embed queued (job {job.id[:8]})")

                elif action == "parse":
                    from app.services.job_service import JobService
                    from app.workers.tasks_parse import parse_repository_semantics
                    from app.workers.celery_app import celery_app

                    job_svc = JobService(db)
                    job = job_svc.create_job(
                        repository_id=repo_id,
                        job_type="parse_repository_semantics",
                        status="queued",
                        message="Self-heal: semantic parse re-triggered",
                    )
                    repo.status = "parsing"
                    db.commit()
                    parse_repository_semantics.apply_async(args=[repo_id, job.id], countdown=2)
                    results.append(f"parse queued (job {job.id[:8]})")

            except Exception as e:
                logger.error(f"Self-heal action '{action}' failed for repo {repo_id}: {e}")
                results.append(f"{action} failed: {e}")

        logger.info(f"[SelfHeal] repo={repo_id} actions={results}")

    except Exception as e:
        logger.error(f"_run_self_heal_background failed for {repo_id}: {e}", exc_info=True)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/system-health")
def get_system_health(repo_id: str, db: Session = Depends(get_db)):
    """
    Compute and return a structured system health report for a repository.
    Read-only — does not trigger any recovery actions.
    Includes score_factors for explainability.
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    health = _compute_system_health(repo_id, db)
    actions = _determine_recovery_actions(health, repo)
    health["available_actions"] = [a["action"] for a in actions]
    health["can_self_heal"] = len(actions) > 0
    return health


@router.get("/repos/{repo_id}/score-breakdown")
def get_score_breakdown(repo_id: str, db: Session = Depends(get_db)):
    """
    Return explainable score breakdown — WHY the health score is what it is.

    Returns:
    {
      "score": 72,
      "factors": [
        {"name": "test_coverage_zero", "impact": -15, "reason": "Zero test files..."},
        {"name": "flow_basis_import",  "impact": -8,  "reason": "Flow derived from imports..."},
        ...
      ],
      "reasoning": "Score reduced by: test coverage zero, flow basis import",
      "recovery_actions": [...]
    }
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    health = _compute_system_health(repo_id, db)
    actions = _determine_recovery_actions(health, repo)

    return {
        "repo_id": repo_id,
        "score": health["health_score"],
        "health_label": health["health_label"],
        "factors": health.get("score_factors", []),
        "reasoning": health.get("reasoning", ""),
        "issues": health.get("issues", []),
        "recovery_actions": [
            {
                "action": a["action"],
                "recovery_reason": a.get("recovery_reason", a.get("reason", "")),
                "priority": a["priority"],
            }
            for a in actions
        ],
        "computed_at": health["computed_at"],
    }


@router.get("/repos/{repo_id}/limitations")
def get_system_limitations(repo_id: str, db: Session = Depends(get_db)):
    """
    Return honest system limitations panel.
    Explains what the system can and cannot do for this repository.
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    health = _compute_system_health(repo_id, db)
    signals = health.get("signals", {})
    flow_basis = signals.get("flow_basis", "unknown")
    edge_count = signals.get("edge_count", 0)
    file_count = signals.get("file_count", 0)
    chunk_count = signals.get("chunk_count", 0)

    # Build honest limitations based on actual data
    limitations = []
    capabilities = []

    # What the system CAN do
    if file_count > 0:
        capabilities.append(f"File inventory: {file_count} files indexed and browsable.")
    if chunk_count > 0:
        capabilities.append("Semantic search: Ask Repo can answer questions about the codebase.")
    if edge_count > 0:
        capabilities.append(f"Dependency graph: {edge_count} file relationships mapped.")
    if signals.get("flow_confidence", 0) >= 0.70:
        capabilities.append("Execution flow: High-confidence path tracing available.")

    # What the system CANNOT do (honest limitations)
    limitations.append(
        "Runtime execution is not observed — all analysis is based on static code signals."
    )
    if flow_basis in ("import", "inferred", "no_edges"):
        limitations.append(
            f"Execution flow is derived from {flow_basis.replace('_', ' ')} only — "
            "actual runtime call chains are not verified."
        )
    if signals.get("test_count", 0) == 0:
        limitations.append(
            "No test files detected — correctness of the codebase cannot be verified automatically."
        )
    if edge_count < 10:
        limitations.append(
            "Dependency graph is sparse — cross-file impact analysis has limited accuracy."
        )
    if chunk_count == 0:
        limitations.append(
            "No embeddings generated — semantic search and Ask Repo are unavailable."
        )

    # Always-present fundamental limitations
    limitations.append(
        "This system uses static analysis + partial inference. "
        "Dynamic behavior, runtime errors, and environment-specific issues are not detected."
    )
    limitations.append(
        "Analysis quality depends on indexing completeness. "
        "Re-indexing after code changes improves accuracy."
    )

    return {
        "repo_id": repo_id,
        "health_score": health["health_score"],
        "capabilities": capabilities,
        "limitations": limitations,
        "analysis_basis": {
            "flow_type": _classify_flow_type(flow_basis),
            "graph_coverage": f"{int(signals.get('graph_density', 0) * 100)}%",
            "embedding_coverage": (
                f"{int(chunk_count / max(file_count, 1) * 100)}%"
                if file_count > 0 else "0%"
            ),
            "test_coverage": f"{int(signals.get('test_ratio', 0) * 100)}%",
        },
        "disclaimer": (
            "RepoBrain uses static analysis, AST parsing, and heuristic inference. "
            "It does not execute code or observe runtime behavior. "
            "All confidence scores reflect data completeness, not algorithmic certainty."
        ),
        "computed_at": health["computed_at"],
    }


def _classify_flow_type(flow_basis: str) -> str:
    """Map flow_basis to a human-readable flow type label."""
    mapping = {
        "call_graph":  "VERIFIED_RUNTIME — derived from real method call relationships",
        "semantic":    "PARTIAL_TRACE — derived from semantic route/service/model edges",
        "import":      "STATIC_IMPORT — derived from compile-time import chains only",
        "inferred":    "INFERRED_RUNTIME — derived from naming heuristics, not actual calls",
        "no_edges":    "STRUCTURAL_ONLY — no dependency edges found, structural analysis only",
        "unknown":     "UNKNOWN — flow basis could not be determined",
    }
    return mapping.get(flow_basis, f"UNKNOWN ({flow_basis})")


@router.post("/repos/{repo_id}/self-heal", status_code=202)
def self_heal(
    repo_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Diagnose the repository, determine recovery actions, and trigger them.

    Returns immediately with the health report and list of actions triggered.
    Recovery runs asynchronously in the background.
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # Compute health
    health = _compute_system_health(repo_id, db)
    actions = _determine_recovery_actions(health, repo)

    if not actions:
        failure_type = health.get("signals", {}).get("failure_type")
        if failure_type in ("auth", "not_found"):
            return {
                **health,
                "recovery_triggered": False,
                "actions_triggered": [],
                "message": (
                    "Recovery is not possible automatically. "
                    f"This failure requires manual intervention: {health['issues'][0] if health['issues'] else 'see issues above'}."
                ),
            }
        if health["health_score"] >= 80:
            return {
                **health,
                "recovery_triggered": False,
                "actions_triggered": [],
                "message": "System is healthy. No recovery actions needed.",
            }
        return {
            **health,
            "recovery_triggered": False,
            "actions_triggered": [],
            "message": "No targeted recovery actions identified. Try a full re-index.",
        }

    # Dispatch recovery in background
    background_tasks.add_task(_run_self_heal_background, repo_id, actions)

    action_names = [a["action"] for a in actions]
    return {
        **health,
        "recovery_triggered": True,
        "actions_triggered": action_names,
        "message": (
            f"Recovery initiated: {', '.join(action_names)}. "
            "System will update automatically — check status in a few seconds."
        ),
    }
