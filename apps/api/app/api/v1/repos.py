from __future__ import annotations

import logging
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.file import File
from app.db.models.repo_job import RepoJob
from app.db.models.repository import Repository
from app.schemas.repository import RepoCreateRequest, RepoListResponse, RepoResponse, _STAGE_LABELS
from app.services.job_service import JobService
from app.services.repository_service import RepositoryService, RepositoryExistsError
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)




def _get_languages_used(db: Session, repo_id: str) -> list[str]:
    """Return languages used in the repository, sorted by file count descending.
    Only counts files with a non-null, non-empty language field.
    Result is deterministic and entirely data-driven from indexed files.
    """
    rows = db.execute(
        select(File.language).where(
            File.repository_id == repo_id,
            File.language.isnot(None),
            File.language != "",
        )
    ).scalars().all()
    counts = Counter(lang.strip() for lang in rows if lang and lang.strip())
    # Return sorted by count desc, alphabetical for ties
    return [lang for lang, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


router = APIRouter(prefix="/repos", tags=["repos"])


@router.post("", response_model=RepoResponse, status_code=status.HTTP_202_ACCEPTED)
def create_repo(payload: RepoCreateRequest, db: Session = Depends(get_db)):
    repository_service = RepositoryService(db)
    job_service = JobService(db)

    try:
        repo = repository_service.create_repository(payload)
    except RepositoryExistsError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "status": "exists",
                "repository_id": e.repo.id,
                "full_name": getattr(e.repo, "full_name", None) or f"{getattr(e.repo, 'owner', '')}/{getattr(e.repo, 'name', '')}",
                "message": "Repository already indexed"
            }
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except (OperationalError, ProgrammingError):
        logger.exception("Database schema mismatch during repository creation")
        raise HTTPException(
            status_code=500,
            detail={
                "error_type": "schema_mismatch",
                "message": "Database schema is outdated. Migration required.",
            }
        )
    except Exception:
        logger.exception("Failed to persist repository")
        raise HTTPException(status_code=500, detail={"error_type": "database_error", "message": "Failed to create repository"})

    # Trigger initial indexing task immediately without BackgroundTasks
    try:
        from app.services.ask_repo_pipeline import invalidate_ask_cache
        from app.services.canonical_intelligence import invalidate_canonical_intelligence
        invalidate_ask_cache(repo_id)
        invalidate_canonical_intelligence(repo_id)
    except Exception:
        pass

    try:
        job = job_service.create_job(
            repository_id=repo.id,
            job_type="index_repository",
            status="queued",
            message="Repository indexing queued",
        )
        
        # Advance status to "indexing" immediately so the poller sees progress
        if repo.status == "connected":
            repo.status = "indexing"
            db.commit()

        from app.workers.tasks_ingest import index_repository
        from app.workers.celery_app import dispatch_task
        task = dispatch_task(index_repository, repo.id, job.id)
        
        job_service.update_task_id(job.id, task.id)
        logger.info("[create_repo] ingest task dispatched repo=%s job=%s task=%s", repo.id, job.id, getattr(task, "id", "?"))
    except Exception as e:
        logger.error("[create_repo] could not queue indexing task repo=%s: %s", repo.id, e, exc_info=True)
        # CRITICAL: mark as failed so the poller detects a terminal state
        repo.status = "failed"
        repo.last_error = f"Task dispatch failed ({type(e).__name__}): {str(e)[:500]}"
        repo.failure_type = "dispatch_error"
        if 'job' in locals():
            job.status = "failed"
            job.message = f"Failed to enqueue indexing task: {str(e)[:500]}"
        db.commit()

    return repo


@router.get("/{repo_id}/pipeline", include_in_schema=True)
def get_repo_pipeline_state(repo_id: str, db: Session = Depends(get_db)):
    """
    Returns the deterministic state of the repository's ingestion pipeline.
    """
    from app.services.pipeline_orchestrator import PipelineOrchestrator
    
    state = PipelineOrchestrator(db).get_pipeline_state(repo_id)
    if not state:
        raise HTTPException(status_code=404, detail="Pipeline run not found for repository")
        
    return state

@router.get("/{repo_id}/pipeline-debug", include_in_schema=False)
def get_repo_pipeline_debug(repo_id: str, db: Session = Depends(get_db)):
    """
    Returns granular pipeline state by querying the DB counts directly,
    independently of Celery state or Repository cached columns.
    """
    from sqlalchemy import select, func
    from app.db.models.file import File
    from app.db.models.symbol import Symbol
    from app.db.models.dependency_edge import DependencyEdge
    from app.services.pipeline_orchestrator import PipelineOrchestrator

    file_count = db.execute(select(func.count(File.id)).where(File.repository_id == repo_id)).scalar() or 0
    symbol_count = db.execute(select(func.count(Symbol.id)).where(Symbol.repository_id == repo_id)).scalar() or 0
    edge_count = db.execute(select(func.count(DependencyEdge.id)).where(DependencyEdge.repository_id == repo_id)).scalar() or 0

    # Files actually sent through AST parsing (parse_status = "parsed")
    parsed_count = db.execute(
        select(func.count(File.id)).where(File.repository_id == repo_id, File.parse_status == "parsed")
    ).scalar() or 0

    # Files eligible for parsing but not yet parsed
    content_extracted_count = db.execute(
        select(func.count(File.id)).where(File.repository_id == repo_id, File.parse_status == "content_extracted")
    ).scalar() or 0

    # Embedding chunks (may be None if EmbeddingChunk model/table not yet created)
    chunk_count = 0
    try:
        from app.db.models.embedding_chunk import EmbeddingChunk
        chunk_count = db.execute(select(func.count(EmbeddingChunk.id)).where(EmbeddingChunk.repository_id == repo_id)).scalar() or 0
    except Exception:
        pass

    run = PipelineOrchestrator(db).get_pipeline_state(repo_id)

    return {
        "repository_id": repo_id,
        "database_counts": {
            "files_persisted": file_count,
            "files_ast_parsed": parsed_count,
            "files_pending_parse": content_extracted_count,
            "symbols_persisted": symbol_count,
            "dependency_edges_persisted": edge_count,
            "embedding_chunks": chunk_count,
        },
        "pipeline_state": run
    }

