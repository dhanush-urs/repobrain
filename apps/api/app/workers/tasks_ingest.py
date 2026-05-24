"""
tasks_ingest.py — Full indexing pipeline with self-healing and structured instrumentation.

Pipeline stages (each wrapped in try/except, never crashes the worker):
  1. CLONE        — git clone / fetch + validation
  2. CLASSIFY     — language + framework detection (committed immediately)
  3. INGEST       — file inventory (content extraction, committed incrementally)
  4. PARSE        — AST symbols + dependency edges
  5. EMBED        — vector embeddings

On any stage failure:
  - Failure is classified (auth / not_found / timeout / parser_error / etc.)
  - IndexingHealer decides: retry, block, or accept partial success
  - Retry uses exponential backoff via Celery countdown
  - Partial success (files exist) always preferred over hard failure

Every log line includes: repo_id, current status, elapsed_ms.
"""

import logging
import time
import traceback
from billiard.exceptions import SoftTimeLimitExceeded

from app.db.models.repo_job import RepoJob
from app.db.models.repository import Repository
from app.db.session import WorkerSessionLocal
from app.services.ingestion_service import IngestionService
from app.utils.time import utc_now
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


class PipelineIntegrityError(Exception):
    """Raised when data mysteriously disappears between pipeline stages."""
    pass


# ---------------------------------------------------------------------------
# Structured log helper
# ---------------------------------------------------------------------------

def _log(level: str, repo_id: str, status: str, msg: str, elapsed_ms: float | None = None, **extra) -> None:
    """Emit a structured log line with mandatory repo_id, status, and elapsed_ms."""
    parts = [f"[ingest] repo={repo_id} status={status}"]
    if elapsed_ms is not None:
        parts.append(f"elapsed_ms={elapsed_ms:.0f}")
    parts.append(msg)
    for k, v in extra.items():
        parts.append(f"{k}={v}")
    line = " ".join(parts)
    getattr(logger, level)(line)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_commit(db, label: str = "", repo_id: str = "", status: str = "") -> bool:
    """Commit without raising — returns True on success, False on failure.

    Callers MUST check the return value when the committed value matters for
    downstream pipeline correctness.  On False the session has been rolled back
    and all tracked objects have been expunged; callers should re-fetch any ORM
    objects they hold before proceeding.
    """
    try:
        db.commit()
        return True
    except Exception as e:
        logger.warning("[ingest] commit failed (%s) repo=%s status=%s: %s", label, repo_id, status, e)
        try:
            db.rollback()
        except Exception:
            pass
        return False


def _update_stage(
    db,
    job: RepoJob,
    repository: Repository,
    status: str,
    message: str,
    repo_id: str = "",
    elapsed_ms: float | None = None,
) -> None:
    """Update both job message and repo status atomically, then log."""
    try:
        if job:
            job.message = message
        if repository:
            repository.status = status
        _safe_commit(db, f"stage:{status}", repo_id=repo_id, status=status)
        _log("info", repo_id or (repository.id if repository else "?"), status,
             f"STAGE TRANSITION: {message}", elapsed_ms=elapsed_ms)
    except Exception as e:
        logger.warning("[ingest] _update_stage failed repo=%s: %s", repo_id, e)


