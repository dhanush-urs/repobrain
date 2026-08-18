"""
tasks_ingest.py — Isolated stage pipeline for deterministic indexing.

Refactored from monolithic index_repository into a Celery Chain:
  1. [CLONE] + [SCAN]   — git clone / fetch + language detection
  2. [DISCOVERY]+[AST]  — batched AST extraction
  3. [SEMANTIC]         — LLM enrichment
  4. [GRAPH]            — dependency + intelligence graph
  5. [FINALIZE]         — embeddings dispatch and DB status

Hardened with:
  - RepositoryPipelineRun persistence
  - PostgreSQL advisory locking
  - Idempotent checkpoints
  - Resumable orchestrator
"""

import logging
import time
import traceback
from pathlib import Path
import os
from billiard.exceptions import SoftTimeLimitExceeded
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy import delete

from app.db.models.repo_job import RepoJob
from app.db.models.repository import Repository
from app.db.session import WorkerSessionLocal
from app.services.ingestion_service import IngestionService
from app.services.pipeline_orchestrator import PipelineOrchestrator
from app.utils.time import utc_now
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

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

# ---------------------------------------------------------------------------
# Stage 1: Clone and Scan
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_clone_and_scan", bind=True)
def stage_clone_and_scan(self, repository_id: str, job_id: str, **kwargs) -> dict:
    t0 = time.monotonic()
    def _elapsed(): return (time.monotonic() - t0) * 1000
    db = WorkerSessionLocal()
    orchestrator = PipelineOrchestrator(db)
    
    # Concurrency control
    if not orchestrator.acquire_lock(repository_id):
        _log("warning", repository_id, "locked", "Failed to acquire lock for clone_and_scan")
        db.close()
        # Delay and retry implicitly handled by Celery or fail fast
        return {"status": "failed", "error": "Concurrent execution blocked by advisory lock"}

    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        if not repository or not job:
            return {"status": "failed", "error": "Repository or job not found"}
        
        run = orchestrator.get_or_create_pipeline_run(repository_id, job_id)
        if orchestrator.should_skip_stage(run, "clone"):
            _log("info", repository_id, "clone", "Stage previously completed, bypassing.")
            return {
                "status": "success",
                "repository_id": repository_id,
                "job_id": job_id,
                "local_path": str(repository.local_path) if repository.local_path else None,
                "commit_sha": kwargs.get("commit_sha", "unknown"),
                "primary_language": repository.primary_language,
                "detected_frameworks": repository.detected_frameworks,
                "elapsed_ms": 0
            }

        orchestrator.mark_stage_started(run, "clone", worker_id=self.request.hostname)
        job.status = "running"
        job.started_at = utc_now()
        repository.status = "cloning"
        _safe_commit(db, "stage:cloning", repo_id=repository_id, status="cloning")

        ingestion_service = IngestionService(db)
        try:
            local_path, commit_sha, snapshot = ingestion_service.clone_and_snapshot(repository)
            if not local_path or not local_path.exists():
                raise ValueError("Clone completed but local path does not exist")
            
            repository.status = "classifying"
            _safe_commit(db, "stage:classifying", repo_id=repository_id, status="classifying")
            
            metadata = ingestion_service.detect_repo_metadata(repository, local_path)
            primary_language = metadata.get("primary_language") or "unknown"
            detected_frameworks = metadata.get("detected_frameworks") or "none"
            _safe_commit(db, "classify", repo_id=repository_id, status="classifying")
            
            # Persist checkpoint metrics
            import copy
            current_metrics = copy.deepcopy(run.stage_metrics) if run.stage_metrics else {}
            stage_data = current_metrics.get("clone", {})
            stage_data["duration_ms"] = _elapsed()
            stage_data.update({
                "local_path": str(local_path),
                "commit_sha": commit_sha,
                "primary_language": primary_language,
                "detected_frameworks": detected_frameworks
            })
            current_metrics["clone"] = stage_data
            run.stage_metrics = current_metrics
            run.stage_status = "completed"
            flag_modified(run, "stage_metrics")
            db.commit()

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
            # Immediately surface failure to UI — set status=failed and commit BEFORE
            # calling the healer, which may introduce a delay (backoff scheduling).
            # The healer will overwrite status="retrying" if a retry is scheduled,
            # but this ensures no window where the UI is stuck on "cloning".
            _log("error", repository_id, "clone_failed", f"Clone failed: {clone_err}", elapsed_ms=_elapsed())
            repository.status = "failed"
            if job:
                job.status = "failed"
                job.message = f"Clone failed: {str(clone_err)[:500]}"
            _safe_commit(db, "clone_failed_immediate", repo_id=repository_id, status="failed")
            from app.services.indexing_healer import IndexingHealer
            IndexingHealer(db).handle_failure(repository, job, clone_err, failed_stage="clone")
            orchestrator.mark_stage_failed(run, "clone", str(clone_err))
            return {"status": "failed", "repository_id": repository_id, "job_id": job_id, "error": str(clone_err)}
    finally:
        orchestrator.release_lock(repository_id)
        db.close()

