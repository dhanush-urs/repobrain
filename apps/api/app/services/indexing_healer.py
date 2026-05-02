"""
indexing_healer.py — Self-healing indexing system for RepoBrain.

Responsibilities:
  1. Classify failures into typed categories (auth, not_found, timeout, etc.)
  2. Decide whether a failure is recoverable or terminal
  3. Execute stage-level recovery (skip already-done stages)
  4. Enforce retry limits with exponential backoff
  5. Detect and recover stuck repos (watchdog)

Design principles:
  - Never crash the worker — every public method is wrapped in try/except
  - Minimal DB writes — only update what changed
  - No repo-specific hardcoding — all logic is generic
  - Partial success is always preferred over failure
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.repo_job import RepoJob
from app.db.models.repository import Repository
from app.utils.time import utc_now

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_RETRIES = 3
WATCHDOG_STALE_SECONDS = 120  # repos stuck in a running state longer than this

# Failure types
FailureType = Literal[
    "auth",
    "not_found",
    "timeout",
    "parser_error",
    "embedding_error",
    "storage_error",
    "unknown",
]

# Stages
Stage = Literal["clone", "classify", "ingest", "parse", "embed"]

# Recoverable failure types — these are worth retrying automatically
_RECOVERABLE: frozenset[str] = frozenset({"timeout", "parser_error", "embedding_error", "unknown"})

# Terminal failure types — retrying won't help without user action
_TERMINAL: frozenset[str] = frozenset({"auth", "not_found"})

# Statuses that indicate a stage has already completed successfully
_CLONE_DONE_STATUSES = frozenset({
    "indexed", "parsing", "parsed", "parsed_with_errors",
    "embedding", "embedded", "embedded_with_errors", "ready",
})
_INGEST_DONE_STATUSES = frozenset({
    "parsing", "parsed", "parsed_with_errors",
    "embedding", "embedded", "embedded_with_errors", "ready",
})
_PARSE_DONE_STATUSES = frozenset({
    "parsed", "parsed_with_errors",
    "embedding", "embedded", "embedded_with_errors", "ready",
})
_EMBED_DONE_STATUSES = frozenset({"embedded", "embedded_with_errors", "ready"})

# Statuses that mean the pipeline is actively running (used by watchdog)
_RUNNING_STATUSES = frozenset({
    "pending", "indexing", "indexed",
    "parsing", "embedding",
})


# ---------------------------------------------------------------------------
# Failure classification
# ---------------------------------------------------------------------------

def classify_failure(error: Exception | str) -> FailureType:
    """
    Inspect an exception (or its string representation) and return a typed
    failure category.  Never raises.
    """
    try:
        msg = str(error).lower()

        # Auth / credential failures
        if any(kw in msg for kw in (
            "authentication required",
            "authentication failed",
            "terminal prompts disabled",
            "could not read username",
            "invalid username or password",
            "bad credentials",
            "permission denied",
            "access denied",
            "401", "403",
            "private or requires",
            "requires authentication",
        )):
            return "auth"

        # Repository not found
        if any(kw in msg for kw in (
            "repository not found",
            "not found",
            "does not exist",
            "404",
            "no such repository",
        )):
            return "not_found"

        # Network / timeout
        if any(kw in msg for kw in (
            "timeout",
            "timed out",
            "connection reset",
            "connection refused",
            "could not resolve",
            "unable to connect",
            "network",
            "socket",
            "read timeout",
            "connect timeout",
        )):
            return "timeout"

        # Storage / permission errors (local filesystem)
        if any(kw in msg for kw in (
            "permission denied: '/data'",
            "permission denied: '/app/data'",
            "no space left",
            "disk quota",
            "errno 13",
            "errno 28",
        )):
            return "storage_error"

        # Parser errors
        if any(kw in msg for kw in (
            "syntaxerror",
            "parseerror",
            "ast",
            "parse failed",
            "invalid syntax",
            "unexpected token",
            "parser_error",
        )):
            return "parser_error"

        # Embedding errors
        if any(kw in msg for kw in (
            "embedding",
            "embed_repository",
            "sentence-transformers",
            "vector",
            "chunk",
        )):
            return "embedding_error"

        return "unknown"

    except Exception:
        return "unknown"


def is_recoverable(failure_type: FailureType) -> bool:
    """Return True if automatic retry is worth attempting."""
    return failure_type in _RECOVERABLE


def user_facing_message(failure_type: FailureType, raw_error: str) -> str:
    """Return a clean, actionable message for the given failure type."""
    messages = {
        "auth": (
            "This repository requires authentication. "
            "Set GITHUB_TOKEN in your .env file to a valid GitHub personal access token "
            "(Settings → Developer settings → Personal access tokens → repo scope)."
        ),
        "not_found": (
            "Repository not found. Check that the URL is correct and the repository is public, "
            "or set GITHUB_TOKEN if it is private."
        ),
        "timeout": "Indexing timed out. The system will retry automatically.",
        "parser_error": "A file caused a parse error. The system will retry and skip problematic files.",
        "embedding_error": "Embedding generation failed. The system will retry automatically.",
        "storage_error": (
            "Storage permission error. Ensure /app/data/repos is writable inside the container."
        ),
        "unknown": f"Unexpected error during indexing: {raw_error[:200]}",
    }
    return messages.get(failure_type, raw_error[:200])


# ---------------------------------------------------------------------------
# Stage detection
# ---------------------------------------------------------------------------

def detect_resume_stage(repository: Repository, db: Session) -> Stage:
    """
    Inspect the repository's current status and DB content to determine
    which stage to resume from.  Returns the earliest incomplete stage.
    """
    status = repository.status or "pending"

    # If embed is done, nothing to do (caller should not call this)
    if status in _EMBED_DONE_STATUSES:
        return "embed"  # already done — healer will skip

    # If parse is done, only embed is missing
    if status in _PARSE_DONE_STATUSES:
        return "embed"

    # If ingest is done (files in DB), skip clone+ingest, go to parse
    if status in _INGEST_DONE_STATUSES:
        return "parse"

    # Check DB directly for files (handles mid-flight crash after ingest)
    try:
        from app.db.models.file import File
        file_count = db.scalar(
            select(func.count(File.id)).where(File.repository_id == repository.id)
        ) or 0
        if file_count > 0:
            return "parse"
    except Exception:
        pass

    # If clone is done (local path exists with .git), skip clone
    if status in _CLONE_DONE_STATUSES:
        return "ingest"

    try:
        import os
        local_path = repository.local_path or ""
        if local_path and os.path.isdir(os.path.join(local_path, ".git")):
            return "ingest"
    except Exception:
        pass

    return "clone"


# ---------------------------------------------------------------------------
# Core healer
# ---------------------------------------------------------------------------

class IndexingHealer:
    """
    Orchestrates self-healing for a single repository.

    Usage (from tasks_ingest.py on failure):
        healer = IndexingHealer(db)
        healer.handle_failure(repository, job, exc, failed_stage="clone")

    Usage (from watchdog):
        healer = IndexingHealer(db)
        healer.handle_stuck(repository)
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def handle_failure(
        self,
        repository: Repository,
        job: RepoJob,
        error: Exception | str,
        failed_stage: Stage = "clone",
    ) -> dict:
        """
        Called when a pipeline stage raises an exception.

        Returns a dict with keys: action, failure_type, retry_count, message.
        Possible actions: "retry", "blocked", "exhausted", "partial_success"
        """
        try:
            failure_type = classify_failure(error)
            raw_error = str(error)
            clean_msg = user_facing_message(failure_type, raw_error)

            logger.warning(
                "[Healer] repo=%s stage=%s failure_type=%s retry=%d/%d error=%s",
                repository.id, failed_stage, failure_type,
                repository.retry_count, MAX_RETRIES, raw_error[:120],
            )

            # Persist failure metadata on the repository
            repository.failure_type = failure_type
            repository.last_error = raw_error[:2000]

            # Persist on the job too
            if job:
                job.failure_type = failure_type
                job.failed_stage = failed_stage
                job.last_error = raw_error[:2000]

            # Check for partial success first — if we have files, don't mark failed
            partial = self._check_partial_success(repository)
            if partial["has_content"]:
                self._apply_partial_success(repository, job, partial, clean_msg)
                self.db.commit()
                return {
                    "action": "partial_success",
                    "failure_type": failure_type,
                    "retry_count": repository.retry_count,
                    "message": clean_msg,
                    "files": partial["file_count"],
                    "chunks": partial["chunk_count"],
                }

            # Terminal failures — don't retry
            if failure_type in _TERMINAL:
                self._mark_terminal(repository, job, clean_msg, failure_type)
                self.db.commit()
                return {
                    "action": "blocked",
                    "failure_type": failure_type,
                    "retry_count": repository.retry_count,
                    "message": clean_msg,
                }

            # Retry limit check
            current_retries = repository.retry_count or 0
            if current_retries >= MAX_RETRIES:
                logger.warning(
                    "[Healer] repo=%s exhausted retries (%d/%d)",
                    repository.id, current_retries, MAX_RETRIES,
                )
                self._mark_terminal(repository, job, f"Max retries ({MAX_RETRIES}) exhausted. Last error: {clean_msg}", failure_type)
                self.db.commit()
                return {
                    "action": "exhausted",
                    "failure_type": failure_type,
                    "retry_count": current_retries,
                    "message": f"Max retries exhausted. {clean_msg}",
                }

            # Schedule retry
            delay = self._backoff_delay(current_retries)
            repository.retry_count = current_retries + 1
            repository.status = "retrying"
            if job:
                job.status = "retrying"
                job.message = (
                    f"Auto-retry {repository.retry_count}/{MAX_RETRIES} scheduled "
                    f"in {delay}s. Failure: {failure_type}. {clean_msg}"
                )
            self.db.commit()

            # Fire the retry asynchronously (non-blocking)
            self._schedule_retry(repository, job, delay, failed_stage)

            return {
                "action": "retry",
                "failure_type": failure_type,
                "retry_count": repository.retry_count,
                "delay_seconds": delay,
                "resume_stage": failed_stage,
                "message": clean_msg,
            }

        except Exception as e:
            logger.error("[Healer] handle_failure itself raised: %s", e, exc_info=True)
            # Last-resort: mark failed so the repo doesn't stay stuck
            try:
                repository.status = "failed"
                if job:
                    job.status = "failed"
                    job.completed_at = utc_now()
                    job.message = f"Healer error: {e}"
                self.db.commit()
            except Exception:
                pass
            return {"action": "error", "message": str(e)}

    def handle_stuck(self, repository: Repository) -> dict:
        """
        Called by the watchdog for repos stuck in a running state.
        Treats it as a timeout failure and applies the same recovery logic.
        """
        try:
            logger.warning(
                "[Healer/Watchdog] repo=%s status=%s appears stuck — triggering recovery",
                repository.id, repository.status,
            )
            # Find the latest running job
            job = self.db.scalar(
                select(RepoJob)
                .where(
                    RepoJob.repository_id == repository.id,
                    RepoJob.status.in_(["running", "queued", "retrying"]),
                )
                .order_by(RepoJob.created_at.desc())
            )

            # Determine which stage it was stuck at
            stage_map = {
                "indexing": "clone",
                "indexed": "ingest",
                "parsing": "parse",
                "embedding": "embed",
                "pending": "clone",
                "retrying": "clone",
            }
            failed_stage = stage_map.get(repository.status, "clone")

            return self.handle_failure(
                repository, job,
                error=f"Watchdog: repo stuck in '{repository.status}' for >{WATCHDOG_STALE_SECONDS}s",
                failed_stage=failed_stage,
            )
        except Exception as e:
            logger.error("[Healer/Watchdog] handle_stuck raised: %s", e, exc_info=True)
            return {"action": "error", "message": str(e)}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _check_partial_success(self, repository: Repository) -> dict:
        """Check whether the repo has any usable content in the DB."""
        file_count = 0
        chunk_count = 0
        try:
            from app.db.models.file import File
            from app.db.models.embedding_chunk import EmbeddingChunk
            file_count = db_scalar_safe(
                self.db,
                select(func.count(File.id)).where(File.repository_id == repository.id),
            )
            chunk_count = db_scalar_safe(
                self.db,
                select(func.count(EmbeddingChunk.id)).where(EmbeddingChunk.repository_id == repository.id),
            )
        except Exception as e:
            logger.debug("[Healer] _check_partial_success query failed: %s", e)

        return {
            "has_content": file_count > 0,
            "file_count": file_count,
            "chunk_count": chunk_count,
        }

    def _apply_partial_success(
        self,
        repository: Repository,
        job: RepoJob | None,
        partial: dict,
        error_msg: str,
    ) -> None:
        """Mark the repo as ready/indexed based on what content exists."""
        if partial["chunk_count"] > 0:
            repository.status = "ready"
            graph_quality = "partial"
        else:
            repository.status = "indexed"
            graph_quality = "partial"

        logger.info(
            "[Healer] repo=%s partial success: %d files, %d chunks → status=%s",
            repository.id, partial["file_count"], partial["chunk_count"], repository.status,
        )

        if job:
            job.status = "completed"
            job.completed_at = utc_now()
            job.message = (
                f"Partial success: {partial['file_count']} files indexed, "
                f"{partial['chunk_count']} chunks. "
                f"Error during indexing: {error_msg[:200]}"
            )

    def _mark_terminal(
        self,
        repository: Repository,
        job: RepoJob | None,
        message: str,
        failure_type: str,
    ) -> None:
        """Mark a repo as permanently failed (no auto-retry)."""
        repository.status = "failed"
        repository.failure_type = failure_type
        if job:
            job.status = "failed"
            job.completed_at = utc_now()
            job.message = message
            job.failure_type = failure_type

    def _backoff_delay(self, retry_count: int) -> int:
        """Exponential backoff: 10s, 30s, 90s for retries 0, 1, 2."""
        delays = [10, 30, 90]
        return delays[min(retry_count, len(delays) - 1)]

    def _schedule_retry(
        self,
        repository: Repository,
        job: RepoJob | None,
        delay: int,
        failed_stage: Stage,
    ) -> None:
        """
        Dispatch a new index_repository task with countdown.
        Creates a fresh job record so the retry is independently trackable.
        """
        try:
            from app.services.job_service import JobService
            from app.workers.tasks_ingest import index_repository
            from app.workers.celery_app import celery_app

            job_service = JobService(self.db)
            new_job = job_service.create_job(
                repository_id=repository.id,
                job_type="index_repository",
                status="queued",
                message=(
                    f"Auto-retry {repository.retry_count}/{MAX_RETRIES} "
                    f"(backoff {delay}s, resume from {failed_stage})"
                ),
            )
            # Carry retry count forward
            new_job.retry_count = repository.retry_count
            new_job.failed_stage = failed_stage
            self.db.commit()

            # Use Celery countdown for backoff
            task = index_repository.apply_async(
                args=[repository.id, new_job.id],
                countdown=delay,
            )
            job_service.update_task_id(new_job.id, task.id)

            logger.info(
                "[Healer] Scheduled retry task=%s for repo=%s in %ds",
                task.id, repository.id, delay,
            )
        except Exception as e:
            logger.error("[Healer] _schedule_retry failed: %s", e, exc_info=True)
            # Don't re-raise — the repo is already marked 'retrying' in DB


