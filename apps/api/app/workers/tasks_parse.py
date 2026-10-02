"""
tasks_parse.py — Semantic re-parse task (standalone, triggered by /api/v1/semantic).

Uses the same batched streaming pipeline as tasks_ingest.py (iter_ingest_file_inventory
+ parse_files_batch) instead of the old monolithic parse_repository() to avoid OOM on
large repositories.

Pipeline:
  1. [SCAN]     — detect language/framework metadata
  2. [DISCOVERY] + [PARSER] — stream files in batches, parse AST per batch
  3. [SEMANTIC] — enrich (LLM summary) + finalize (graph edges)

On semantic subsystem failure, degrades gracefully to partial mode (files remain indexed).
"""

import logging
import traceback
import time

from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.db.models.repo_job import RepoJob
from app.db.models.repository import Repository
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.db.session import WorkerSessionLocal
from app.services.semantic_service import SemanticService
from app.utils.time import utc_now
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks_parse.parse_repository_semantics")
def parse_repository_semantics(repository_id: str, job_id: str, **kwargs) -> dict:
    """
    Semantic re-parse task.  Uses the same batched streaming approach as
    tasks_ingest.py.  Safe to call on repos of any size.
    """
    from app.contracts.ingestion import IngestRequest
    from pydantic import ValidationError
    try:
        payload = IngestRequest(repository_id=repository_id, job_id=job_id, **kwargs)
    except ValidationError as e:
        return {"status": "failed", "error": f"Contract Validation Failed: {e}"}

    from app.services.ingestion_service import IngestionService
    from sqlalchemy import delete

    t0 = time.monotonic()

    def _elapsed_ms() -> float:
        return (time.monotonic() - t0) * 1000

    db = WorkerSessionLocal()

    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)

        if not repository or not job:
            return {"status": "error", "message": "Repository or job not found"}

        job.status = "running"
        job.message = "[PARSER] Semantic re-parse started (batched streaming)"
        repository.status = "parsing"
        job.started_at = utc_now()
        db.commit()

        ingestion_service = IngestionService(db)
        semantic_service = SemanticService(db)

        # ── [SCAN] Resolve local path ────────────────────────────────────────
        snapshot_path = semantic_service._get_repo_root(repository)
        if snapshot_path and snapshot_path.exists():
            local_path = snapshot_path
            snapshot = db.scalar(
                select(RepoSnapshot)
                .where(RepoSnapshot.repository_id == repository.id)
                .order_by(RepoSnapshot.created_at.desc())
                .limit(1)
            )
            commit_sha = snapshot.commit_sha if snapshot else "unknown"
        else:
            logger.info("[SCAN] No existing snapshot — cloning repo=%s", repository_id)
            local_path, commit_sha, snapshot = ingestion_service.clone_and_snapshot(repository)

        try:
            metadata = ingestion_service.detect_repo_metadata(repository, local_path)
            primary_language = metadata.get("primary_language", "unknown")
        except Exception as meta_err:
            logger.warning("[SCAN] metadata detection failed (non-fatal): %s", meta_err)
            primary_language = getattr(repository, "primary_language", "unknown") or "unknown"

        logger.info(
            "[SCAN] repo=%s lang=%s elapsed_ms=%.0f",
            repository_id, primary_language, _elapsed_ms()
        )

        # ── Clear old semantic data ─────────────────────────────────────────
        try:
            db.execute(delete(Symbol).where(Symbol.repository_id == repository_id))
            db.execute(delete(DependencyEdge).where(DependencyEdge.repository_id == repository_id))
            # Reset parse_status for all source files to allow re-parsing
            from sqlalchemy import update as _update
            db.execute(
                _update(File)
                .where(File.repository_id == repository_id)
                .where(File.file_kind.in_(["source", "test", "config", "build", "script", "doc", "markup", "style", "data"]))
                .values(parse_status="content_extracted")
            )
            db.commit()
        except Exception as clear_err:
            logger.warning("[PARSER] failed to clear old semantic data: %s", clear_err)
            try:
                db.rollback()
            except Exception:
                pass

        # ── [DISCOVERY] + [PARSER] — batched streaming ─────────────────────
        # Count ALL files in the repo (not just those needing parsing)
        import os as _os
        raw_count = sum(len(files) for _, _, files in _os.walk(str(local_path)))
        total_files = raw_count
        parsed_files = 0
        symbols_extracted = 0
        indexing_tier = "deep"

        logger.info(
            "[DISCOVERY] repo=%s total_files=%d elapsed_ms=%.0f",
            repository_id, total_files, _elapsed_ms()
        )

        for file_batch in ingestion_service.iter_ingest_file_inventory(repository, local_path):
            batch_size = len(file_batch)
            # Note: total_files already contains the total count of all files in the repo
            # batch_size is the number of files that NEED parsing (changed/new)

            # Adaptive tier downgrade based on file count
            if total_files > 15000 and indexing_tier == "deep":
                indexing_tier = "sampled"
                logger.warning(
                    "[PARSER] SAMPLED tier activated (files=%d) repo=%s",
                    total_files, repository_id
                )
            if total_files > 30000 and indexing_tier != "lightweight":
                indexing_tier = "lightweight"
                logger.warning(
                    "[PARSER] LIGHTWEIGHT tier activated (files=%d) repo=%s",
                    total_files, repository_id
                )

            if indexing_tier != "lightweight":
                try:
                    parse_result = semantic_service.parse_files_batch(
                        repository, file_batch, local_path
                    )
                    parsed_files += parse_result["parsed_files"]
                    symbols_extracted += parse_result["total_symbols"]

                    if repository.analysis_metrics is None:
                        repository.analysis_metrics = {}
                    repository.analysis_metrics["semantic_enabled"] = True
                    flag_modified(repository, "analysis_metrics")

                    logger.debug(
                        "[PARSER] batch done: parsed=%d symbols=%d repo=%s elapsed_ms=%.0f",
                        parse_result["parsed_files"], parse_result["total_symbols"],
                        repository_id, _elapsed_ms()
                    )
                except Exception as parse_err:
                    logger.error(
                        "[PARSER][ERROR] repo=%s batch failed: %s",
                        repository_id, parse_err
                    )
                    indexing_tier = "partial"
                    repository.indexing_mode = "partial"
                    if repository.analysis_metrics is None:
                        repository.analysis_metrics = {}
                    repository.analysis_metrics["semantic_enabled"] = False
                    flag_modified(repository, "analysis_metrics")

            repository.total_files = total_files
            repository.total_symbols = symbols_extracted
            try:
                db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass

        if total_files == 0:
            repository.status = "failed"
            job.status = "failed"
            job.message = "0 files discovered — repository may be empty or snapshot missing"
            job.completed_at = utc_now()
            db.commit()
            return {
                "status": "failed",
                "repository_id": repository_id,
                "job_id": job_id,
                "error": "zero files",
            }

        logger.info(
            "[DISCOVERY] repo=%s total_files=%d parsed=%d symbols=%d elapsed_ms=%.0f",
            repository_id, total_files, parsed_files, symbols_extracted, _elapsed_ms()
        )

        # ── [SEMANTIC] — enrich + finalize ──────────────────────────────────
        if indexing_tier not in ("lightweight", "partial"):
            try:
                logger.info(
                    "[SEMANTIC] enriching with LLM summary repo=%s elapsed_ms=%.0f",
                    repository_id, _elapsed_ms()
                )
                semantic_service.enrich_repository(repository)

                logger.info(
                    "[GRAPH] building dependency graph repo=%s elapsed_ms=%.0f",
                    repository_id, _elapsed_ms()
                )
                finalize_result = semantic_service.finalize_parsing(repository)

                from app.services.repo_intelligence_service import RepoIntelligenceService
                intel_service = RepoIntelligenceService(db)
                intel_service.build_repo_intelligence(repository)

                repository.status = "parsed"
                db.commit()
                logger.info(
                    "[SEMANTIC] complete repo=%s symbols=%d elapsed_ms=%.0f",
                    repository_id, finalize_result.get("total_symbols", 0), _elapsed_ms()
                )
            except Exception as enrich_err:
                logger.error(
                    "[SEMANTIC][ERROR] repo=%s enrichment/finalize failed: %s",
                    repository_id, enrich_err
                )
                indexing_tier = "partial"
                repository.indexing_mode = "partial"
                if repository.analysis_metrics is None:
                    repository.analysis_metrics = {}
                repository.analysis_metrics["semantic_enabled"] = False
                flag_modified(repository, "analysis_metrics")
                repository.status = "parsed"  # files remain accessible
                try:
                    db.commit()
                except Exception:
                    db.rollback()
        else:
            repository.status = "parsed"
            try:
                db.commit()
            except Exception:
                db.rollback()

        job.status = "completed"
        job.completed_at = utc_now()
        job.message = (
            f"[PARSER] Re-parse complete (tier={indexing_tier}): "
            f"files={total_files} parsed={parsed_files} symbols={symbols_extracted} "
            f"elapsed_ms={_elapsed_ms():.0f}"
        )
        db.commit()

        return {
            "status": "completed",
            "repository_id": repository_id,
            "job_id": job_id,
            "snapshot_id": snapshot.id if snapshot else None,
            "commit_sha": commit_sha,
            "total_files": total_files,
            "parsed_files": parsed_files,
            "total_symbols": symbols_extracted,
            "primary_language": primary_language,
            "indexing_tier": indexing_tier,
            "elapsed_ms": round(_elapsed_ms(), 1),
        }

    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {str(exc)}"
        logger.error("[PARSER][OUTER ERROR] repo=%s: %s\n%s", repository_id, error_msg, traceback.format_exc())

        try:
            db.rollback()
            repository = db.get(Repository, repository_id)
            job = db.get(RepoJob, job_id)
            if job:
                job.status = "failed"
                job.message = f"Semantic parsing failed: {error_msg}"
                job.completed_at = utc_now()
            if repository:
                repository.status = "failed"
            db.commit()
        except Exception as inner:
            logger.error("[PARSER] recovery commit also failed: %s", inner)

        return {
            "status": "failed",
            "repository_id": repository_id,
            "job_id": job_id,
            "error": error_msg,
        }

    finally:
        db.close()