# ---------------------------------------------------------------------------
# Stage 2: AST Discovery and Parse
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_ast_discovery_and_parse", bind=True)
def stage_ast_discovery_and_parse(self, prev_result: dict) -> dict:
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result
    
    t0 = time.monotonic()
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    local_path_str = prev_result.get("local_path")
    if not local_path_str: return {"status": "failed", "error": "No local path propagated"}
    local_path = Path(local_path_str)
    
    db = WorkerSessionLocal()
    orchestrator = PipelineOrchestrator(db)

    if not orchestrator.acquire_lock(repository_id):
        db.close()
        return {"status": "failed", "error": "Concurrent execution blocked by advisory lock"}

    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        if not repository or not job: return {"status": "failed", "error": "Not found"}

        run = orchestrator.get_or_create_pipeline_run(repository_id, job_id)
        if orchestrator.should_skip_stage(run, "parse"):
            _log("info", repository_id, "parse", "Stage previously completed, bypassing.")
            metrics = run.stage_metrics.get("parse", {})
            prev_result.update({
                "total_files": metrics.get("total_files", 0),
                "parsed_files": metrics.get("parsed_files", 0),
                "indexing_tier": metrics.get("indexing_tier", "deep"),
            })
            return prev_result

        orchestrator.mark_stage_started(run, "parse", worker_id=self.request.hostname)
        repository.status = "indexing"
        _safe_commit(db, "stage:indexing", repo_id=repository_id, status="indexing")

        from app.services.semantic_service import SemanticService
        from app.db.models.symbol import Symbol
        from app.db.models.dependency_edge import DependencyEdge
        semantic_service = SemanticService(db)
        ingestion_service = IngestionService(db)

        # Idempotency: removed blanket delete; SemanticService selectively deletes now.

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
                        _log("error", repository_id, "parse_batch_failed", f"Failed to parse batch of {batch_size} files: {e}")
                        # If a batch fails, we log it but don't instantly terminate. We check symbols at the end.

                repository.total_files = total_files
                repository.total_symbols = symbols_extracted
                _safe_commit(db, "batch_progress", repo_id=repository_id, status="indexing")

            if total_files == 0:
                raise ValueError("0 files ingested — repository scan returned empty file tree.")

            if symbols_extracted == 0 and indexing_tier != "lightweight":
                # Query DB for files whose language has an AST parser before deciding to fail.
                # Non-parseable-language repos (Go, Rust, Ruby, C, etc.) legitimately have 0 symbols.
                from sqlalchemy import select, func as _func
                from app.db.models.file import File as _File
                parseable_count = db.execute(
                    select(_func.count(_File.id)).where(
                        _File.repository_id == repository_id,
                        _File.parse_status == "content_extracted",
                        _File.language.in_(["Python", "JavaScript", "TypeScript", "Java"])
                    )
                ).scalar() or 0

                if parseable_count > 0:
                    # We had parseable files but still got 0 symbols — AST parsers crashed silently.
                    raise ValueError(
                        f"Zero symbols parsed despite {parseable_count} parseable files. "
                        "AST parsers may be crashing silently — check worker logs for parser exceptions."
                    )
                else:
                    # Non-parseable-language repo (Go, Rust, Ruby, etc.) — expected, do NOT fail.
                    _log(
                        "info", repository_id, "parse",
                        "No symbols extracted — no Python/JS/Java files present. "
                        "Continuing with file-level analysis only."
                    )


            elapsed = (time.monotonic() - t0) * 1000
            orchestrator.mark_stage_completed(run, "parse", duration_ms=elapsed, metrics={
                "total_files": total_files,
                "parsed_files": parsed_files,
                "symbols_extracted": symbols_extracted,
                "indexing_tier": indexing_tier
            })

            prev_result.update({
                "total_files": total_files,
                "parsed_files": parsed_files,
                "indexing_tier": indexing_tier,
                "elapsed_ms": prev_result.get("elapsed_ms", 0) + elapsed
            })
            return prev_result

        except Exception as ingest_err:
            from app.services.indexing_healer import IndexingHealer
            IndexingHealer(db).handle_failure(repository, job, ingest_err, failed_stage="ingest")
            orchestrator.mark_stage_failed(run, "parse", str(ingest_err))
            prev_result["status"] = "failed"
            return prev_result
    finally:
        orchestrator.release_lock(repository_id)
        db.close()