@router.get("/debug", include_in_schema=False)
def debug_repo_state(db: Session = Depends(get_db)):
    """
    Returns exact DB state for all repos — file counts from files table, status, retry counts.
    Use this to diagnose total_files=0 without needing docker logs.
    Hit: GET http://localhost:8000/api/v1/repos/debug
    """
    from sqlalchemy import func as _func
    repos = db.execute(select(Repository)).scalars().all()
    repo_ids = [r.id for r in repos]

    # Live file counts from files table (authoritative)
    count_rows = db.execute(
        select(File.repository_id, _func.count(File.id).label("cnt"))
        .where(File.repository_id.in_(repo_ids))
        .group_by(File.repository_id)
    ).all() if repo_ids else []
    live_counts = {r[0]: r[1] for r in count_rows}

    result = []
    for repo in repos:
        live = live_counts.get(repo.id, 0)
        result.append({
            "id": repo.id,
            "name": repo.name,
            "status": repo.status,
            "cached_total_files": getattr(repo, "total_files", 0),
            "live_file_count": live,
            "mismatch": live != getattr(repo, "total_files", 0),
            "zombie_ready": repo.status == "ready" and live == 0,
            "retry_count": getattr(repo, "retry_count", 0),
            "failure_type": getattr(repo, "failure_type", None),
            "last_error": getattr(repo, "last_error", None),
        })

    zombies = [r for r in result if r["zombie_ready"]]
    # Terminal/success states: ready, embedded, degraded, failed, connected
    _DONE_STATUSES = {"ready", "failed", "embedded", "degraded", "connected"}
    return {
        "repos": result,
        "summary": {
            "total": len(result),
            "ready": sum(1 for r in result if r["status"] in ("ready", "embedded")),
            "zombie_ready": len(zombies),
            "stuck_running": sum(1 for r in result if r["status"] not in _DONE_STATUSES),
            "mismatched_counts": sum(1 for r in result if r["mismatch"]),
        }
    }


@router.post("/debug/force-watchdog", include_in_schema=False)
def force_watchdog(db: Session = Depends(get_db)):
    """
    Immediately trigger the watchdog scan (both Pass-1 stuck + Pass-2 zombie-ready).
    Use this to heal all zombie-ready repos without waiting 60s for beat.
    Hit: POST http://localhost:8000/api/v1/repos/debug/force-watchdog
    """
    from app.services.indexing_healer import run_watchdog
    result = run_watchdog(db)
    return result


