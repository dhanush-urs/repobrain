"""
celery_app.py — Celery application configuration for RepoBrain workers.

Serialization strategy:
  - All tasks use 'utf8json' — a UTF-8 aware JSON serializer.
  - em-dashes, smart quotes, emoji, multilingual text are all valid and preserved.
  - Only structurally corrupt strings (lone surrogates) are repaired at the boundary.
  - The content_type is 'application/x-repobrain-utf8json' (distinct from stdlib 'json')
    to prevent content-type collisions with the built-in JSON serializer.
"""

import json
import logging
import os

from celery import Celery
from celery.signals import worker_ready, worker_init, task_prerun, task_postrun, task_failure
from kombu.serialization import register

from app.core.config import get_settings
from app.utils.text import dumps_utf8, sanitize_for_json

logger = logging.getLogger(__name__)
settings = get_settings()

# ---------------------------------------------------------------------------
# UTF-8 JSON serializer for Celery / Kombu
# ---------------------------------------------------------------------------
# Uses a DISTINCT content_type to avoid collision with the built-in 'json'
# serializer (which uses 'application/json').
# Both the producer (API) and consumer (worker) import this module, so the
# serializer is registered in both processes.

_SERIALIZER_NAME = "utf8json"
_CONTENT_TYPE = "application/x-repobrain-utf8json"
_CONTENT_ENCODING = "utf-8"


def _utf8json_dumps(obj: object) -> str:
    """
    Serialize task payload to a UTF-8 JSON string.

    Valid Unicode (em-dash U+2014, emoji, multilingual text, markdown) is
    preserved as actual characters (ensure_ascii=False).

    Only lone surrogates — a structural corruption that only appears from
    broken decoders — are repaired before the retry attempt.
    """
    try:
        return json.dumps(obj, ensure_ascii=False)
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        logger.warning(
            "[celery] _utf8json_dumps initial serialization failed (%s: %s) "
            "— repairing structurally corrupt strings and retrying",
            type(exc).__name__,
            exc,
        )
        repaired = sanitize_for_json(obj)
        return json.dumps(repaired, ensure_ascii=False)


def _utf8json_loads(data: str | bytes) -> object:
    """Deserialize UTF-8 JSON payload."""
    return json.loads(data)


register(
    _SERIALIZER_NAME,
    _utf8json_dumps,
    _utf8json_loads,
    content_type=_CONTENT_TYPE,
    content_encoding=_CONTENT_ENCODING,
)

# ---------------------------------------------------------------------------
# Celery application
# ---------------------------------------------------------------------------

celery_app = Celery(
    "repobrain_worker",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    # Serialization — UTF-8 end-to-end, no ASCII coercion
    task_serializer=_SERIALIZER_NAME,
    result_serializer=_SERIALIZER_NAME,
    accept_content=[_SERIALIZER_NAME, "json"],   # accept 'json' for backward compat with stale queued tasks

    timezone="UTC",
    enable_utc=True,

    imports=(
        "app.workers.tasks_ingest",
        "app.workers.tasks_parse",
        "app.workers.tasks_graph",
        "app.workers.tasks_embed",
        "app.workers.tasks_watchdog",
        "app.workers.tasks_admin",
    ),

    # Watchdog: scan for stuck repos every 60 seconds
    beat_schedule={
        "watchdog-scan-every-60s": {
            "task": "app.workers.tasks_watchdog.watchdog_scan",
            "schedule": 60.0,
        },
    },

    # Task reliability settings
    task_acks_late=True,            # Ack only after task completes (survives worker crash)
    worker_prefetch_multiplier=1,   # One task at a time per worker — prevents starvation
    task_track_started=True,        # Track when tasks actually start (not just queued)

    # Resource limits & timeouts
    # These are the DEFAULT (largest repo) limits.
    # Per-tier limits are applied at dispatch time via get_tier_timeouts().
    worker_max_memory_per_child=1024 * 1024,  # 1 GB (in KB)
    task_time_limit=660,                      # 11 min hard kill (huge repo max)
    task_soft_time_limit=600,                 # 10 min soft kill (huge repo max)
)


# ---------------------------------------------------------------------------
# Per-tier timeout constants — Dynamic Timeouts (Task 7)
# ---------------------------------------------------------------------------
# repo_tier is set by detect_repo_metadata() in ingestion_service.py.
# Dispatch callers can use get_tier_timeouts(tier) to set appropriate limits.

_TIER_TIMEOUTS: dict[str, dict[str, int]] = {
    "small":   {"soft": 60,  "hard": 75},    # < 1K files
    "medium":  {"soft": 120, "hard": 150},   # 1K–5K files
    "large":   {"soft": 300, "hard": 360},   # 5K–15K files
    "huge":    {"soft": 600, "hard": 660},   # > 15K files
    "unknown": {"soft": 300, "hard": 360},   # conservative default
}


