"""
tasks_ingest.py — Full indexing pipeline with self-healing.

Pipeline stages (each wrapped in try/except, never crashes the worker):
  1. CLONE        — git clone / fetch
  2. CLASSIFY     — language + framework detection
  3. INGEST       — file inventory (content extraction)
  4. PARSE        — AST symbols + dependency edges
  5. EMBED        — vector embeddings

On any stage failure:
  - Failure is classified (auth / not_found / timeout / parser_error / etc.)
  - IndexingHealer decides: retry, block, or accept partial success
  - Retry uses exponential backoff via Celery countdown
  - Partial success (files exist) always preferred over hard failure
"""

import logging
import traceback

from app.db.models.repo_job import RepoJob
from app.db.models.repository import Repository
from app.db.session import SessionLocal
from app.services.ingestion_service import IngestionService
from app.utils.time import utc_now
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_commit(db, label: str = "") -> None:
    """Commit without raising — logs on failure."""
    try:
        db.commit()
    except Exception as e:
        logger.warning("[ingest] commit failed (%s): %s", label, e)
        try:
            db.rollback()
        except Exception:
            pass


def _update_stage(db, job: RepoJob, repository: Repository, status: str, message: str) -> None:
    """Update both job message and repo status atomically."""
    try:
        if job:
            job.message = message
        if repository:
            repository.status = status
        _safe_commit(db, f"stage:{status}")
    except Exception as e:
        logger.warning("[ingest] _update_stage failed: %s", e)