# ---------------------------------------------------------------------------
# Main task
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.index_repository")
def index_repository(repository_id: str, job_id: str, **kwargs) -> dict:
    """
    Full indexing pipeline.  Never raises — all exceptions are caught and
    routed through IndexingHealer for classification and recovery.
    """
    t0 = time.monotonic()

    def _elapsed() -> float:
        return (time.monotonic() - t0) * 1000

    db = WorkerSessionLocal()

    _log("info", repository_id, "starting", "TASK STARTED — pipeline beginning", elapsed_ms=0)

    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)

        if not repository or not job:
            logger.error("[ingest] repo=%s or job=%s not found", repository_id, job_id)
            return {"status": "error", "message": "Repository or job not found"}

        if job.status == "cancelled":
            _log("info", repository_id, "cancelled", f"Job {job_id} was cancelled by a newer run. Exiting.")
            return {"status": "cancelled", "message": "Superseded"}

        # ── Stale / duplicate job cleanup ────────────────────────────────────
        # Cancel any sibling index_repository jobs for the same repo that are
        # still queued OR running.  When the watchdog or a restart fans out N
        # tasks simultaneously, all N are in "queued" state when they start;
        # the old guard (status="running") missed all of them.  The first task
        # to reach this point wins; all others self-cancel immediately.
        from sqlalchemy import select as _select
        stale_jobs = list(db.scalars(
            _select(RepoJob).where(
                RepoJob.repository_id == repository_id,
                RepoJob.job_type == "index_repository",
                RepoJob.status.in_(["running", "queued"]),
                RepoJob.id != job_id,
            )
        ).all())
        for stale in stale_jobs:
            stale.status = "cancelled"
            stale.completed_at = utc_now()
            stale.message = "Superseded by a newer index_repository run."
        if stale_jobs:
            _safe_commit(db, "stale_cleanup", repo_id=repository_id, status=repository.status)
            _log("info", repository_id, repository.status, f"Cancelled {len(stale_jobs)} stale/queued job(s)")

        # ── Mark job started ─────────────────────────────────────────────────
        import os
        if os.environ.get("FORCE_FRESH_ANALYSIS", "false").lower() == "true":
            _log("info", repository_id, "cleanup", "FORCE_FRESH_ANALYSIS is true. Purging previous state...")
            try:
                from app.services.graph_engine import GraphEngine
                graph = GraphEngine()
                graph.clear_repository(repository_id)
            except Exception as e:
                logger.warning("Failed to purge graph for %s: %s", repository_id, e)

            # DB files are deleted automatically in ingest_file_inventory

        job.status = "running"
        job.started_at = utc_now()
        _update_stage(db, job, repository, "indexing",
                      "Repository ingestion started", repo_id=repository_id, elapsed_ms=_elapsed())

        ingestion_service = IngestionService(db)

        # ════════════════════════════════════════════════════════════════════
        # STAGE 1: CLONE
        # ════════════════════════════════════════════════════════════════════
        local_path = None
        commit_sha = "unknown"
        snapshot = None
        t_clone = time.monotonic()

        _update_stage(db, job, repository, "cloning",
                      "Stage: CLONE — Cloning repository snapshot",
                      repo_id=repository_id, elapsed_ms=_elapsed())
        try:
            local_path, commit_sha, snapshot = ingestion_service.clone_and_snapshot(repository)

            # Explicit clone validation — a missing directory is an instant failure
            if not local_path or not local_path.exists():
                raise ValueError(f"Clone completed but local path does not exist: {local_path}")
            if not (local_path / ".git").exists():
                raise ValueError(f"Clone completed but .git directory missing at {local_path}")

            # Count cloned files for diagnostics
            cloned_files = sum(1 for _ in local_path.rglob("*") if _.is_file()) if local_path.exists() else 0
            clone_elapsed = (time.monotonic() - t_clone) * 1000

            _log("info", repository_id, "cloning",
                 "CLONE OK",
                 elapsed_ms=_elapsed(),
                 path=str(local_path),
                 sha=commit_sha[:8],
                 cloned_files=cloned_files,
                 clone_ms=f"{clone_elapsed:.0f}")
            logger.info("Repository cloned")
                 
            logger.info("\nCLONE:\ninput: %s\noutput: %s\nabsolute path: %s\nprocessing duration: %.0fms\n",
                        repository.repo_url, cloned_files, local_path, clone_elapsed)
        except Exception as clone_err:
            _log("error", repository_id, "cloning",
                 f"CLONE FAILED: {clone_err}",
                 elapsed_ms=_elapsed())
            from app.services.indexing_healer import IndexingHealer
            healer = IndexingHealer(db)
            result = healer.handle_failure(repository, job, clone_err, failed_stage="clone")
            return {
                "status": "failed",
                "repository_id": repository_id,
                "job_id": job_id,
                "stage": "clone",
                "failure_type": result.get("failure_type"),
                "action": result.get("action"),
                "error": str(clone_err),
            }

        
        # ════════════════════════════════════════════════════════════════════
        # STAGE 2: CLASSIFY (non-fatal — degraded metadata is fine)
        # ════════════════════════════════════════════════════════════════════
        primary_language = "unknown"
        detected_frameworks = "none"
        t_classify = time.monotonic()

        _update_stage(db, job, repository, "classifying",
                      "Stage: CLASSIFY — Detecting frameworks and languages",
                      repo_id=repository_id, elapsed_ms=_elapsed())
        try:
            metadata = ingestion_service.detect_repo_metadata(repository, local_path)
            primary_language = metadata.get("primary_language") or "unknown"
            detected_frameworks = metadata.get("detected_frameworks") or "none"
            
            # Commit the fast fingerprinting stage to make the UI usable
            _safe_commit(db, "classify", repo_id=repository_id, status="classifying")
            
            _log("info", repository_id, "classifying",
                 "CLASSIFY OK — metadata persisted",
                 elapsed_ms=_elapsed(),
                 lang=primary_language,
                 frameworks=detected_frameworks,
                 classify_ms=f"{(time.monotonic() - t_classify) * 1000:.0f}")
                 
            logger.info("\nCLASSIFY:\ninput: %s\noutput: lang=%s framework=%s\nprocessing duration: %.0fms\n",
                        local_path, primary_language, detected_frameworks, (time.monotonic() - t_classify) * 1000)
        except Exception as classify_err:
            _log("warning", repository_id, "classifying",
                 f"CLASSIFY non-fatal (degraded metadata): {classify_err}",
                 elapsed_ms=_elapsed())
            primary_language = getattr(repository, "primary_language", None) or "unknown"
            detected_frameworks = getattr(repository, "detected_frameworks", None) or "none"


        # ════════════════════════════════════════════════════════════════════
        # STAGE 3 & 4: INGEST & PARSE (Batched stream processing)
        # ════════════════════════════════════════════════════════════════════
        total_files = 0
        safe_mode = False
        indexing_tier = "deep"
        t_ingest = time.monotonic()
        
        _update_stage(db, job, repository, "indexing",
                      "Stage: INGEST & PARSE — Reading files and parsing semantics in batches",
                      repo_id=repository_id, elapsed_ms=_elapsed())

        from app.services.semantic_service import SemanticService
        from app.services.repo_intelligence_service import RepoIntelligenceService
        from sqlalchemy import delete
        from app.db.models.symbol import Symbol
        from app.db.models.dependency_edge import DependencyEdge

        semantic_service = SemanticService(db)
        logger.info("Parser initialized")
        logger.info("Semantic initialized")
        
        # Clear old semantic data before starting
        try:
            semantic_service.db.execute(delete(Symbol).where(Symbol.repository_id == repository_id))
            semantic_service.db.execute(delete(DependencyEdge).where(DependencyEdge.repository_id == repository_id))
            semantic_service.db.commit()
        except Exception as e:
            logger.warning("Failed to clear semantic data for %s: %s", repository_id, e)

        try:
            parsed_files = 0
            symbols_extracted = 0
            
            for file_batch in ingestion_service.iter_ingest_file_inventory(repository, local_path):
                batch_size = len(file_batch)
                total_files += batch_size
                
                # Dynamic safe mode
                if total_files > 15000 and indexing_tier == "deep":
                    indexing_tier = "sampled"
                    _log("warning", repository_id, "profiling", f"Tier: SAMPLED (files={total_files}) — Will skip EMBED.")
                if total_files > 30000 and indexing_tier != "lightweight":
                    indexing_tier = "lightweight"
                    _log("warning", repository_id, "profiling", f"Tier: LIGHTWEIGHT (files={total_files}) — Skipping further PARSE.")
                
                # Parse batch immediately if not lightweight
                if indexing_tier != "lightweight":
                    try:
                        parse_result = semantic_service.parse_files_batch(repository, file_batch, local_path)
                        parsed_files += parse_result["parsed_files"]
                        symbols_extracted += parse_result["total_symbols"]
                        
                        # Initialize tracking flag for partial analysis
                        if repository.analysis_metrics is None:
                            repository.analysis_metrics = {}
                        repository.analysis_metrics["semantic_enabled"] = True
                    except Exception as e:
                        logger.error(f"[SEMANTIC ERROR]\nRepository: {repository.name}\nError: {e}")
                        indexing_tier = "partial"
                        repository.indexing_mode = "partial"
                        if repository.analysis_metrics is None:
                            repository.analysis_metrics = {}
                        repository.analysis_metrics["semantic_enabled"] = False
                        _safe_commit(db, "partial_degrade", repo_id=repository_id, status="indexing")

                # Expose real-time progress metrics (saved to db)
                repository.total_files = total_files
                repository.total_symbols = symbols_extracted
                _safe_commit(db, "batch_progress", repo_id=repository_id, status="indexing")
                
                _log("info", repository_id, "indexing",
                     f"Batch processed: +{batch_size} files. Total files: {total_files}, parsed: {parsed_files}, symbols: {symbols_extracted}",
                     elapsed_ms=_elapsed())

            if total_files == 0:
                raise ValueError("File discovery returned 0 files. Repository may be empty.")

            if indexing_tier not in ("lightweight", "partial"):
                job.message = "Stage: PARSE — Building repository intelligence"
                _safe_commit(db, "intel_start", repo_id=repository_id, status="parsing")
                
                try:
                    semantic_service.enrich_repository(repository)
                    logger.info("Graph generation started")
                    semantic_service.finalize_parsing(repository)
                    
                    intel_service = RepoIntelligenceService(db)
                    intel_service.build_repo_intelligence(repository)
                    
                    repository.status = "parsed"
                    _safe_commit(db, "parse_done", repo_id=repository_id, status="parsed")
                except Exception as e:
                    logger.error(f"[SEMANTIC ERROR]\nRepository: {repository.name}\nError: {e}")
                    indexing_tier = "partial"
                    repository.indexing_mode = "partial"
                    if repository.analysis_metrics is None:
                        repository.analysis_metrics = {}
                    repository.analysis_metrics["semantic_enabled"] = False
                    
                    repository.status = "parsed" # Still proceed
                    _safe_commit(db, "partial_parse_done", repo_id=repository_id, status="parsed")
            elif indexing_tier == "partial":
                job.message = f"Partial Mode: {total_files} files ingested. Deep indexing degraded due to errors."
                repository.status = "parsed"
                _safe_commit(db, "partial_done", repo_id=repository_id, status="parsed")

            else:
                repository.status = "ready"
                job.status = "completed"
                job.message = f"Lightweight Mode: {total_files} files ingested. Deep indexing skipped."
                _safe_commit(db, "lightweight_done", repo_id=repository_id, status="ready")
                repository.retry_count = 0
                repository.failure_type = None
                repository.last_error = None
                job.completed_at = utc_now()
                db.commit()
                return {
                    "status": job.status,
                    "repository_id": repository_id,
                    "job_id": job_id,
                    "snapshot_id": snapshot.id if snapshot else None,
                    "commit_sha": commit_sha,
                    "total_files": total_files,
                    "primary_language": primary_language,
                    "detected_frameworks": detected_frameworks,
                    "elapsed_ms": _elapsed(),
                }
                
        except ValueError as empty_err:
            _log("error", repository_id, "indexing", f"INGEST EMPTY: {empty_err}", elapsed_ms=_elapsed())
            repository.status = "failed"
            job.status = "failed"
            job.completed_at = utc_now()
            job.message = str(empty_err)[:500]
            _safe_commit(db, "empty_repo", repo_id=repository_id, status="failed")
            return {
                "status": "failed",
                "repository_id": repository_id,
                "job_id": job_id,
                "stage": "ingest",
                "failure_type": "empty_repo",
                "error": str(empty_err),
            }
        except Exception as ingest_err:
            _log("error", repository_id, "indexing", f"INGEST FAILED: {ingest_err}", elapsed_ms=_elapsed())
            from app.services.indexing_healer import IndexingHealer
            healer = IndexingHealer(db)
            result = healer.handle_failure(repository, job, ingest_err, failed_stage="ingest")
            return {
                "status": "failed",
                "repository_id": repository_id,
                "job_id": job_id,
                "stage": "ingest",
                "failure_type": result.get("failure_type"),
                "action": result.get("action"),
                "error": str(ingest_err),
            }

        # ════════════════════════════════════════════════════════════════════
        # STAGE 5: EMBED (non-fatal — inventory is still useful without chunks)
        # ════════════════════════════════════════════════════════════════════
        embed_result: dict = {}
        t_embed = time.monotonic()
        
        if indexing_tier in ("sampled", "partial", "lightweight"):
            _log("warning", repository_id, "embedding", f"{indexing_tier.upper()} TIER: Skipping embedding generation.")
            repository.status = "ready"
            job.status = "completed"
            job.message = f"{indexing_tier.capitalize()} Mode: {total_files} files ingested. Embeddings skipped."
            _safe_commit(db, f"{indexing_tier}_done", repo_id=repository_id, status="ready")
            repository.retry_count = 0
            repository.failure_type = None
            repository.last_error = None
            job.completed_at = utc_now()
            db.commit()
            return {
                "status": job.status,
                "repository_id": repository_id,
                "job_id": job_id,
                "snapshot_id": snapshot.id if snapshot else None,
                "commit_sha": commit_sha,
                "total_files": total_files,
                "primary_language": primary_language,
                "detected_frameworks": detected_frameworks,
                "elapsed_ms": _elapsed(),
            }

        _update_stage(db, job, repository, "embedding",
                      "Stage: EMBED — Generating vector embeddings",
                      repo_id=repository_id, elapsed_ms=_elapsed())
        try:
            from app.services.embedding_service import EmbeddingService
            embedding_service = EmbeddingService(db)
            embed_result = embedding_service.embed_repository(repository)
            repository.status = "embedded"
            _safe_commit(db, "embed_done", repo_id=repository_id, status="embedded")
            _log("info", repository_id, "embedded",
                 "EMBED OK",
                 elapsed_ms=_elapsed(),
                 chunks=embed_result.get("total_chunks", "?"),
                 embed_ms=f"{(time.monotonic() - t_embed) * 1000:.0f}")
        except Exception as embed_err:
            _log("warning", repository_id, "embedding",
                 f"EMBED non-fatal (proceeding to finalize): {embed_err}",
                 elapsed_ms=_elapsed())
            from app.services.indexing_healer import classify_failure
            ftype = classify_failure(embed_err)
            try:
                db.rollback()
                repository = db.get(Repository, repository_id)
                job = db.get(RepoJob, job_id)
                if repository:
                    repository.failure_type = ftype
                    repository.last_error = str(embed_err)[:2000]
                    repository.status = "embedded_with_errors"
                if job:
                    job.failure_type = ftype
                    job.failed_stage = "embed"
                    job.last_error = str(embed_err)[:2000]
                committed = _safe_commit(db, "embed_error_recovery", repo_id=repository_id, status="embedded_with_errors")
            except Exception as recovery_err:
                _log("warning", repository_id, "embedding",
                     f"embed error recovery failed: {recovery_err}", elapsed_ms=_elapsed())
                try:
                    db.rollback()
                    repository = db.get(Repository, repository_id)
                    job = db.get(RepoJob, job_id)
                except Exception:
                    pass
            else:
                # If the error-recovery _safe_commit failed (returned False), the
                # session was rolled back inside _safe_commit and all objects were
                # expunged.  Re-fetch so finalization operates on a clean instance.
                if not committed:
                    try:
                        repository = db.get(Repository, repository_id)
                        job = db.get(RepoJob, job_id)
                    except Exception:
                        pass

        # ════════════════════════════════════════════════════════════════════
        # FINALIZE STATUS
        # Rules:
        #   READY   — files ingested (with or without chunks/embeddings)
        #   FAILED  — 0 files (caught above at ingest stage)
        #
        # We always mark READY when files exist, regardless of chunk count.
        # "indexed" (files only, no chunks) is a valid ready state — overview,
        # graph, and file browser all work. Only semantic search degrades.
        # ════════════════════════════════════════════════════════════════════
        if total_files > 0:
            # SAFE MODE: huge repos skip embeddings to preserve stability
            if total_files > 50000:
                safe_mode = True
                _log("warning", repository_id, "parsing",
                     f"SAFE MODE ACTIVE: {total_files} files — skipping embeddings.")
                repository.status = "ready"
                job.status = "completed"
                job.message = (
                    f"SAFE MODE: {total_files} files ingested. "
                    "Embeddings and deep graphs disabled to preserve stability."
                )
            else:
                repository.status = "ready"
                job.status = "completed"
                job.message = (
                    f"Repository indexed: {total_files} files. "
                    "Overview, Graph, and Flows are available. "
                    "Embeddings are generating in the background."
                )

                # Defer the embedding task to background worker
                try:
                    logger.info("Embedding started")
                    from app.workers.tasks_embed import embed_repository
                    embed_repository.apply_async(
                        args=[repository_id, job_id],
                        countdown=2,
                        serializer="utf8json",
                    )
                    _log("info", repository_id, "parsing",
                         "Deferred embeddings to background worker.")
                except Exception as defer_err:
                    _log("warning", repository_id, "parsing",
                         f"Failed to defer embeddings (non-fatal): "
                         f"{type(defer_err).__name__}: {defer_err}")
        else:
            repository.status = "failed"
            job.status = "failed"
            job.message = "0 files ingested — repository may be empty."

        # Clear retry counter on success
        if job.status == "completed":
            repository.retry_count = 0
            repository.failure_type = None
            repository.last_error = None

        job.completed_at = utc_now()

        # ── FINALIZATION COMMIT ───────────────────────────────────────────────
        _log("info", repository_id, repository.status,
             "DB COMMIT STARTED — finalizing status",
             elapsed_ms=_elapsed(),
             final_status=repository.status,
             job_status=job.status,
             total_files=total_files)
        try:
            db.commit()
            _log("info", repository_id, repository.status,
                 "DB COMMIT OK — pipeline complete",
                 elapsed_ms=_elapsed())
        except Exception as commit_err:
            _log("error", repository_id, repository.status,
                 f"FINALIZE COMMIT FAILED: {commit_err}",
                 elapsed_ms=_elapsed())
            try:
                db.rollback()
                repository = db.get(Repository, repository_id)
                job = db.get(RepoJob, job_id)
                if repository:
                    repository.status = "failed"
                    repository.last_error = f"Finalization commit failed: {commit_err}"[:2000]
                if job:
                    job.status = "failed"
                    job.message = f"Finalization commit failed: {commit_err}"[:500]
                    job.completed_at = utc_now()
                db.commit()
            except Exception as recovery_err:
                logger.error("[ingest] repo=%s finalize recovery also failed: %s", repository_id, recovery_err)
            return {
                "status": "failed",
                "repository_id": repository_id,
                "job_id": job_id,
                "error": f"Finalization commit failed: {commit_err}",
            }

        _log("info", repository_id, repository.status,
             "PIPELINE COMPLETE",
             elapsed_ms=_elapsed(),
             total_files=total_files)

        return {
            "status": job.status,
            "repository_id": repository_id,
            "job_id": job_id,
            "snapshot_id": snapshot.id if snapshot else None,
            "commit_sha": commit_sha,
            "total_files": total_files,
            "primary_language": primary_language,
            "detected_frameworks": detected_frameworks,
            "elapsed_ms": _elapsed(),
        }

    except SoftTimeLimitExceeded as exc:
        error_msg = f"Task timed out (SoftTimeLimitExceeded). Pipeline took too long."
        _log("error", repository_id, "timeout", error_msg, elapsed_ms=_elapsed())

        try:
            db.rollback()
            repository = db.get(Repository, repository_id)
            job = db.get(RepoJob, job_id)
            if repository:
                repository.status = "failed"
                repository.failure_type = "timeout"
                repository.last_error = error_msg
            if job:
                job.status = "failed"
                job.failure_type = "timeout"
                job.message = error_msg
                job.completed_at = utc_now()
            db.commit()
        except Exception as inner:
            logger.error("[ingest] timeout recovery failed: %s", inner)

        return {
            "status": "failed",
            "repository_id": repository_id,
            "job_id": job_id,
            "error": error_msg,
        }

    except Exception as exc:
        # ── Outer safety net — should never be reached in normal operation ──
        error_msg = f"{type(exc).__name__}: {exc}"
        _log("error", repository_id, "unknown",
             f"OUTER CATCH (unexpected): {error_msg}",
             elapsed_ms=_elapsed())
        logger.error("[ingest] outer catch traceback:\n%s", traceback.format_exc())

        try:
            db.rollback()
            repository = db.get(Repository, repository_id)
            job = db.get(RepoJob, job_id)

            from app.services.indexing_healer import IndexingHealer
            healer = IndexingHealer(db)
            healer.handle_failure(repository, job, exc, failed_stage="clone")
        except Exception as inner:
            logger.error("[ingest] outer catch recovery also failed: %s", inner)

        return {
            "status": "failed",
            "repository_id": repository_id,
            "job_id": job_id,
            "error": error_msg,
        }

    finally:
        db.close()
        _log("info", repository_id, "done", "DB SESSION CLOSED", elapsed_ms=_elapsed())