# ---------------------------------------------------------------------------
# Stage 3: Semantic Enrichment
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_semantic_enrichment", bind=True)
def stage_semantic_enrichment(self, prev_result: dict) -> dict:
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result
    # BUG FIX: Only skip semantic for "lightweight" (>30k files). "partial" means graph was degraded
    # but semantic may still be valuable and must NOT be skipped on retries.
    if prev_result.get("indexing_tier") == "lightweight": return prev_result

    t0 = time.monotonic()
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    db = WorkerSessionLocal()
    orchestrator = PipelineOrchestrator(db)
    
    if not orchestrator.acquire_lock(repository_id):
        db.close()
        return {"status": "failed", "error": "Concurrent execution blocked by advisory lock"}

    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        
        run = orchestrator.get_or_create_pipeline_run(repository_id, job_id)
        if orchestrator.should_skip_stage(run, "semantic"):
            return prev_result

        import os
        if os.getenv("REPOBRAIN_DEBUG_STAGES") == "clone,parse":
            _log("info", repository_id, "semantic", "Skipping due to REPOBRAIN_DEBUG_STAGES=clone,parse")
            return prev_result

        # NOTE: Semantic enrichment (LLM repo summary) does NOT require symbols.
        # It reads README + manifest files which are always present regardless of language.

        orchestrator.mark_stage_started(run, "semantic", worker_id=self.request.hostname)
        repository.status = "parsing"
        _safe_commit(db, "stage:parsing", repo_id=repository_id, status="parsing")
        
        from app.services.semantic_service import SemanticService
        from app.services.repo_intelligence_service import RepoIntelligenceService
        
        try:
            SemanticService(db).enrich_repository(repository)
            # FAST PATH: build early architecture and business domains
            RepoIntelligenceService(db).build_repo_intelligence(repository)
            
            if repository.total_files > 50000:
                repository.status = "indexing_graph"
                _safe_commit(db, "stage:fast_indexing_completed", repo_id=repository_id, status="indexing_graph")
            else:
                repository.status = "indexing_graph"
                _safe_commit(db, "stage:indexing_graph", repo_id=repository_id, status="indexing_graph")
            orchestrator.mark_stage_completed(run, "semantic", duration_ms=(time.monotonic() - t0) * 1000)
        except Exception as e:
            logger.error("[SEMANTIC][ERROR] enrichment failed: %s", e)
            orchestrator.mark_stage_failed(run, "semantic", str(e), degraded=True)
            prev_result["indexing_tier"] = "partial"
            
        prev_result["elapsed_ms"] = prev_result.get("elapsed_ms", 0) + (time.monotonic() - t0) * 1000
        return prev_result
    finally:
        orchestrator.release_lock(repository_id)
        db.close()

