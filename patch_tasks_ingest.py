import re

with open("apps/api/app/workers/tasks_ingest.py", "r") as f:
    content = f.read()

# Replace STAGE 3 and STAGE 4 with the batching logic
# The block starts with "        # ════════════════════════════════════════════════════════════════════\n        # STAGE 3: INGEST"
# And ends with "        # ════════════════════════════════════════════════════════════════════\n        # STAGE 5: EMBED"

start_marker = "        # ════════════════════════════════════════════════════════════════════\n        # STAGE 3: INGEST (file inventory)"
end_marker = "        # ════════════════════════════════════════════════════════════════════\n        # STAGE 5: EMBED"

if start_marker in content and end_marker in content:
    start_idx = content.find(start_marker)
    end_idx = content.find(end_marker)

    new_block = """        # ════════════════════════════════════════════════════════════════════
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
                    parse_result = semantic_service.parse_files_batch(repository, file_batch, local_path)
                    parsed_files += parse_result["parsed_files"]
                    symbols_extracted += parse_result["total_symbols"]

                # Expose real-time progress metrics (saved to db)
                repository.total_files = total_files
                repository.total_symbols = symbols_extracted
                _safe_commit(db, "batch_progress", repo_id=repository_id, status="indexing")
                
                _log("info", repository_id, "indexing",
                     f"Batch processed: +{batch_size} files. Total files: {total_files}, parsed: {parsed_files}, symbols: {symbols_extracted}",
                     elapsed_ms=_elapsed())

            if total_files == 0:
                raise ValueError("File discovery returned 0 files. Repository may be empty.")

            if indexing_tier != "lightweight":
                job.message = "Stage: PARSE — Building repository intelligence"
                _safe_commit(db, "intel_start", repo_id=repository_id, status="parsing")
                
                semantic_service.enrich_repository(repository)
                semantic_service.finalize_parsing(repository)
                
                intel_service = RepoIntelligenceService(db)
                intel_service.build_repo_intelligence(repository)
                
                repository.status = "parsed"
                _safe_commit(db, "parse_done", repo_id=repository_id, status="parsed")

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

"""
    
    final_content = content[:start_idx] + new_block + content[end_idx:]
    with open("apps/api/app/workers/tasks_ingest.py", "w") as f:
        f.write(final_content)
    print("Updated tasks_ingest.py")
else:
    print("Failed to find start/end markers in tasks_ingest.py")
