import re

# 1. Update tasks_embed.py
content = open("apps/api/app/workers/tasks_embed.py").read()
content = content.replace("def embed_repository(repository_id: str, job_id: str) -> dict:", "def embed_repository(repository_id: str, job_id: str, **kwargs) -> dict:")
open("apps/api/app/workers/tasks_embed.py", "w").write(content)

# 2. Update tasks_parse.py
content = open("apps/api/app/workers/tasks_parse.py").read()
content = content.replace("def parse_repository_semantics(repository_id: str, job_id: str) -> dict:", "def parse_repository_semantics(repository_id: str, job_id: str, **kwargs) -> dict:")
open("apps/api/app/workers/tasks_parse.py", "w").write(content)

# 3. Update tasks_ingest.py
content = open("apps/api/app/workers/tasks_ingest.py").read()
content = content.replace("def index_repository(repository_id: str, job_id: str) -> dict:", "def index_repository(repository_id: str, job_id: str, **kwargs) -> dict:")

# Remove synchronous embed execution in tasks_ingest.py
# and replace it with applying tasks_embed async

old_embed = """        # ════════════════════════════════════════════════════════════════════
        # STAGE 4: EMBEDDING
        # ════════════════════════════════════════════════════════════════════
        t_embed = time.monotonic()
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
                        pass"""

new_embed = """        # ════════════════════════════════════════════════════════════════════
        # STAGE 4: EMBEDDING (DEFERRED)
        # ════════════════════════════════════════════════════════════════════
        try:
            from app.workers.tasks_embed import embed_repository
            # Defer the embedding task to run asynchronously so UI becomes ready immediately
            embed_repository.apply_async(args=[repository_id, job_id], countdown=2)
            _log("info", repository_id, "parsing", "Deferred embeddings to background worker.")
        except Exception as defer_err:
            _log("warning", repository_id, "parsing", f"Failed to defer embeddings: {defer_err}")"""

content = content.replace(old_embed, new_embed)

open("apps/api/app/workers/tasks_ingest.py", "w").write(content)