# ---------------------------------------------------------------------------
# Stage 4: Graph Generation
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_graph_generation", bind=True)
def stage_graph_generation(self, prev_result: dict) -> dict:
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result
    # BUG FIX: Only skip graph for "lightweight" repos. "partial" from a prior run must not
    # permanently block graph generation on retry.
    if prev_result.get("indexing_tier") == "lightweight": return prev_result

    t0 = time.monotonic()
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    db = WorkerSessionLocal()
    orchestrator = PipelineOrchestrator(db)
    
    if not orchestrator.acquire_lock(repository_id):
        db.close()
        return {"status": "failed", "error": "Concurrent execution blocked by advisory lock"}

    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        
        run = orchestrator.get_or_create_pipeline_run(repository_id, job_id)
        if orchestrator.should_skip_stage(run, "graph"):
            return prev_result

        import os
        if os.getenv("REPOBRAIN_DEBUG_STAGES") == "clone,parse":
            _log("info", repository_id, "graph", "Skipping due to REPOBRAIN_DEBUG_STAGES=clone,parse")
            return prev_result

        # Graceful graph generation: if there are no symbols (non-parseable-language repo),
        # build a file-level graph only rather than raising and marking the repo failed.
        from sqlalchemy import select, func
        from app.db.models.symbol import Symbol
        symbol_count = db.execute(select(func.count(Symbol.id)).where(Symbol.repository_id == repository_id)).scalar() or 0
        if symbol_count == 0:
            logger.warning(
                "[graph] repo=%s No symbols in DB — will attempt file-level dependency graph only.",
                repository_id
            )

        orchestrator.mark_stage_started(run, "graph", worker_id=self.request.hostname)
        from app.services.semantic_service import SemanticService
        from app.services.repo_intelligence_service import RepoIntelligenceService
        
        try:
            SemanticService(db).finalize_parsing(repository)
            orchestrator.mark_stage_completed(run, "graph", duration_ms=(time.monotonic() - t0) * 1000)
        except Exception as e:
            logger.error("[GRAPH][ERROR] graph build failed: %s", e)
            orchestrator.mark_stage_failed(run, "graph", str(e), degraded=True)
            prev_result["indexing_tier"] = "partial"
            
        prev_result["elapsed_ms"] = prev_result.get("elapsed_ms", 0) + (time.monotonic() - t0) * 1000
        return prev_result
    finally:
        orchestrator.release_lock(repository_id)
        db.close()

# ---------------------------------------------------------------------------
# Stage 5: Embedding Generation
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_embed_generation", bind=True)
def stage_embed_generation(self, prev_result: dict) -> dict:
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result
    
    total_files = prev_result.get("total_files", 0)
    if total_files > 50000:
        return prev_result

    t0 = time.monotonic()
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    db = WorkerSessionLocal()
    orchestrator = PipelineOrchestrator(db)
    
    if not orchestrator.acquire_lock(repository_id):
        db.close()
        return {"status": "failed", "error": "Concurrent execution blocked by advisory lock"}

    try:
        repository = db.get(Repository, repository_id)
        run = orchestrator.get_or_create_pipeline_run(repository_id, job_id)
        if orchestrator.should_skip_stage(run, "embed"):
            return prev_result

        orchestrator.mark_stage_started(run, "embed", worker_id=self.request.hostname)
        
        try:
            from app.workers.tasks_embed import embed_repository
            # We call it synchronously within this stage
            embed_repository(repository_id, job_id)
            orchestrator.mark_stage_completed(run, "embed", duration_ms=(time.monotonic() - t0) * 1000)
        except Exception as e:
            logger.error("[EMBED][ERROR] embedding failed: %s", e)
            orchestrator.mark_stage_failed(run, "embed", str(e), degraded=True)
            prev_result["indexing_tier"] = "partial"
            
        prev_result["elapsed_ms"] = prev_result.get("elapsed_ms", 0) + (time.monotonic() - t0) * 1000
        return prev_result
    finally:
        orchestrator.release_lock(repository_id)
        db.close()