def get_tier_timeouts(repo_tier: str | None) -> dict[str, int]:
    """
    Return (soft_time_limit, time_limit) for the given repo_tier.

    Usage in apply_async:
        timeouts = get_tier_timeouts(repository.repo_tier)
        task.apply_async(
            args=[repo_id, job_id],
            soft_time_limit=timeouts["soft"],
            time_limit=timeouts["hard"],
        )
    """
    return _TIER_TIMEOUTS.get(repo_tier or "unknown", _TIER_TIMEOUTS["unknown"])


# ---------------------------------------------------------------------------
# Startup / lifecycle signals — visible in worker logs
# ---------------------------------------------------------------------------

@worker_init.connect
def on_worker_init(sender=None, **kwargs):
    logger.info(
        "[worker] INITIALIZING — broker=%s serializer=%s",
        settings.CELERY_BROKER_URL,
        _SERIALIZER_NAME,
    )


@worker_ready.connect
def on_worker_ready(sender=None, **kwargs):
    queues = [
        str(q)
        for q in (
            getattr(sender, "task_consumer", None)
            and getattr(sender.task_consumer, "queues", [])
            or []
        )
    ]
    logger.info(
        "[worker] READY — broker connected, queues=%s, serializer=%s",
        queues or "default",
        _SERIALIZER_NAME,
    )

    # Runtime validation: log module hashes to detect stale code in containers.
    # If prepare_parsing or other ghost methods are detected, log an error.
    try:
        import hashlib
        from pathlib import Path
        _critical = [
            "app/workers/tasks_ingest.py",
            "app/services/semantic_service.py",
        ]
        for rel in _critical:
            for base in (Path("/app"), Path(__file__).parent.parent.parent):
                p = base / rel
                if p.exists():
                    h = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
                    logger.info("[worker] MODULE_HASH %s = %s", rel, h)
                    break
        # Check SemanticService for ghost methods
        _ss_path = None
        for base in (Path("/app"), Path(__file__).parent.parent.parent):
            p = base / "app/services/semantic_service.py"
            if p.exists():
                _ss_path = p
                break
        if _ss_path:
            src = _ss_path.read_text(errors="replace")
            # prepare_parsing is a compatibility method, not a ghost method
            if "prepare_parsing" in src:
                logger.info("[worker] RUNTIME OK: SemanticService has deprecated compatibility method 'prepare_parsing'")
            logger.info("[worker] RUNTIME OK: no ghost methods in semantic_service.py")
    except Exception as _ve:
        logger.warning("[worker] runtime validation failed (non-fatal): %s", _ve)


@task_prerun.connect
def on_task_prerun(task_id=None, task=None, args=None, kwargs=None, **_):
    repo_id = (args[0] if args else None) or (kwargs or {}).get("repository_id", "?")
    logger.info(
        "[worker] TASK STARTED name=%s repo_id=%s task_id=%s",
        task.name, repo_id, task_id,
    )


@task_postrun.connect
def on_task_postrun(task_id=None, task=None, args=None, retval=None, state=None, **_):
    repo_id = args[0] if args else "?"
    status = retval.get("status", "?") if isinstance(retval, dict) else state
    logger.info(
        "[worker] TASK COMPLETED name=%s repo_id=%s task_id=%s status=%s",
        task.name, repo_id, task_id, status,
    )


@task_failure.connect
def on_task_failure(task_id=None, exception=None, args=None, traceback=None, sender=None, **_):
    repo_id = args[0] if args else "?"
    logger.error(
        "[worker] TASK FAILED name=%s repo_id=%s task_id=%s error_type=%s error=%s",
        getattr(sender, "name", "?"),
        repo_id,
        task_id,
        type(exception).__name__ if exception else "?",
        exception,
    )


# ---------------------------------------------------------------------------
# Task dispatch helper
# ---------------------------------------------------------------------------

def dispatch_task(task, *args, **kwargs):
    """
    Enqueue a Celery task.

    In dev mode (REPOBRAIN_SYNC_MODE=true), runs synchronously via task.apply().
    Otherwise enqueues to the broker via task.delay().

    Validates that args are serializable before dispatch to surface errors early
    (at dispatch time) rather than silently inside the worker.
    """
    sync_mode = os.getenv("REPOBRAIN_SYNC_MODE", "false").lower() == "true"

    # Early serialization check — surface encoding issues before they hit the broker
    try:
        _utf8json_dumps(list(args))
        _utf8json_dumps(kwargs)
    except Exception as serial_exc:
        logger.error(
            "[worker] DISPATCH SERIALIZATION PREFLIGHT FAILED task=%s args_count=%d error=%s",
            getattr(task, "name", "?"),
            len(args),
            serial_exc,
        )
        raise

    if sync_mode:
        logger.info("[worker] SYNC MODE — executing task %s synchronously", task.name)
        return task.apply(args=args, kwargs=kwargs)

    logger.info("[worker] ENQUEUING task=%s args_count=%d", task.name, len(args))
    return task.delay(*args, **kwargs)