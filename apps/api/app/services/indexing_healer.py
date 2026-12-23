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

MAX_RETRIES = 2
WATCHDOG_STALE_SECONDS = 300  # 5 minutes — repos stuck longer than this get healed

# Failure types
FailureType = Literal[
    "auth",
    "not_found",
    "invalid_url",
    "ssrf",
    "size_limit",
    "dns",
    "timeout",
    "clone_error",
    "parser_error",
    "embedding_error",
    "storage_error",
    "unknown",
]

# Stages
Stage = Literal["clone", "classify", "ingest", "parse", "embed"]

# Recoverable failure types — these are worth retrying automatically
_RECOVERABLE: frozenset[str] = frozenset({"timeout", "clone_error", "parser_error", "embedding_error", "unknown"})

# Terminal failure types — retrying won't help without user action
_TERMINAL: frozenset[str] = frozenset({"auth", "not_found", "invalid_url", "ssrf", "size_limit", "dns"})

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
    "cloning", "classifying", "ingesting",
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

        # Repository not found (check BEFORE auth — GitHub emits both lines on 404!)
        if any(kw in msg for kw in (
            "repository not found",
            "not found",
            "does not exist",
            "404",
            "no such repository",
            "requested branch or tag",
        )):
            return "not_found"

        # Invalid URL / SSRF / size limit (never retry)
        if any(kw in msg for kw in (
            "disallowed internal host",
            "disallowed non-public ip",
            "private ip addresses are not allowed",
            "internal domains are not allowed",
            "blocked hostname",
            "blocked url scheme",
        )):
            return "ssrf"

        if any(kw in msg for kw in (
            "invalid repository url",
            "only http/https",
            "must not contain embedded credentials",
            "invalid branch or tag",
            "invalid default branch",
            "symbolic ref was not advertised",
            "path traversal detected",
        )):
            return "invalid_url"

        if "exceeds maximum allowed size" in msg:
            return "size_limit"

        if any(kw in msg for kw in (
            "could not resolve host",
            "could not be resolved",
            "name or service not known",
            "nodename nor servname",
        )):
            return "dns"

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

        # Clone / working-tree failures (HTTP 408, partial clone CDN timeouts)
        if any(kw in msg for kw in (
            "working tree is empty",
            "checkout failed",
            "clone succeeded but",
            "http 408",
            "408",
            "packfile",
            "promisor remote",
            "rpc failed",
            "clone failed",
        )):
            return "clone_error"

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
            "Repository or requested branch not found. Check that the URL and branch are correct "
            "and the repository is public, or set GITHUB_TOKEN if it is private."
        ),
        "invalid_url": "Invalid repository URL or branch name. Verify the URL uses http/https without embedded credentials.",
        "ssrf": "Repository URL points to a disallowed internal or non-public network address.",
        "size_limit": "Repository exceeds the maximum allowed clone size.",
        "dns": "Repository hostname could not be resolved. Check the URL for typos.",
        "clone_error": (
            "Clone failed — the working tree was empty after checkout (CDN timeout during blob fetch). "
            "The system will retry with a full shallow clone."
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

            import traceback

            # Persist failure metadata on the repository
            repository.failure_type = failure_type
            repository.failure_stage = failed_stage
            repository.failure_reason = clean_msg
            repository.traceback_summary = traceback.format_exc() if isinstance(error, Exception) else raw_error[:5000]
            repository.last_error = raw_error[:2000]

            # Persist on the job too
            if job:
                job.failure_type = failure_type
                job.failed_stage = failed_stage
                job.last_error = raw_error[:2000]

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
                
                # Check for partial success before marking terminal
                partial = self._check_partial_success(repository)
                if partial["has_content"]:
                    self._apply_partial_success(repository, job, partial, "Degraded Mode (Max Retries Exhausted): " + clean_msg)
                    repository.status = "degraded"  # Graceful degradation
                    self.db.commit()
                    return {
                        "action": "degraded",
                        "failure_type": failure_type,
                        "retry_count": current_retries,
                        "message": "Degraded Mode. " + clean_msg,
                        "files": partial["file_count"],
                        "chunks": partial["chunk_count"],
                    }
                else:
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
                "pending":     "clone",
                "indexing":    "clone",
                "cloning":     "clone",
                "classifying": "classify",
                "ingesting":   "ingest",
                "indexed":     "ingest",
                "parsing":     "parse",
                "embedding":   "embed",
                "retrying":    "clone",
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
        """Mark the repo as ready based on what content exists.

        Any repo with files is marked 'ready' — overview, graph, file browser
        all work without embeddings.  Only semantic search degrades.
        """
        # Always prefer 'ready' when files exist — 'indexed' is a dead-end status
        # that the frontend has no UX for and nothing routes to.
        repository.status = "ready"

        logger.info(
            "[Healer] repo=%s partial success: %d files, %d chunks → status=ready",
            repository.id, partial["file_count"], partial["chunk_count"],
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
        """Bounded short exponential backoff: 5s, 15s for retries 0, 1."""
        delays = [5, 15]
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
    Also detect zombie-ready repos (status=ready but 0 files in DB) and re-queue them.
    Returns a summary dict.
    """
    from app.db.models.file import File
    from sqlalchemy import exists as _exists

    healed: list[dict] = []
    errors: list[dict] = []

    # ── Pass 1: repos stuck in a running state ──────────────────────────────
    try:
        now = datetime.now(timezone.utc)
        min_cutoff = now.timestamp() - 300

        potential_stuck_repos = list(db.scalars(
            select(Repository).where(
                Repository.status.in_(list(_RUNNING_STATUSES)),
                Repository.updated_at < datetime.fromtimestamp(min_cutoff, tz=timezone.utc),
            )
        ).all())

        stuck_repos = []
        for repo in potential_stuck_repos:
            # Stage-aware timeout: AST parsing and cloning of large repos can take
            # 10-20+ minutes legitimately. Use generous per-stage minimums so the
            # watchdog doesn't interrupt an actively working pipeline.
            status = repo.status or "pending"
            files = repo.total_files or 0

            if status == "indexing":
                # AST parsing: allow 20 minutes base + 1s per 10 files (up to 45 min)
                estimated_timeout = max(1200, min(2700, 1200 + files // 10))
            elif status == "cloning":
                # Git clone: allow 15 minutes for large repos
                estimated_timeout = max(900, min(1800, 900 + files // 100))
            elif status == "parsing":
                # LLM semantic enrichment: allow 20 minutes
                estimated_timeout = 1200
            elif status == "embedding":
                # Embedding generation: allow 30 minutes for large repos
                estimated_timeout = max(600, min(1800, 600 + files // 5))
            else:
                # pending, classifying, retrying: short window
                estimated_timeout = max(300, min(900, (files or 0) * 0.05))

            if repo.updated_at.timestamp() < now.timestamp() - estimated_timeout:
                stuck_repos.append(repo)

        if stuck_repos:
            logger.warning("[Watchdog] Pass-1: Found %d stuck repo(s)", len(stuck_repos))
            healer = IndexingHealer(db)
            for repo in stuck_repos:
                try:
                    result = healer.handle_stuck(repo)
                    healed.append({"repo_id": repo.id, "name": repo.name, "pass": 1, "result": result})
                except Exception as e:
                    errors.append({"repo_id": repo.id, "error": str(e)})
        else:
            logger.debug("[Watchdog] Pass-1: No stuck repos found.")

    except Exception as e:
        logger.error("[Watchdog] Pass-1 raised: %s", e, exc_info=True)
        errors.append({"repo_id": "watchdog-pass1", "error": str(e)})

    # ── Pass 2: zombie-ready repos (status=ready but 0 files in files table) ─
    # These repos appeared to succeed but never had files indexed. The watchdog
    # ignores them on Pass-1 because "ready" is not in _RUNNING_STATUSES.
    try:
        has_files_subq = (
            select(File.id)
            .where(File.repository_id == Repository.id)
            .limit(1)
        )
        zombie_repos = list(db.scalars(
            select(Repository).where(
                Repository.status == "ready",
                ~_exists(has_files_subq.correlate(Repository)),
            )
        ).all())

        if zombie_repos:
            logger.warning(
                "[Watchdog] Pass-2: Found %d zombie-ready repo(s) with 0 files — re-queuing",
                len(zombie_repos),
            )
            healer = IndexingHealer(db)
            for repo in zombie_repos:
                try:
                    # Reset to a running state so the healer can schedule a retry.
                    # Keep retry_count so exponential backoff applies.
                    repo.status = "indexing"
                    repo.failure_type = "stalled"
                    db.commit()
                    result = healer.handle_failure(
                        repository=repo,
                        job=None,
                        error="Watchdog Pass-2: Pipeline stalled (marked ready but has 0 files) — forced re-index",
                        failed_stage="clone",
                    )
                    healed.append({
                        "repo_id": repo.id, "name": repo.name, "pass": 2, "result": result
                    })
                    logger.info(
                        "[Watchdog] Pass-2: scheduled re-index for repo=%s name=%s",
                        repo.id, repo.name,
                    )
                except Exception as e:
                    logger.error(
                        "[Watchdog] Pass-2: failed to re-queue repo=%s: %s", repo.id, e
                    )
                    errors.append({"repo_id": repo.id, "error": str(e)})
        else:
            logger.debug("[Watchdog] Pass-2: No zombie-ready repos found.")

    except Exception as e:
        logger.error("[Watchdog] Pass-2 raised: %s", e, exc_info=True)
        errors.append({"repo_id": "watchdog-pass2", "error": str(e)})

    # ── Pass 3: positive total_files mismatch ─────────────────────────────────
    # Repos where repositories.total_files != count(*) in files table.
    # The GET /repos/<id> endpoint self-heals on read, but the watchdog must
    # also correct this proactively so repos that are never individually
    # requested do not persist stale counts indefinitely.
    try:
        from sqlalchemy import func, text as _text
        from app.db.models.file import File as File_
        count_subq = (
            select(func.count(File_.id))
            .where(File_.repository_id == Repository.id)
            .correlate(Repository)
            .scalar_subquery()
        )
        mismatched_repos = list(db.scalars(
            select(Repository).where(
                Repository.status == "ready",
                Repository.total_files != count_subq,
            )
        ).all())

        if mismatched_repos:
            logger.warning(
                "[Watchdog] Pass-3: Correcting total_files mismatch for %d repo(s)",
                len(mismatched_repos),
            )
            for repo in mismatched_repos:
                try:
                    live_count = db.scalar(
                        select(func.count(File_.id)).where(File_.repository_id == repo.id)
                    ) or 0
                    old_count = repo.total_files
                    repo.total_files = live_count
                    db.commit()
                    logger.info(
                        "[Watchdog] Pass-3: fixed repo=%s name=%s total_files %d→%d",
                        repo.id, repo.name, old_count, live_count,
                    )
                    healed.append({
                        "repo_id": repo.id, "name": repo.name, "pass": 3,
                        "result": {"old_count": old_count, "new_count": live_count},
                    })
                except Exception as e:
                    logger.error("[Watchdog] Pass-3: failed for repo=%s: %s", repo.id, e)
                    errors.append({"repo_id": repo.id, "error": str(e)})
        else:
            logger.debug("[Watchdog] Pass-3: No total_files mismatches found.")

    except Exception as e:
        logger.error("[Watchdog] Pass-3 raised: %s", e, exc_info=True)
        errors.append({"repo_id": "watchdog-pass3", "error": str(e)})

    scanned = len(healed) + len(errors)
    if scanned > 0:
        logger.info(
            "[Watchdog] Scan complete: %d healed/requeued, %d errors",
            len(healed), len(errors),
        )
    return {"healed": healed, "errors": errors, "scanned": scanned}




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