# ---------------------------------------------------------------------------
# Main task
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.index_repository")
def index_repository(repository_id: str, job_id: str) -> dict:
    """
    Full indexing pipeline.  Never raises — all exceptions are caught and
    routed through IndexingHealer for classification and recovery.
    """
    db = SessionLocal()

    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)

        if not repository or not job:
            logger.error("[ingest] repo=%s or job=%s not found", repository_id, job_id)
            return {"status": "error", "message": "Repository or job not found"}

        # ── Stale job cleanup ────────────────────────────────────────────────
        from sqlalchemy import select as _select
        stale_jobs = list(db.scalars(
            _select(RepoJob).where(
                RepoJob.repository_id == repository_id,
                RepoJob.job_type == "index_repository",
                RepoJob.status == "running",
                RepoJob.id != job_id,
            )
        ).all())
        for stale in stale_jobs:
            stale.status = "cancelled"
            stale.completed_at = utc_now()
            stale.message = "Superseded by a newer index_repository run."
        if stale_jobs:
            _safe_commit(db, "stale_cleanup")

        # ── Mark job started ─────────────────────────────────────────────────
        job.status = "running"
        job.started_at = utc_now()
        _update_stage(db, job, repository, "indexing", "Repository ingestion started")

        ingestion_service = IngestionService(db)

        # ════════════════════════════════════════════════════════════════════
        # STAGE 1: CLONE
        # ════════════════════════════════════════════════════════════════════
        local_path = None
        commit_sha = "unknown"
        snapshot = None

        _update_stage(db, job, repository, "indexing",
                      "Stage: CLONE — Cloning repository snapshot")
        try:
            local_path, commit_sha, snapshot = ingestion_service.clone_and_snapshot(repository)
            logger.info("[ingest] repo=%s clone OK path=%s sha=%s", repository_id, local_path, commit_sha[:8])
        except Exception as clone_err:
            logger.error("[ingest] repo=%s CLONE failed: %s", repository_id, clone_err)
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

        _update_stage(db, job, repository, "indexing",
                      "Stage: CLASSIFY — Detecting frameworks and languages")
        try:
            metadata = ingestion_service.detect_repo_metadata(repository, local_path)
            primary_language = metadata.get("primary_language") or "unknown"
            detected_frameworks = metadata.get("detected_frameworks") or "none"
            repository.primary_language = str(primary_language)
            repository.detected_frameworks = str(detected_frameworks)
            _safe_commit(db, "classify")
            logger.info("[ingest] repo=%s classify OK lang=%s", repository_id, primary_language)
        except Exception as classify_err:
            logger.warning("[ingest] repo=%s CLASSIFY non-fatal: %s", repository_id, classify_err)
            primary_language = getattr(repository, "primary_language", None) or "unknown"
            detected_frameworks = getattr(repository, "detected_frameworks", None) or "none"

        # ════════════════════════════════════════════════════════════════════
        # STAGE 3: INGEST (file inventory)
        # ════════════════════════════════════════════════════════════════════
        total_files = 0

        _update_stage(db, job, repository, "indexing",
                      "Stage: INGEST — Reading text files into inventory")
        try:
            total_files = ingestion_service.ingest_file_inventory(repository, local_path)
            repository.status = "indexed"
            _safe_commit(db, "ingest")
            logger.info("[ingest] repo=%s ingest OK files=%d", repository_id, total_files)
        except Exception as ingest_err:
            logger.error("[ingest] repo=%s INGEST failed: %s", repository_id, ingest_err)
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

        if total_files == 0:
            # Empty repo — not a crash, but nothing to do
            repository.status = "failed"
            job.status = "failed"
            job.completed_at = utc_now()
            job.message = "Pipeline finished with 0 files — repository may be empty or all files were unreadable."
            _safe_commit(db, "empty_repo")
            return {
                "status": "failed",
                "repository_id": repository_id,
                "job_id": job_id,
                "stage": "ingest",
                "failure_type": "unknown",
                "error": "0 files ingested",
            }

        # ════════════════════════════════════════════════════════════════════
        # STAGE 4: PARSE (non-fatal — partial parse is fine)
        # ════════════════════════════════════════════════════════════════════
        _update_stage(db, job, repository, "parsing",
                      "Stage: PARSE — Extracting symbols and dependency graph")
        try:
            from app.services.semantic_service import SemanticService
            from app.services.repo_intelligence_service import RepoIntelligenceService

            semantic_service = SemanticService(db)

            job.message = "Stage: PARSE — Parsing syntax and symbol graph"
            _safe_commit(db, "parse_start")
            parse_result = semantic_service.parse_repository(repository)
            logger.info(
                "[ingest] repo=%s parse OK symbols=%s deps=%s",
                repository_id,
                parse_result.get("total_symbols", "?"),
                parse_result.get("total_dependencies", "?"),
            )

            job.message = "Stage: PARSE — Generating file-level summaries"
            _safe_commit(db, "enrich_start")
            semantic_service.enrich_repository(repository)

            job.message = "Stage: PARSE — Building repository intelligence"
            _safe_commit(db, "intel_start")
            intel_service = RepoIntelligenceService(db)
            intel_service.build_repo_intelligence(repository)

            repository.status = "parsed"
            _safe_commit(db, "parse_done")

        except Exception as parse_err:
            logger.warning("[ingest] repo=%s PARSE non-fatal: %s", repository_id, parse_err)
            # Record failure type but don't abort — embed can still run
            from app.services.indexing_healer import classify_failure
            ftype = classify_failure(parse_err)
            repository.failure_type = ftype
            repository.last_error = str(parse_err)[:2000]
            if job:
                job.failure_type = ftype
                job.failed_stage = "parse"
                job.last_error = str(parse_err)[:2000]
            try:
                db.rollback()
                repository.status = "parsed_with_errors"
                _safe_commit(db, "parse_error_recovery")
            except Exception:
                pass

        # ════════════════════════════════════════════════════════════════════
        # STAGE 5: EMBED (non-fatal — inventory is still useful without chunks)
        # ════════════════════════════════════════════════════════════════════
        embed_result: dict = {}

        _update_stage(db, job, repository, "embedding",
                      "Stage: EMBED — Generating vector embeddings")
        try:
            from app.services.embedding_service import EmbeddingService
            embedding_service = EmbeddingService(db)
            embed_result = embedding_service.embed_repository(repository)
            repository.status = "embedded"
            _safe_commit(db, "embed_done")
            logger.info(
                "[ingest] repo=%s embed OK chunks=%s",
                repository_id, embed_result.get("total_chunks", "?"),
            )
        except Exception as embed_err:
            logger.warning("[ingest] repo=%s EMBED non-fatal: %s", repository_id, embed_err)
            from app.services.indexing_healer import classify_failure
            ftype = classify_failure(embed_err)
            repository.failure_type = ftype
            repository.last_error = str(embed_err)[:2000]
            if job:
                job.failure_type = ftype
                job.failed_stage = "embed"
                job.last_error = str(embed_err)[:2000]
            try:
                db.rollback()
                repository.status = "embedded_with_errors"
                _safe_commit(db, "embed_error_recovery")
            except Exception:
                pass

        # ════════════════════════════════════════════════════════════════════
        # FINALIZE STATUS
        # Rules:
        #   READY   — files ingested AND chunks produced
        #   INDEXED — files ingested, no chunks (keyword search only)
        #   FAILED  — 0 files (should not reach here, caught above)
        # ════════════════════════════════════════════════════════════════════
        chunk_count = embed_result.get("total_chunks", 0)
        parsed_count = embed_result.get("processed_files", 0)

        if total_files > 0 and chunk_count > 0:
            repository.status = "ready"
            job.status = "completed"
            job.message = (
                f"Indexing complete: {total_files} files, "
                f"{parsed_count} embedded, {chunk_count} chunks. "
                f"Repository is ready for Search and Ask Repo."
            )
        elif total_files > 0:
            repository.status = "indexed"
            job.status = "completed"
            job.message = (
                f"Repository inventory complete: {total_files} files indexed. "
                f"No searchable chunks produced — keyword search only."
            )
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
        _safe_commit(db, "finalize")

        logger.info(
            "[ingest] repo=%s DONE status=%s files=%d chunks=%d",
            repository_id, repository.status, total_files, chunk_count,
        )

        return {
            "status": job.status,
            "repository_id": repository_id,
            "job_id": job_id,
            "snapshot_id": snapshot.id if snapshot else None,
            "commit_sha": commit_sha,
            "total_files": total_files,
            "primary_language": primary_language,
            "detected_frameworks": detected_frameworks,
            "total_chunks": chunk_count,
        }

    except Exception as exc:
        # ── Outer safety net — should never be reached in normal operation ──
        error_msg = f"{type(exc).__name__}: {exc}"
        logger.error("[ingest] repo=%s OUTER CATCH: %s", repository_id, error_msg, exc_info=True)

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