# ---------------------------------------------------------------------------
# Stage 6: Finalize Indexing
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.stage_finalize_indexing", bind=True)
def stage_finalize_indexing(self, prev_result: dict) -> dict:
    if prev_result.get("status") in ("failed", "cancelled"): return prev_result

    t0 = time.monotonic()
    repository_id = prev_result["repository_id"]
    job_id = prev_result["job_id"]
    # BUG FIX: Separate discovered files from actually AST-analyzed files.
    total_files = prev_result.get("total_files", 0)
    analyzed_files = prev_result.get("parsed_files", 0)  # files that went through AST parsing
    db = WorkerSessionLocal()
    orchestrator = PipelineOrchestrator(db)
    
    if not orchestrator.acquire_lock(repository_id):
        db.close()
        return {"status": "failed", "error": "Concurrent execution blocked by advisory lock"}

    try:
        repository = db.get(Repository, repository_id)
        job = db.get(RepoJob, job_id)
        
        run = orchestrator.get_or_create_pipeline_run(repository_id, job_id)
        if orchestrator.should_skip_stage(run, "finalize"):
            return prev_result

        orchestrator.mark_stage_started(run, "finalize", worker_id=self.request.hostname)
        
        if total_files > 50000:
            if job and job.status != "completed":
                job.message = (
                    f"SAFE MODE: {total_files} files discovered, {analyzed_files} analyzed. "
                    "Embeddings disabled for large repository."
                )
        else:
            if job and job.message == "Fast indexing complete. Ask Repo is ready. Graph and Embeddings running in background.":
                job.message = (
                    f"Repository indexed: {total_files} files discovered, "
                    f"{analyzed_files} files analyzed."
                )

        if job:
            repository.retry_count = 0
            repository.failure_type = None
            repository.failure_stage = None
            repository.failure_reason = None
            repository.traceback_summary = None
            repository.last_error = None

        import resource
        import sys
        repository.indexing_duration_sec = (prev_result.get("elapsed_ms", 0) + (time.monotonic() - t0) * 1000) / 1000.0
        # file_count_processed = AST-analyzed files (not total discovered files)
        repository.file_count_processed = analyzed_files
        repository.total_files = total_files
        repository.parser_language = prev_result.get("primary_language")
        
        divisor = 1024.0 * 1024.0 if sys.platform == 'darwin' else 1024.0
        peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / divisor
        repository.memory_peak_mb = peak_mb

        if job and not job.completed_at:
            job.completed_at = utc_now()
        run.completed_at = utc_now()
        
        # ── Atomic Readiness Check ──────────────────────
        from app.services.ingestion_service import IngestionService
        ingestion_service = IngestionService(db)
        is_ready = ingestion_service.is_repository_ready(repository_id)
        
        if is_ready:
            repository.status = "ready"
            repository.ready_at = utc_now()
            if job:
                job.status = "completed"
            logger.info("[finalize] pipeline ready for repo=%s", repository_id)
        else:
            repository.status = "failed"
            repository.failure_reason = "Finalization failed: Missing required ingestion artifacts (AST, Graph, or Embeddings)."
            if job:
                job.status = "failed"
            logger.info("[finalize] pipeline failed for repo=%s", repository_id)

        elapsed = (time.monotonic() - t0) * 1000
        # This will commit the pipeline run, the repository status, and the job status in one transaction.
        orchestrator.mark_stage_completed(run, "finalize", duration_ms=elapsed, metrics={
            "peak_memory_mb": peak_mb,
            "total_duration_sec": repository.indexing_duration_sec,
            "is_ready": is_ready
        })
        
        # ── Build Repository Brain summaries (non-fatal) ──────────────────────
        if is_ready:
            try:
                from app.services.repo_brain_service import RepoBrainService
                brain = RepoBrainService(db)
                brain.build_brain(repository_id)
                logger.info("[finalize] Repository brain built for repo=%s", repository_id)
            except Exception as _brain_err:
                # Brain build failure must NOT fail the pipeline
                logger.warning("[finalize] Brain build failed (non-fatal): %s", _brain_err)

        prev_result["status"] = "completed" if is_ready else "failed"
        prev_result["elapsed_ms"] = prev_result.get("elapsed_ms", 0) + elapsed
        return prev_result
    finally:
        orchestrator.release_lock(repository_id)
        db.close()

# ---------------------------------------------------------------------------
# Monolithic entrypoint replacement
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_ingest.index_repository")
def index_repository(repository_id: str, job_id: str, **kwargs) -> dict:
    from celery import chain
    
    # Creates the initial pipeline DB record synchronously before backgrounding
    db = WorkerSessionLocal()
    try:
        PipelineOrchestrator(db).get_or_create_pipeline_run(repository_id, job_id)
    finally:
        db.close()

    c = chain(
        stage_clone_and_scan.s(repository_id, job_id),
        stage_ast_discovery_and_parse.s(),
        stage_semantic_enrichment.s(),
        stage_graph_generation.s(),
        stage_embed_generation.s(),
        stage_finalize_indexing.s()
    )
    
    sync_mode = os.getenv("REPOBRAIN_SYNC_MODE", "false").lower() == "true"
    if sync_mode:
        result = c.apply()
        return result.get() if result else {"status": "failed"}
    else:
        c.apply_async()
        return {"status": "dispatched", "pipeline": "isolated_stages"}