@router.post("/debug/backfill-framework-hints", include_in_schema=False)
def backfill_framework_hints(db: Session = Depends(get_db)):
    """
    Backfill framework_hints for already-indexed repos using file basenames only.
    No filesystem access — operates purely on paths already in the DB.
    Use after deploying the ingest-time framework_hints injection.

    Hit: POST http://localhost:8000/api/v1/repos/debug/backfill-framework-hints
    """
    from app.services.ingestion_service import _CONFIG_HINTS, _ingest_framework_hints
    from pathlib import Path as _Path
    from sqlalchemy import update as _update

    # Collect all known config filenames to filter DB rows efficiently
    config_basenames = set(_CONFIG_HINTS.keys())

    updated = 0
    errors = 0
    try:
        # Load all file rows that are build/config kind and have no framework_hints yet
        rows = list(db.execute(
            select(File.id, File.path, File.content)
            .where(
                File.framework_hints.is_(None),
                File.file_kind.in_(["build", "config"]),
            )
            .limit(50000)  # safety cap
        ).all())

        for file_id, file_path, content in rows:
            basename = _Path(file_path).name
            if basename not in config_basenames and not file_path.endswith((".tf", ".hcl")):
                # Also catch .github/workflows paths
                if ".github" not in file_path and "nginx" not in file_path:
                    continue
            try:
                hints = _ingest_framework_hints(_Path(file_path), content)
                if hints:
                    db.execute(
                        _update(File)
                        .where(File.id == file_id)
                        .values(framework_hints=hints)
                    )
                    updated += 1
            except Exception as e:
                errors += 1
                logger.warning("backfill_framework_hints: file=%s error=%s", file_path, e)

        db.commit()
        logger.info("backfill_framework_hints: updated=%d errors=%d", updated, errors)
    except Exception as e:
        db.rollback()
        logger.error("backfill_framework_hints failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

    return {"updated": updated, "errors": errors, "message": f"Patched {updated} file rows with framework_hints."}



@router.get("", response_model=RepoListResponse)
def get_repos(db: Session = Depends(get_db)):
    repository_service = RepositoryService(db)
    repos = repository_service.list_repositories()

    repo_ids = [r.id for r in repos]
    manifests = repository_service.get_manifests(repo_ids)

    items = []
    for repo in repos:
        full_name = getattr(repo, "full_name", "") or ""
        owner = full_name.split("/")[0] if "/" in full_name else "unknown"
        manifest = manifests.get(repo.id, {})
        live_total = manifest.get("live_total", 0)
        # Suppress stale failure metadata for repos that are currently ready.
        # failure_type/last_error are audit fields from a prior failed attempt;
        # exposing them on a ready repo causes the frontend to render a recovery
        # panel incorrectly.
        is_ready = repo.status == "ready"
        items.append(RepoResponse(
            id=repo.id,
            repo_url=repo.repo_url,
            name=repo.name,
            owner=owner,
            default_branch=repo.default_branch or "main",
            status=repo.status,
            current_stage=_STAGE_LABELS.get(repo.status, repo.status),
            total_files=live_total,
            primary_language=getattr(repo, "primary_language", None),
            framework=getattr(repo, "detected_frameworks", None),
            languages_used=_get_languages_used(db, repo.id),
            created_at=repo.created_at,
            failure_type=None if is_ready else getattr(repo, "failure_type", None),
            last_error=None if is_ready else getattr(repo, "last_error", None),
            failure_reason=None if is_ready else getattr(repo, "last_error", None),
            retry_count=getattr(repo, "retry_count", 0),
        ))

    return RepoListResponse(items=items, total=len(items))




@router.get("/{repo_id}", response_model=RepoResponse)
def get_repo(repo_id: str, db: Session = Depends(get_db)):
    import time
    start_time = time.time()
    
    t0 = time.time()
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    database_lookup_ms = (time.time() - t0) * 1000

    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # ── Authoritative total_files: live DB count from Manifest ───────────────────
    manifest = repository_service.get_manifest(repo_id)
    total_files = manifest.get("live_total", getattr(repo, "total_files", 0) or 0)

    logger.info(
        "[get_repo] repo_id=%s status=%s total_files=%d",
        repo_id, repo.status, total_files,
    )

    # ── Self-heal: clear stale failure metadata for ready repos ──────────────
    # If a previous failed attempt left failure_type/last_error set and a later
    # run succeeded (status=ready), clear these fields now so they don't persist
    # indefinitely in the DB and surface incorrectly to clients.
    is_ready = repo.status == "ready"
    if is_ready and (getattr(repo, "failure_type", None) or getattr(repo, "last_error", None)):
        try:
            repo.failure_type = None
            repo.last_error = None
            db.commit()
        except Exception:
            db.rollback()

    # ── Zombie-heal: auto-promote stuck non-terminal repos ────────────────────
    # A repo is a zombie if it has been stuck in a non-terminal state for 30+
    # minutes AND already has files in the DB (pipeline completed but never
    # finalized status). Promote to "ready" so the frontend stops showing SCANNING.
    _NON_TERMINAL_STUCK = {"indexing", "scanning", "parsing", "cloning", "running", "retrying"}
    if repo.status in _NON_TERMINAL_STUCK and total_files > 0:
        from datetime import datetime, timezone
        _updated = getattr(repo, "updated_at", None)
        _age_minutes = (
            (datetime.now(timezone.utc) - _updated.replace(tzinfo=timezone.utc)).total_seconds() / 60
            if _updated else 999
        )
        if _age_minutes > 30:
            _old_status = repo.status
            try:
                repo.status = "ready"
                db.commit()
                is_ready = True
                logger.info(
                    "[zombie-heal] repo=%s promoted %s→ready (files=%d, age=%.0fm)",
                    repo_id, _old_status, total_files, _age_minutes,
                )
            except Exception:
                db.rollback()

    full_name = getattr(repo, "full_name", "") or ""
    owner = full_name.split("/")[0] if "/" in full_name else "unknown"
    
    t2 = time.time()
    languages_used = _get_languages_used(db, repo_id)
    intelligence_ms = (time.time() - t2) * 1000

    total_ms = (time.time() - start_time) * 1000
    logger.info("GET /repos/%s database_lookup_ms=%.2f intelligence_ms=%.2f total_ms=%.2f", repo_id, database_lookup_ms, intelligence_ms, total_ms)

    return RepoResponse(
        id=repo.id,
        repo_url=repo.repo_url,
        name=repo.name,
        owner=owner,
        default_branch=repo.default_branch or "main",
        status=repo.status,
        current_stage=_STAGE_LABELS.get(repo.status, repo.status),
        total_files=total_files,
        primary_language=getattr(repo, "primary_language", None),
        framework=getattr(repo, "detected_frameworks", None),
        languages_used=languages_used,
        created_at=repo.created_at,
        failure_type=None if is_ready else getattr(repo, "failure_type", None),
        last_error=None if is_ready else getattr(repo, "last_error", None),
        failure_reason=None if is_ready else getattr(repo, "last_error", None),
        retry_count=getattr(repo, "retry_count", 0),
    )


@router.delete("/{repo_id}", status_code=status.HTTP_200_OK)
def delete_repo(repo_id: str, db: Session = Depends(get_db)):
    """
    Safely delete a repository and all associated data:
    - Cancels in-flight Agents runs and active Celery indexing jobs.
    - Removes Neo4j nodes/edges scoped to repository_id (best-effort).
    - Removes Redis cache entries scoped to repository_id (best-effort).
    - Cascades deletion across PostgreSQL tables (files, symbols, edges,
      embeddings, blueprints, agent results, guided demos, intelligence, jobs).
    - Safely deletes the local cloned repository directory only if its realpath
      is strictly inside the configured repos root directory.
    """
    import os
    import shutil
    from pathlib import Path
    from sqlalchemy import delete as sa_delete, text
    from app.core.config import get_settings
    from app.db.models.repo_job import RepoJob

    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    local_path_raw = repo.local_path
    repo_name = repo.name

    # 1. Cancel active Agents run if any
    try:
        from app.api.v1.agents import _ACTIVE_LOCK, _ACTIVE_RUNS
        with _ACTIVE_LOCK:
            active = _ACTIVE_RUNS.pop(repo_id, None)
            if active:
                active["cancel_event"].set()
    except Exception:
        logger.debug("[delete_repo] agents cancellation skipped for %s", repo_id)

    # 2. Best-effort cancel active Celery indexing/embedding jobs
    try:
        active_jobs = db.scalars(
            select(RepoJob).where(
                RepoJob.repository_id == repo_id,
                RepoJob.status.in_(["queued", "running", "pending"]),
            )
        ).all()
        if active_jobs:
            from app.workers.celery_app import celery_app
            for job in active_jobs:
                if job.task_id:
                    try:
                        celery_app.control.revoke(job.task_id, terminate=False)
                    except Exception:
                        pass
                job.status = "cancelled"
                job.message = "Cancelled because repository was deleted"
            db.flush()
    except Exception:
        logger.debug("[delete_repo] celery revoke skipped for %s", repo_id)

    # 3. Best-effort Neo4j graph cleanup scoped strictly to repository_id
    neo4j_deleted = False
    try:
        from app.graph.neo4j_client import Neo4jClient
        nc = Neo4jClient()
        try:
            with nc.driver.session() as ns:
                ns.run(
                    "MATCH (n) WHERE n.repository_id = $rid OR n.repo_id = $rid DETACH DELETE n",
                    rid=repo_id,
                ).consume()
            neo4j_deleted = True
        finally:
            nc.close()
    except Exception:
        logger.debug("[delete_repo] neo4j cleanup skipped for %s", repo_id)

    # 4. Best-effort Redis cache cleanup scoped strictly to repo_id
    try:
        import redis as _redis
        r_url = get_settings().REDIS_URL
        if r_url:
            rc = _redis.from_url(r_url, socket_timeout=2)
            for pat in (f"*{repo_id}*",):
                for key in rc.scan_iter(match=pat, count=200):
                    rc.delete(key)
    except Exception:
        logger.debug("[delete_repo] redis cleanup skipped for %s", repo_id)

    # 4b. Invalidate in-process Ask Repo cache for this repository
    try:
        from app.services.ask_repo_pipeline import invalidate_ask_cache
        from app.services.canonical_intelligence import invalidate_canonical_intelligence
        invalidate_ask_cache(repo_id)
        invalidate_canonical_intelligence(repo_id)
    except Exception:
        pass

    # 5. Cascade-delete all PostgreSQL rows in one transaction with deadlock retry
    #    (active workers may concurrently update repositories / repo_jobs during delete)
    import time as _time
    from sqlalchemy.exc import OperationalError as _OperationalError

    last_db_err = None
    for attempt in range(4):
        try:
            # Canonical lock order: lock repositories row then execute SQL DELETE directly
            # so PostgreSQL's ON DELETE CASCADE constraints handle all child tables (prevents
            # SQLAlchemy ORM from attempting UPDATE child SET repository_id = NULL).
            row_exists = db.execute(
                text("SELECT id FROM repositories WHERE id = :rid FOR UPDATE"),
                {"rid": repo_id},
            ).fetchone()
            if row_exists is None:
                db.rollback()
                break
            db.execute(
                text("DELETE FROM repositories WHERE id = :rid"),
                {"rid": repo_id},
            )
            db.commit()
            last_db_err = None
            break
        except _OperationalError as exc:
            db.rollback()
            last_db_err = exc
            if attempt < 3:
                _time.sleep(0.25 * (attempt + 1))
                continue
        except Exception as exc:
            db.rollback()
            last_db_err = exc
            break
    if last_db_err is not None:
        logger.exception("[delete_repo] DB cascade delete failed for %s", repo_id, exc_info=last_db_err)
        raise HTTPException(status_code=500, detail="Failed to delete repository records.")

    # 6. Safely remove local cloned repository directory (realpath containment guard!)
    files_removed = False
    try:
        settings = get_settings()
        repos_root = Path(os.path.realpath(getattr(settings, "REPOS_DIR", None) or "/app/data/repos"))
        candidate_path = Path(local_path_raw) if local_path_raw else (repos_root / repo_id)
        real_candidate = Path(os.path.realpath(candidate_path))
        if (
            real_candidate != repos_root
            and repos_root in real_candidate.parents
            and real_candidate.name == repo_id
            and real_candidate.exists()
            and not candidate_path.is_symlink()
        ):
            shutil.rmtree(real_candidate)
            files_removed = True
    except Exception:
        logger.warning("[delete_repo] local clone cleanup failed for %s", repo_id, exc_info=True)

    logger.info(
        "[delete_repo] deleted repo=%s name=%s neo4j=%s files=%s",
        repo_id, repo_name, neo4j_deleted, files_removed,
    )
    return {
        "deleted": True,
        "repository_id": repo_id,
        "name": repo_name,
        "neo4j_cleaned": neo4j_deleted,
        "files_removed": files_removed,
    }



@router.post("/{repo_id}/reindex", status_code=status.HTTP_202_ACCEPTED)
def reindex_repo(repo_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Trigger a full re-index (clone → parse → embed → ready) for any repo regardless of current status."""
    repository_service = RepositoryService(db)
    job_service = JobService(db)

    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.services.ask_repo_pipeline import invalidate_ask_cache
        from app.services.canonical_intelligence import invalidate_canonical_intelligence
        invalidate_ask_cache(repo_id)
        invalidate_canonical_intelligence(repo_id)
    except Exception:
        pass

    try:
        job = job_service.create_job(
            repository_id=repo_id,
            job_type="index_repository",
            status="queued",
            message="Full re-index queued",
        )
        repo.status = "pending"
        db.commit()
        from app.workers.tasks_ingest import index_repository
        from app.workers.celery_app import dispatch_task
        task = dispatch_task(index_repository, repo_id, job.id)
        job_service.update_task_id(job.id, task.id)
        return {
            "job_id": job.id,
            "repo_id": repo_id,
            "status": "queued",
            "message": "Full re-index triggered. Status will transition: pending → indexing → ready.",
        }
    except Exception as e:
        logger.error(f"Could not enqueue reindex task: {e}", exc_info=True)
        raise HTTPException(status_code=503, detail="Task broker unavailable. Please try again later.")


@router.post("/{repo_id}/parse", status_code=status.HTTP_202_ACCEPTED)
def parse_repo(repo_id: str, db: Session = Depends(get_db)):
    repository_service = RepositoryService(db)
    # FIX: job_service was used but never instantiated — was `name 'job_service' is not defined`
    job_service = JobService(db)

    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.workers.tasks_parse import parse_repository_semantics
        from app.workers.celery_app import dispatch_task

        # Create job FIRST before setting status, so job record exists even if dispatch fails
        job = job_service.create_job(
            repository_id=repo_id,
            job_type="parse_repository_semantics",
            status="queued",
            message="Semantic parsing queued",
        )

        repo.status = "parsing"
        db.commit()

        task = dispatch_task(parse_repository_semantics, repo_id, job.id)
        job_service.update_task_id(job.id, task.id)

        return {
            "job_id": job.id,
            "task_id": str(task.id),
            "repo_id": repo_id,
            "status": "queued",
            "message": "Repository parse job triggered.",
        }
    except Exception as e:
        logger.error(f"Could not enqueue parse task: {e}", exc_info=True)
        # Try to recover status if job creation failed
        try:
            repo.status = "failed"
            db.commit()
        except Exception:
            pass
        raise HTTPException(status_code=503, detail=f"Task broker unavailable: {e}")


# ---------------------------------------------------------------------------
# Canonical file intelligence endpoint
# ---------------------------------------------------------------------------
# Returns per-file intelligence metadata: role, importance, connectivity,
# symbol counts, and graph signals. Used by Files, Search, Overview, Graph.
# All logic is generic — no repo-specific hardcoding.
# ---------------------------------------------------------------------------

_ROLE_PRIORITY: dict[str, int] = {
    "entrypoint": 0, "route": 1, "service": 2, "repository": 3,
    "model": 4, "schema": 4, "frontend": 5, "api_client": 5,
    "config": 6, "integration": 6, "middleware": 7, "worker": 7,
    "utility": 8, "test": 9, "unknown": 10,
}

_SEMANTIC_EDGE_TYPES = frozenset({
    "route_to_service", "service_to_model", "uses_symbol", "inferred_api",
})


def _classify_file_role_server(
    path: str,
    file_kind: str,
    is_test: bool,
    is_generated: bool,
    is_vendor: bool,
    inbound: int,
    outbound: int,
    symbol_count: int,
    semantic_edges: int,
) -> tuple[str, float]:
    """
    Classify a file's architectural role using server-side evidence.
    Returns (role, confidence) where confidence is 0.0–1.0.
    Generic — no repo-specific hardcoding.
    """
    p = path.lower().replace("\\", "/")
    parts = p.split("/")
    stem = parts[-1].rsplit(".", 1)[0] if "." in parts[-1] else parts[-1]
    ext = "." + parts[-1].rsplit(".", 1)[1] if "." in parts[-1] else ""

    # Hard overrides from flags
    if is_test or any(t in p for t in ("/test/", "/tests/", "/spec/", "/specs/")):
        return "test", 0.95
    if is_generated or is_vendor:
        return "unknown", 0.5

    # Entrypoint: shallow path + canonical stem + high outgoing
    _EP_STEMS = {"app", "main", "server", "index", "manage", "wsgi", "asgi", "run", "start", "bootstrap"}
    if stem in _EP_STEMS and len(parts) <= 3 and outbound >= 2:
        conf = 0.9 + min(0.09, outbound * 0.01)
        return "entrypoint", round(min(conf, 0.99), 2)

    # Path-based role detection (ordered by specificity)
    _PATH_ROLES: list[tuple[str, str, float]] = [
        # (pattern, role, base_confidence)
        (r"/(route|routes|router|controller|controllers|handler|handlers|endpoint|endpoints|view|views|api)/", "route", 0.88),
        (r"/(service|services|usecase|use_case|manager|business)/", "service", 0.88),
        (r"/(repo|repository|repositories|dao|store|crud|database|db)/", "repository", 0.85),
        (r"/(schema|schemas)/", "schema", 0.87),
        (r"/(model|models|entity|entities|orm)/", "model", 0.85),
        (r"/(frontend|client|ui|web|pages|components|views|scripts|static)/", "frontend", 0.82),
        (r"/(config|settings|configuration|env|constants)/", "config", 0.85),
        (r"/(middleware|interceptor|guard)/", "middleware", 0.85),
        (r"/(worker|task|job|queue|celery|background)/", "worker", 0.85),
        (r"/(integration|integrations|external|third_party)/", "integration", 0.82),
        (r"/(util|utils|helper|helpers|common|shared|lib|libs)/", "utility", 0.80),
    ]

    import re as _re
    for pattern, role, base_conf in _PATH_ROLES:
        if _re.search(pattern, p):
            # Boost confidence with semantic evidence
            conf = base_conf
            if semantic_edges > 0:
                conf = min(conf + 0.05, 0.97)
            if symbol_count > 3:
                conf = min(conf + 0.02, 0.97)
            return role, round(conf, 2)

    # Stem-based fallback
    _STEM_ROLES: list[tuple[set[str], str, float]] = [
        ({"app", "main", "server", "index", "manage", "wsgi", "asgi"}, "entrypoint", 0.75),
        ({"route", "router", "routes", "controller", "handler", "endpoint", "view"}, "route", 0.78),
        ({"service", "services", "usecase", "manager"}, "service", 0.78),
        ({"repo", "repository", "dao", "store", "crud"}, "repository", 0.75),
        ({"schema", "schemas"}, "schema", 0.78),
        ({"model", "models", "entity"}, "model", 0.75),
        ({"config", "settings", "configuration", "constants"}, "config", 0.78),
        ({"util", "utils", "helper", "helpers", "common", "shared"}, "utility", 0.72),
    ]
    for stems, role, base_conf in _STEM_ROLES:
        if stem in stems or any(stem.endswith("_" + s) or stem.startswith(s + "_") for s in stems):
            return role, base_conf

    # Frontend by extension
    if ext in (".jsx", ".tsx", ".vue", ".svelte"):
        return "frontend", 0.80

    # Fallback: use connectivity signals
    if inbound >= 5 and outbound >= 3:
        return "service", 0.55  # high connectivity = likely service
    if outbound >= 5 and inbound <= 1:
        return "entrypoint", 0.50  # high outgoing, low incoming = likely entry

    return "unknown", 0.40


@router.get("/{repo_id}/canonical-intelligence")
def get_canonical_intelligence(
    repo_id: str,
    refresh: bool = False,
    db: Session = Depends(get_db),
):
    """Return authoritative, snapshot-scoped canonical repository intelligence."""
    from app.services.canonical_intelligence import build_canonical_intelligence
    repository_service = RepositoryService(db)
    if not repository_service.get_repository(repo_id):
        raise HTTPException(status_code=404, detail="Repository not found")
    return build_canonical_intelligence(db, repo_id, force_refresh=refresh)


@router.get("/{repo_id}/intelligence")
def get_repo_file_intelligence(
    repo_id: str,
    limit: int = 200,
    db: Session = Depends(get_db),
):
    """
    Return canonical per-file intelligence metadata for a repository.

    Provides: role, role_confidence, importance_score, connectivity signals,
    symbol counts, semantic edge counts, and graph centrality.

    Used by: Files, Search, Overview, Knowledge Graph, Execution Map.
    All logic is generic — no repo-specific hardcoding.
    Degrades gracefully when graph/symbol data is sparse.
    """
    from sqlalchemy import func as _func
    from app.db.models.dependency_edge import DependencyEdge
    from app.db.models.symbol import Symbol

    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        # ── Load files ────────────────────────────────────────────────────────
        file_rows = list(db.execute(
            select(
                File.id, File.path, File.language, File.file_kind,
                File.line_count, File.is_test, File.is_generated, File.is_vendor,
            ).where(File.repository_id == repo_id)
        ).all())

        if not file_rows:
            return {"repository_id": repo_id, "files": [], "total": 0}

        file_ids = [r[0] for r in file_rows]

        # ── Aggregate edge counts ─────────────────────────────────────────────
        inbound_counts: dict[str, int] = {}
        outbound_counts: dict[str, int] = {}
        semantic_counts: dict[str, int] = {}

        try:
            out_rows = db.execute(
                select(DependencyEdge.source_file_id, _func.count(DependencyEdge.id))
                .where(
                    DependencyEdge.repository_id == repo_id,
                    DependencyEdge.source_file_id.in_(file_ids),
                    DependencyEdge.target_file_id.isnot(None),
                )
                .group_by(DependencyEdge.source_file_id)
            ).all()
            outbound_counts = {r[0]: r[1] for r in out_rows}

            in_rows = db.execute(
                select(DependencyEdge.target_file_id, _func.count(DependencyEdge.id))
                .where(
                    DependencyEdge.repository_id == repo_id,
                    DependencyEdge.target_file_id.in_(file_ids),
                    DependencyEdge.source_file_id.isnot(None),
                )
                .group_by(DependencyEdge.target_file_id)
            ).all()
            inbound_counts = {r[0]: r[1] for r in in_rows}

            sem_rows = db.execute(
                select(DependencyEdge.source_file_id, _func.count(DependencyEdge.id))
                .where(
                    DependencyEdge.repository_id == repo_id,
                    DependencyEdge.source_file_id.in_(file_ids),
                    DependencyEdge.edge_type.in_(list(_SEMANTIC_EDGE_TYPES)),
                )
                .group_by(DependencyEdge.source_file_id)
            ).all()
            semantic_counts = {r[0]: r[1] for r in sem_rows}
        except Exception:
            pass  # degrade gracefully

        # ── Aggregate symbol counts ───────────────────────────────────────────
        symbol_counts: dict[str, int] = {}
        try:
            sym_rows = db.execute(
                select(Symbol.file_id, _func.count(Symbol.id))
                .where(Symbol.repository_id == repo_id)
                .group_by(Symbol.file_id)
            ).all()
            symbol_counts = {r[0]: r[1] for r in sym_rows}
        except Exception:
            pass

        # ── Build intelligence records ────────────────────────────────────────
        records = []
        for fid, path, lang, kind, lc, is_test, is_gen, is_vendor in file_rows:
            inbound = inbound_counts.get(fid, 0)
            outbound = outbound_counts.get(fid, 0)
            semantic = semantic_counts.get(fid, 0)
            sym_count = symbol_counts.get(fid, 0)

            role, role_conf = _classify_file_role_server(
                path=path,
                file_kind=kind or "source",
                is_test=bool(is_test),
                is_generated=bool(is_gen),
                is_vendor=bool(is_vendor),
                inbound=inbound,
                outbound=outbound,
                symbol_count=sym_count,
                semantic_edges=semantic,
            )

            # Importance score: weighted combination of connectivity + role priority
            role_pri = _ROLE_PRIORITY.get(role, 10)
            importance = (
                inbound * 4.0
                + outbound * 2.0
                + semantic * 6.0
                + sym_count * 0.5
                + max(0, (10 - role_pri) * 3.0)
            )
            importance = round(min(importance, 100.0), 1)

            records.append({
                "file_id": fid,
                "path": path,
                "name": path.split("/")[-1],
                "language": lang,
                "file_kind": kind or "source",
                "line_count": lc or 0,
                "role": role,
                "role_confidence": role_conf,
                "importance_score": importance,
                "inbound_edge_count": inbound,
                "outbound_edge_count": outbound,
                "semantic_edge_count": semantic,
                "symbol_count": sym_count,
                "is_entrypoint": role == "entrypoint",
                "is_frontend": role in ("frontend", "api_client"),
                "is_generated": bool(is_gen),
                "is_vendor": bool(is_vendor),
                "is_test": bool(is_test),
            })

        # Sort by importance descending
        records.sort(key=lambda r: -r["importance_score"])

        # Cap at limit
        return {
            "repository_id": repo_id,
            "files": records[:limit],
            "total": len(records),
        }

    except Exception as e:
        logger.error(f"get_repo_file_intelligence failed: {e}", exc_info=True)
        return {"repository_id": repo_id, "files": [], "total": 0, "error": str(e)}


@router.get("/{repo_id}/archetype")
def get_repository_archetype(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Detect repository archetype(s) using Universal Analysis Engine.
    
    Returns multi-label classification with confidence scoring:
    - backend_api, fullstack_web, frontend_app, java_desktop_gui, cli_tool, etc.
    - Evidence-backed scoring from paths, imports, frameworks, UI toolkits
    - Graceful degradation for sparse repositories
    
    Used by: Overview, Ask Repo, Knowledge Graph, Execution Map, PR Impact
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.services.archetype_service import ArchetypeService
        
        archetype_svc = ArchetypeService(db)
        result = archetype_svc.detect_archetypes(repo_id)
        
        return {
            "repository_id": repo_id,
            **result
        }
        
    except Exception as e:
        logger.error(f"get_repository_archetype failed: {e}", exc_info=True)
        return {
            "repository_id": repo_id,
            "archetypes": [{"name": "generic_codebase", "score": 1.0, "confidence": "low", "evidence": ["Analysis failed"]}],
            "primary_archetype": "generic_codebase",
            "all_signals": {},
            "analysis_quality": "low",
            "error": str(e)
        }


@router.get("/{repo_id}/entrypoints")
def get_repository_entrypoints(
    repo_id: str,
    archetype: str = "generic_codebase",
    db: Session = Depends(get_db),
):
    """
    Detect repository entrypoints using archetype-aware logic.
    
    Returns multi-candidate results with confidence scoring:
    - Primary entrypoint (highest confidence)
    - Candidate entrypoints (alternatives)
    - Archetype-specific detection (Java main(), CLI __main__, web app.py, etc.)
    - Penalizes helper/config/db files
    
    Used by: Overview, Execution Map, Ask Repo
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.services.entrypoint_service import EntrypointService
        
        entrypoint_svc = EntrypointService(db)
        result = entrypoint_svc.detect_entrypoints(repo_id, archetype=archetype)
        
        return {
            "repository_id": repo_id,
            "archetype": archetype,
            **result
        }
        
    except Exception as e:
        logger.error(f"get_repository_entrypoints failed: {e}", exc_info=True)
        return {
            "repository_id": repo_id,
            "archetype": archetype,
            "primary_entrypoint": None,
            "candidate_entrypoints": [],
            "analysis_quality": "low",
            "error": str(e)
        }


@router.get("/{repo_id}/file-roles")
def get_repository_file_roles(
    repo_id: str,
    archetype: str = "generic_codebase",
    limit: int = 200,
    db: Session = Depends(get_db),
):
    """
    Classify all files by semantic role using Universal Analysis Engine.
    
    Returns per-file role classification:
    - entrypoint, route, service, model, ui_screen, component, config, etc.
    - Confidence scoring and evidence reasons
    - Archetype-aware classification (Java GUI screens, CLI commands, etc.)
    
    Used by: Files page, Search enrichment, Ask Repo context
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.services.file_role_service import FileRoleService
        
        file_role_svc = FileRoleService(db)
        file_roles = file_role_svc.classify_file_roles(repo_id, archetype=archetype, limit=limit)
        
        # Convert to list format for API response
        results = []
        for file_id, role_data in file_roles.items():
            results.append({
                "file_id": file_id,
                **role_data
            })
        
        # Sort by confidence descending, then by role priority
        role_priority = {
            "entrypoint": 10, "route": 9, "handler": 8, "service": 7, "model": 6,
            "ui_screen": 8, "component": 7, "config": 5, "utility": 4, "unknown": 0
        }
        results.sort(key=lambda x: (-role_priority.get(x["role"], 0), -len(x.get("reasons", []))))
        
        return {
            "repository_id": repo_id,
            "archetype": archetype,
            "file_roles": results[:limit],
            "total": len(results),
        }
        
    except Exception as e:
        logger.error(f"get_repository_file_roles failed: {e}", exc_info=True)
        return {
            "repository_id": repo_id,
            "archetype": archetype,
            "file_roles": [],
            "total": 0,
            "error": str(e)
        }


@router.get("/{repo_id}/graph-health")
def get_repository_graph_health(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Assess dependency graph health and sparsity for a repository.
    
    Returns graph quality metrics:
    - Total files vs total edges
    - Edges per file ratio
    - Sparse graph detection
    - Edge type breakdown
    - Quality assessment and recommendations
    
    Used by: Knowledge Graph, Overview, PR Impact graceful degradation
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.services.graph_service import GraphService
        
        graph_svc = GraphService(db)
        health_data = graph_svc.get_graph_health(repo_id)
        
        return {
            "repository_id": repo_id,
            **health_data
        }
        
    except Exception as e:
        logger.error(f"get_repository_graph_health failed: {e}", exc_info=True)
        return {
            "repository_id": repo_id,
            "total_files": 0,
            "total_edges": 0,
            "edges_per_file": 0.0,
            "is_sparse": True,
            "edge_types": {},
            "quality": "low",
            "recommendations": ["Graph health check failed"],
            "error": str(e)
        }

@router.get("/{repo_id}/analysis-snapshot")
def get_analysis_snapshot(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Get canonical universal analysis snapshot for repository.
    
    Single source of truth consumed by all product surfaces:
    - Overview, Ask Repo, Knowledge Graph, Execution Map
    - PR Impact, Search, Files pages
    
    Returns comprehensive intelligence with graceful degradation:
    - Repository archetypes with evidence
    - Multi-language analysis results
    - Entrypoint detection with confidence
    - File role classification summary
    - 3-layer graph intelligence
    - Execution flow strategy
    - Quality metrics and limitations
    
    Architecture: GitHub-grade universal platform, not one-repo demo.
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.services.universal_analysis_service import UniversalAnalysisService
        
        analysis_svc = UniversalAnalysisService(db)
        snapshot = analysis_svc.get_analysis_snapshot(repo_id)
        
        return snapshot
        
    except Exception as e:
        logger.error(f"get_analysis_snapshot failed: {e}", exc_info=True)
        return {
            "repository_id": repo_id,
            "timestamp": "error",
            "version": "10.0",
            "error": str(e),
            "overall_confidence": "low",
            "weak_repo_mode": True,
            "limitations": ["Analysis snapshot generation failed"],
        }


# ---------------------------------------------------------------------------
# Overview Insights — aggregated repository intelligence for the Overview page
# ---------------------------------------------------------------------------
# Single endpoint that returns totalFiles, language distribution, and detected
# tech stack in one response. All data is computed via direct indexed
# SQLAlchemy aggregation queries against the files table — no filesystem scans,
# no cache layer, no ingestion modifications.
# ---------------------------------------------------------------------------

@router.get("/{repo_id}/overview-insights")
def get_overview_insights(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Return aggregated overview insights for a repository.

    Response shape:
        {
          "totalFiles": 421,
          "languages": [{"name": "Python", "count": 120}, ...],
          "stack": {"Frontend": ["Next.js", "React"], "Backend": ["FastAPI"], ...}
        }

    - Computed via direct indexed File_DB aggregation (no filesystem scan)
    - Graceful empty response for un-indexed or empty repositories
    - 404 for unknown repository
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.services.overview_insights_service import OverviewInsightsService
        insights_service = OverviewInsightsService(db)
        return insights_service.get_overview_insights(repo_id)
    except Exception as e:
        logger.error("get_overview_insights failed for repo=%s: %s", repo_id, e, exc_info=True)
        # Graceful fallback — never return 5xx for overview data
        return {"totalFiles": 0, "languages": [], "stack": {}}
