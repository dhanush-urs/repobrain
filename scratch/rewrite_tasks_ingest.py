import sys

CONTENT = """\"\"\"
tasks_ingest.py — Isolated stage pipeline for deterministic indexing.

Refactored from monolithic index_repository into a Celery Chain:
  1. [CLONE] + [SCAN]   — git clone / fetch + language detection
  2. [DISCOVERY]+[AST]  — batched AST extraction
  3. [SEMANTIC]         — LLM enrichment
  4. [GRAPH]            — dependency + intelligence graph
  5. [FINALIZE]         — embeddings dispatch and DB status

On any stage failure:
  - Failure is classified (auth / not_found / timeout / parser_error / etc.)
  - IndexingHealer decides: retry, block, or accept partial success
  - The chain safely bypasses downstream stages if an upstream stage fails.
\"\"\"

import logging
import time
import traceback
from pathlib import Path
from billiard.exceptions import SoftTimeLimitExceeded
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy import delete

from app.db.models.repo_job import RepoJob
from app.db.models.repository import Repository
from app.db.session import WorkerSessionLocal
from app.services.ingestion_service import IngestionService
from app.utils.time import utc_now
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Structured log helper
# ---------------------------------------------------------------------------

def _log(level: str, repo_id: str, status: str, msg: str, elapsed_ms: float | None = None, **extra) -> None:
    parts = [f"[ingest] repo={repo_id} status={status}"]
    if elapsed_ms is not None:
        parts.append(f"elapsed_ms={elapsed_ms:.0f}")
    parts.append(msg)
    for k, v in extra.items():
        parts.append(f"{k}={v}")
    line = " ".join(parts)
    getattr(logger, level)(line)

def _safe_commit(db, label: str = "", repo_id: str = "", status: str = "") -> bool:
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

def _update_stage(db, job: RepoJob, repository: Repository, status: str, message: str, repo_id: str = "", elapsed_ms: float | None = None) -> None:
    try:
        if job:
            job.message = message
        if repository:
            repository.status = status
        _safe_commit(db, f"stage:{status}", repo_id=repo_id, status=status)
        _log("info", repo_id or (repository.id if repository else "?"), status, f"STAGE TRANSITION: {message}", elapsed_ms=elapsed_ms)
    except Exception as e:
        logger.warning("[ingest] _update_stage failed repo=%s: %s", repo_id, e)

# ---------------------------------------------------------------------------
# Stage 1: Clone and Scan
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_clone_and_scan", bind=True)
def stage_clone_and_scan(self, repository_id: str, job_id: str, **kwargs) -> dict:
    t0 = time.monotonic()
    def _elapsed(): return (time.monotonic() - t0) * 1000
    db = WorkerSessionLocal()
    _log("info", repository_id, "starting", "TASK STARTED — pipeline beginning", elapsed_ms=0)
    
    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        if not repository or not job:
            return {"status": "failed", "error": "Repository or job not found"}
        if job.status == "cancelled":
            return {"status": "cancelled", "message": "Superseded"}
            
        import os
        if os.environ.get("FORCE_FRESH_ANALYSIS", "false").lower() == "true":
            try:
                from app.services.graph_engine import GraphEngine
                GraphEngine().clear_repository(repository_id)
            except Exception:
                pass

        job.status = "running"
        job.started_at = utc_now()
        _update_stage(db, job, repository, "cloning", "Stage: [CLONE] — Cloning repository snapshot", repo_id=repository_id, elapsed_ms=_elapsed())

        ingestion_service = IngestionService(db)
        try:
            local_path, commit_sha, snapshot = ingestion_service.clone_and_snapshot(repository)
            if not local_path or not local_path.exists():
                raise ValueError(f"Clone completed but local path does not exist")
            
            _log("info", repository_id, "cloning", "CLONE OK", elapsed_ms=_elapsed(), path=str(local_path), sha=commit_sha[:8])
            
            _update_stage(db, job, repository, "classifying", "Stage: [SCAN] — Detecting frameworks and languages", repo_id=repository_id, elapsed_ms=_elapsed())
            metadata = ingestion_service.detect_repo_metadata(repository, local_path)
            primary_language = metadata.get("primary_language") or "unknown"
            detected_frameworks = metadata.get("detected_frameworks") or "none"
            _safe_commit(db, "classify", repo_id=repository_id, status="classifying")
            
            return {
                "status": "success",
                "repository_id": repository_id,
                "job_id": job_id,
                "local_path": str(local_path),
                "commit_sha": commit_sha,
                "snapshot_id": snapshot.id if snapshot else None,
                "primary_language": primary_language,
                "detected_frameworks": detected_frameworks,
                "elapsed_ms": _elapsed()
            }
        except Exception as clone_err:
            from app.services.indexing_healer import IndexingHealer
            result = IndexingHealer(db).handle_failure(repository, job, clone_err, failed_stage="clone")
            return {"status": "failed", "repository_id": repository_id, "job_id": job_id, "error": str(clone_err)}
    finally:
        db.close()

# ---------------------------------------------------------------------------
# Stage 2: AST Discovery and Parse
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_ast_discovery_and_parse")
def stage_ast_discovery_and_parse(prev_result: dict) -> dict:
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result
    
    t0 = time.monotonic()
    def _elapsed(): return prev_result.get("elapsed_ms", 0) + (time.monotonic() - t0) * 1000
    
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    local_path = Path(prev_result["local_path"])
    db = WorkerSessionLocal()
    
    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        if not repository or not job: return {"status": "failed", "error": "Not found"}

        _update_stage(db, job, repository, "indexing", "Stage: [DISCOVERY]+[PARSER] — Reading files and parsing semantics in batches", repo_id=repository_id, elapsed_ms=_elapsed())

        from app.services.semantic_service import SemanticService
        from app.db.models.symbol import Symbol
        from app.db.models.dependency_edge import DependencyEdge
        semantic_service = SemanticService(db)
        ingestion_service = IngestionService(db)

        try:
            semantic_service.db.execute(delete(Symbol).where(Symbol.repository_id == repository_id))
            semantic_service.db.execute(delete(DependencyEdge).where(DependencyEdge.repository_id == repository_id))
            semantic_service.db.commit()
        except Exception:
            pass

        total_files = 0
        parsed_files = 0
        symbols_extracted = 0
        indexing_tier = "deep"

        try:
            for file_batch in ingestion_service.iter_ingest_file_inventory(repository, local_path):
                batch_size = len(file_batch)
                total_files += batch_size
                
                if total_files > 15000 and indexing_tier == "deep":
                    indexing_tier = "sampled"
                if total_files > 30000 and indexing_tier != "lightweight":
                    indexing_tier = "lightweight"

                if indexing_tier != "lightweight":
                    try:
                        parse_result = semantic_service.parse_files_batch(repository, file_batch, local_path)
                        parsed_files += parse_result["parsed_files"]
                        symbols_extracted += parse_result["total_symbols"]
                        if repository.analysis_metrics is None: repository.analysis_metrics = {}
                        repository.analysis_metrics["semantic_enabled"] = True
                        flag_modified(repository, "analysis_metrics")
                    except Exception as e:
                        indexing_tier = "partial"
                        repository.indexing_mode = "partial"
                        if repository.analysis_metrics is None: repository.analysis_metrics = {}
                        repository.analysis_metrics["semantic_enabled"] = False
                        flag_modified(repository, "analysis_metrics")
                        _safe_commit(db, "partial_degrade", repo_id=repository_id, status="indexing")

                repository.total_files = total_files
                repository.total_symbols = symbols_extracted
                _safe_commit(db, "batch_progress", repo_id=repository_id, status="indexing")

            if total_files == 0:
                raise ValueError("0 files ingested")

            prev_result.update({
                "total_files": total_files,
                "parsed_files": parsed_files,
                "indexing_tier": indexing_tier,
                "elapsed_ms": _elapsed()
            })
            return prev_result

        except Exception as ingest_err:
            from app.services.indexing_healer import IndexingHealer
            IndexingHealer(db).handle_failure(repository, job, ingest_err, failed_stage="ingest")
            prev_result["status"] = "failed"
            return prev_result
    finally:
        db.close()

# ---------------------------------------------------------------------------
# Stage 3: Semantic Enrichment
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_semantic_enrichment")
def stage_semantic_enrichment(prev_result: dict) -> dict:
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result
    if prev_result.get("indexing_tier") in ("lightweight", "partial"): return prev_result

    t0 = time.monotonic()
    def _elapsed(): return prev_result.get("elapsed_ms", 0) + (time.monotonic() - t0) * 1000
    
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    db = WorkerSessionLocal()
    
    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        
        _update_stage(db, job, repository, "parsing", "Stage: [SEMANTIC] — Enriching repository with LLM summary", repo_id=repository_id, elapsed_ms=_elapsed())
        from app.services.semantic_service import SemanticService
        try:
            SemanticService(db).enrich_repository(repository)
        except Exception as e:
            logger.error("[SEMANTIC][ERROR] enrichment failed: %s", e)
            prev_result["indexing_tier"] = "partial"
            
        prev_result["elapsed_ms"] = _elapsed()
        return prev_result
    finally:
        db.close()

# ---------------------------------------------------------------------------
# Stage 4: Graph Generation
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_graph_generation")
def stage_graph_generation(prev_result: dict) -> dict:
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result
    if prev_result.get("indexing_tier") in ("lightweight", "partial"): return prev_result

    t0 = time.monotonic()
    def _elapsed(): return prev_result.get("elapsed_ms", 0) + (time.monotonic() - t0) * 1000
    
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    db = WorkerSessionLocal()
    
    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        
        _update_stage(db, job, repository, "parsing", "Stage: [GRAPH] — Building dependency intelligence graph", repo_id=repository_id, elapsed_ms=_elapsed())
        from app.services.semantic_service import SemanticService
        from app.services.repo_intelligence_service import RepoIntelligenceService
        
        try:
            SemanticService(db).finalize_parsing(repository)
            RepoIntelligenceService(db).build_repo_intelligence(repository)
            repository.status = "parsed"
            _safe_commit(db, "parse_done", repo_id=repository_id, status="parsed")
        except Exception as e:
            logger.error("[GRAPH][ERROR] graph build failed: %s", e)
            prev_result["indexing_tier"] = "partial"
            
        prev_result["elapsed_ms"] = _elapsed()
        return prev_result
    finally:
        db.close()

# ---------------------------------------------------------------------------
# Stage 5: Finalize Indexing
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_finalize_indexing")
def stage_finalize_indexing(prev_result: dict) -> dict:
    # If a previous stage failed, ensure the db is clean and skip.
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result

    t0 = time.monotonic()
    def _elapsed(): return prev_result.get("elapsed_ms", 0) + (time.monotonic() - t0) * 1000
    
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    total_files = prev_result.get("total_files", 0)
    db = WorkerSessionLocal()
    
    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        
        if total_files > 50000:
            repository.status = "ready"
            job.status = "completed"
            job.message = f"SAFE MODE: {total_files} files ingested. Embeddings disabled."
        else:
            repository.status = "ready"
            job.status = "completed"
            job.message = f"Repository indexed: {total_files} files. Embeddings backgrounding."
            try:
                from app.workers.tasks_embed import embed_repository
                embed_repository.apply_async(args=[repository_id, job_id], countdown=2)
            except Exception:
                pass

        if job.status == "completed":
            repository.retry_count = 0
            repository.failure_type = None
            repository.failure_stage = None
            repository.failure_reason = None
            repository.traceback_summary = None
            repository.last_error = None

        import resource
        import sys
        repository.indexing_duration_sec = _elapsed() / 1000.0
        repository.file_count_processed = total_files
        repository.parser_language = prev_result.get("primary_language")
        
        divisor = 1024.0 * 1024.0 if sys.platform == 'darwin' else 1024.0
        repository.memory_peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / divisor

        job.completed_at = utc_now()
        _safe_commit(db, "finalize_pipeline", repo_id=repository_id, status="ready")
        
        prev_result["status"] = "completed"
        prev_result["elapsed_ms"] = _elapsed()
        return prev_result
    finally:
        db.close()

# ---------------------------------------------------------------------------
# Monolithic entrypoint replacement
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.index_repository")
def index_repository(repository_id: str, job_id: str, **kwargs) -> dict:
    \"\"\"
    Backwards-compatible entrypoint for dispatch_task.
    Builds the isolated Celery chain and executes it.
    \"\"\"
    from celery import chain
    import os
    
    c = chain(
        stage_clone_and_scan.s(repository_id, job_id),
        stage_ast_discovery_and_parse.s(),
        stage_semantic_enrichment.s(),
        stage_graph_generation.s(),
        stage_finalize_indexing.s()
    )
    
    sync_mode = os.getenv("REPOBRAIN_SYNC_MODE", "false").lower() == "true"
    if sync_mode:
        # In sync mode, chain.apply() runs all stages sequentially in the same thread.
        result = c.apply()
        return result.get() if result else {"status": "failed"}
    else:
        c.apply_async()
        return {"status": "dispatched", "pipeline": "isolated_stages"}

"""

with open("scratch/rewrite_tasks_ingest.py", "w") as f:
    f.write(CONTENT)