# ---------------------------------------------------------------------------
# Watchdog task (called by Celery beat)
# ---------------------------------------------------------------------------

def run_watchdog(db: Session) -> dict:
    """
    Scan for repos stuck in a running state for longer than WATCHDOG_STALE_SECONDS.
    Trigger auto-heal for each one.  Returns a summary dict.
    """
    healed = []
    errors = []

    try:
        now = datetime.now(timezone.utc)
        cutoff = now.timestamp() - WATCHDOG_STALE_SECONDS

        # Find repos whose updated_at is older than the cutoff AND are in a running state
        stuck_repos = list(db.scalars(
            select(Repository).where(
                Repository.status.in_(list(_RUNNING_STATUSES)),
                Repository.updated_at < datetime.fromtimestamp(cutoff, tz=timezone.utc),
            )
        ).all())

        if not stuck_repos:
            logger.debug("[Watchdog] No stuck repos found.")
            return {"healed": [], "errors": [], "scanned": 0}

        logger.warning("[Watchdog] Found %d stuck repo(s)", len(stuck_repos))
        healer = IndexingHealer(db)

        for repo in stuck_repos:
            try:
                result = healer.handle_stuck(repo)
                healed.append({"repo_id": repo.id, "name": repo.name, "result": result})
            except Exception as e:
                errors.append({"repo_id": repo.id, "error": str(e)})

    except Exception as e:
        logger.error("[Watchdog] run_watchdog raised: %s", e, exc_info=True)
        errors.append({"repo_id": "watchdog", "error": str(e)})

    return {"healed": healed, "errors": errors, "scanned": len(healed) + len(errors)}


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def db_scalar_safe(db: Session, stmt, default: int = 0) -> int:
    """Execute a scalar query, returning default on any error."""
    try:
        result = db.scalar(stmt)
        return result or default
    except Exception:
        return default
