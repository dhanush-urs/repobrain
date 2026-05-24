content = open("apps/api/app/workers/tasks_ingest.py").read()

old_finalize = """        chunk_count = embed_result.get("total_chunks", 0)
        parsed_count = min(embed_result.get("processed_files", 0), total_files)

        if total_files > 0:
            repository.status = "ready"
            job.status = "completed"
            if chunk_count > 0:
                job.message = (
                    f"Indexing complete: {total_files} files, "
                    f"{parsed_count} embedded, {chunk_count} chunks. "
                    f"Repository is ready for Search and Ask Repo."
                )
            else:
                job.message = (
                    f"Repository indexed: {total_files} files. "
                    f"Overview, Graph, and Flows are available. "
                    f"Semantic search requires re-embedding."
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

        # ── FINALIZATION COMMIT ───────────────────────────────────────────────
        _log("info", repository_id, repository.status,
             "DB COMMIT STARTED — finalizing status",
             elapsed_ms=_elapsed(),
             final_status=repository.status,
             job_status=job.status,
             total_files=total_files,
             total_chunks=chunk_count)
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
             total_files=total_files,
             total_chunks=chunk_count)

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
            "elapsed_ms": _elapsed(),
        }"""

new_finalize = """        if total_files > 0:
            repository.status = "ready"
            job.status = "completed"
            job.message = (
                f"Repository indexed: {total_files} files. "
                f"Overview, Graph, and Flows are available. "
                f"Embeddings are generating in the background."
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
        }"""

content = content.replace(old_finalize, new_finalize)

open("apps/api/app/workers/tasks_ingest.py", "w").write(content)
