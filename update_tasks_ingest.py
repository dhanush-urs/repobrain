import re

with open("apps/api/app/workers/tasks_ingest.py", "r") as f:
    content = f.read()

# Add IngestRequest initialization at the start of index_repository
old_start = """def index_repository(repository_id: str, job_id: str, **kwargs) -> dict:
    \"\"\"
    Main ingestion pipeline:
    1. Clone repo
    2. Detect metadata
    3. Ingest files
    4. Set status
    \"\"\"
    from app.services.ingestion_service import IngestionService
"""

new_start = """def index_repository(repository_id: str, job_id: str, **kwargs) -> dict:
    \"\"\"
    Main ingestion pipeline:
    1. Validate Contract
    2. Clone repo
    3. Detect metadata
    4. Ingest files
    5. Set status
    \"\"\"
    from app.contracts.ingestion import IngestRequest
    from app.services.ingestion_service import IngestionService
    from pydantic import ValidationError
    
    try:
        # STRICT CONTRACT VALIDATION
        # Fail instantly before cloning if payload drifts
        payload = IngestRequest(repository_id=repository_id, job_id=job_id, **kwargs)
    except ValidationError as e:
        logger.error("[ingest] INVALID CONTRACT: %s", e)
        # Fail instantly (< 1sec) without queueing further
        return {"status": "failed", "error": f"Contract Validation Failed: {e}"}

"""

if old_start in content:
    content = content.replace(old_start, new_start)

# Pass payload to ingest_file_inventory
content = content.replace(
    "total_files = ingestion_service.ingest_file_inventory(repository, local_path)",
    "total_files = ingestion_service.ingest_file_inventory(payload, repository, local_path)"
)

# Apply SAFE MODE if total_files > 50000
old_finalize = """        if total_files > 0:
            repository.status = "ready"
            job.status = "completed"
            job.message = (
                f"Repository indexed: {total_files} files. "
                f"Overview, Graph, and Flows are available. "
                f"Embeddings are generating in the background."
            )
        else:"""

new_finalize = """        if total_files > 0:
            # SAFE MODE CAPS for huge repos
            if total_files > 50000 or payload.safe_mode:
                payload.safe_mode = True
                _log("warning", repository_id, "parsing", "SAFE MODE ACTIVE: Repo exceeds 50k files. Skipping embeddings.")
                repository.status = "ready"
                job.status = "completed"
                job.message = f"SAFE MODE: {total_files} files ingested. Embeddings and deep graphs disabled to preserve stability."
            else:
                repository.status = "ready"
                job.status = "completed"
                job.message = (
                    f"Repository indexed: {total_files} files. "
                    f"Overview, Graph, and Flows are available. "
                    f"Embeddings are generating in the background."
                )
                
                # Defer the embedding task (only if NOT in safe mode)
                try:
                    from app.workers.tasks_embed import embed_repository
                    embed_repository.apply_async(args=[repository_id, job_id], countdown=2)
                    _log("info", repository_id, "parsing", "Deferred embeddings to background worker.")
                except Exception as defer_err:
                    _log("warning", repository_id, "parsing", f"Failed to defer embeddings: {defer_err}")
        else:"""

content = content.replace(old_finalize, new_finalize)

# Remove the old try block that queued embed_repository unconditionally
old_defer = """        # ════════════════════════════════════════════════════════════════════
        # STAGE 4: EMBEDDING (DEFERRED)
        # ════════════════════════════════════════════════════════════════════
        try:
            from app.workers.tasks_embed import embed_repository
            # Defer the embedding task to run asynchronously so UI becomes ready immediately
            embed_repository.apply_async(args=[repository_id, job_id], countdown=2)
            _log("info", repository_id, "parsing", "Deferred embeddings to background worker.")
        except Exception as defer_err:
            _log("warning", repository_id, "parsing", f"Failed to defer embeddings: {defer_err}")"""

content = content.replace(old_defer, """        # ════════════════════════════════════════════════════════════════════
        # STAGE 4: EMBEDDING (DEFERRED - Handled in finalize block now)
        # ════════════════════════════════════════════════════════════════════""")

with open("apps/api/app/workers/tasks_ingest.py", "w") as f:
    f.write(content)
print("Updated tasks_ingest.py")
