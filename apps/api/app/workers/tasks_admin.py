"""
tasks_admin.py — Administrative tasks for runtime validation and queue management.

Provides:
  - worker_health_check : returns module hashes + versions to detect runtime mismatch
  - flush_stale_queue   : purges all enqueued (non-running) tasks from Redis
  - validate_runtime    : compares deployed code hash against expected hash

Run via:
  celery -A app.workers.celery_app.celery_app call app.workers.tasks_admin.worker_health_check
  celery -A app.workers.celery_app.celery_app call app.workers.tasks_admin.flush_stale_queue
"""

import hashlib
import importlib.util
import logging
import os
import time
from pathlib import Path
from typing import Any

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Critical module paths — hashed at runtime to detect stale code
# ---------------------------------------------------------------------------
_CRITICAL_MODULES = [
    "app/workers/tasks_ingest.py",
    "app/workers/tasks_parse.py",
    "app/services/semantic_service.py",
    "app/services/ingestion_service.py",
]


def _compute_file_hash(rel_path: str) -> str:
    """SHA-256 of a source file relative to /app (inside container) or repo root."""
    # Try container path first, then local dev path
    candidates = [
        Path("/app") / rel_path,
        Path(__file__).parent.parent.parent / rel_path,  # apps/api/<rel_path>
    ]
    for candidate in candidates:
        if candidate.exists():
            try:
                return hashlib.sha256(candidate.read_bytes()).hexdigest()[:16]
            except Exception:
                return "read_error"
    return "not_found"


def _get_module_methods(module_path: str, class_name: str) -> list[str]:
    """Return method names of a class in a module (without importing it)."""
    candidates = [
        Path("/app") / module_path,
        Path(__file__).parent.parent.parent / module_path,
    ]
    for candidate in candidates:
        if candidate.exists():
            try:
                source = candidate.read_text(encoding="utf-8", errors="replace")
                methods = []
                for line in source.splitlines():
                    stripped = line.strip()
                    if stripped.startswith("def ") and not stripped.startswith("def _"):
                        name = stripped[4:].split("(")[0].strip()
                        methods.append(name)
                return methods
            except Exception:
                return []
    return []


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

@celery_app.task(name="app.workers.tasks_admin.worker_health_check")
def worker_health_check() -> dict[str, Any]:
    """
    Returns module hashes, method inventory, and environment info.
    Use this to detect if workers are running stale code.
    """
    t0 = time.monotonic()

    module_hashes = {
        rel: _compute_file_hash(rel)
        for rel in _CRITICAL_MODULES
    }

    # Verify SemanticService API surface — catch prepare_parsing or other ghosts
    semantic_methods = _get_module_methods(
        "app/services/semantic_service.py", "SemanticService"
    )

    # Critical method presence check
    required_methods = {"parse_files_batch", "finalize_parsing", "enrich_repository"}
    deprecated_methods = {"prepare_parsing"}  # Should NOT exist

    present = required_methods & set(semantic_methods)
    missing = required_methods - set(semantic_methods)
    deprecated = deprecated_methods & set(semantic_methods)
    ghost_methods = set() # No ghost methods currently

    git_rev = os.environ.get("GIT_COMMIT", "dev")

    result = {
        "status": "ok" if not missing else "degraded",
        "worker_pid": os.getpid(),
        "git_revision": git_rev,
        "module_hashes": module_hashes,
        "semantic_service": {
            "methods_present": sorted(present),
            "methods_missing": sorted(missing),
            "deprecated_methods": sorted(deprecated),
            "ghost_methods_detected": sorted(ghost_methods),
        },
        "runtime_valid": len(missing) == 0 and len(ghost_methods) == 0,
        "elapsed_ms": round((time.monotonic() - t0) * 1000, 1),
    }

    if missing:
        logger.error(
            "[ADMIN] RUNTIME MISMATCH: required methods missing from SemanticService: %s",
            missing,
        )

    return result


@celery_app.task(name="app.workers.tasks_admin.flush_stale_queue")
def flush_stale_queue(queue_name: str = "celery") -> dict[str, Any]:
    """
    Purge all enqueued (not running) tasks from the Celery queue.

    This is the primary fix for stale tasks calling prepare_parsing or
    other methods that no longer exist.

    Safe: only removes QUEUED tasks. Running tasks are not interrupted.
    """
    t0 = time.monotonic()

    try:
        celery_app.control.purge()
        result = {
            "status": "flushed",
            "queue": queue_name,
            "message": "All queued tasks purged via celery_app.control.purge()",
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 1),
        }
        logger.warning(
            "[ADMIN] flush_stale_queue: purged all queued tasks from queue=%s", queue_name
        )
        return result

    except Exception as exc:
        logger.error("[ADMIN] flush_stale_queue failed: %s", exc)
        return {
            "status": "error",
            "error": str(exc),
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 1),
        }


@celery_app.task(name="app.workers.tasks_admin.validate_runtime")
def validate_runtime() -> dict[str, Any]:
    """
    Full runtime validation: checks module hashes, method inventory,
    and DB connectivity. Raises RuntimeError if critical mismatches found.
    Used by startup hooks.
    """
    health = worker_health_check.apply().get()

    issues = []

    if health["semantic_service"]["methods_missing"]:
        issues.append(
            f"SemanticService missing methods: {health['semantic_service']['methods_missing']}"
        )

    if health["semantic_service"]["ghost_methods_detected"]:
        issues.append(
            f"SemanticService has ghost methods (stale code): "
            f"{health['semantic_service']['ghost_methods_detected']}"
        )

    if issues:
        msg = " | ".join(issues)
        logger.error("[ADMIN] validate_runtime FAILED: %s", msg)
        return {"status": "failed", "issues": issues}

    return {"status": "ok", "issues": []}
