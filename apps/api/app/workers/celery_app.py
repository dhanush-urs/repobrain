from celery import Celery
from celery.signals import worker_ready, worker_init, task_prerun, task_postrun, task_failure
import os
import logging

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

celery_app = Celery(
    "repobrain_worker",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    imports=(
        "app.workers.tasks_ingest",
        "app.workers.tasks_parse",
        "app.workers.tasks_graph",
        "app.workers.tasks_embed",
        "app.workers.tasks_watchdog",
    ),
    # Watchdog: scan for stuck repos every 60 seconds
    beat_schedule={
        "watchdog-scan-every-60s": {
            "task": "app.workers.tasks_watchdog.watchdog_scan",
            "schedule": 60.0,
        },
    },
    # Task reliability settings
    task_acks_late=True,           # Ack only after task completes (survives worker crash)
    worker_prefetch_multiplier=1,  # One task at a time per worker — prevents starvation
    task_track_started=True,       # Track when tasks actually start (not just queued)
)


# ---------------------------------------------------------------------------
# Startup / lifecycle signals — visible in worker logs
# ---------------------------------------------------------------------------

@worker_init.connect
def on_worker_init(sender=None, **kwargs):
    logger.info("[worker] INITIALIZING — broker=%s", settings.CELERY_BROKER_URL)


@worker_ready.connect
def on_worker_ready(sender=None, **kwargs):
    queues = [str(q) for q in (getattr(sender, "task_consumer", None) and
                                getattr(sender.task_consumer, "queues", []) or [])]
    logger.info(
        "[worker] READY — broker connected, queues=%s, beat=True",
        queues or "default",
    )


@task_prerun.connect
def on_task_prerun(task_id=None, task=None, args=None, kwargs=None, **_):
    repo_id = (args[0] if args else None) or (kwargs or {}).get("repository_id", "?")
    logger.info("[worker] TASK STARTED name=%s repo_id=%s task_id=%s", task.name, repo_id, task_id)


@task_postrun.connect
def on_task_postrun(task_id=None, task=None, args=None, retval=None, state=None, **_):
    repo_id = (args[0] if args else "?")
    status = retval.get("status", "?") if isinstance(retval, dict) else state
    logger.info(
        "[worker] TASK COMPLETED name=%s repo_id=%s task_id=%s status=%s",
        task.name, repo_id, task_id, status,
    )


@task_failure.connect
def on_task_failure(task_id=None, exception=None, args=None, traceback=None, sender=None, **_):
    repo_id = (args[0] if args else "?")
    logger.error(
        "[worker] TASK FAILED name=%s repo_id=%s task_id=%s error=%s",
        getattr(sender, "name", "?"), repo_id, task_id, exception,
    )


# ---------------------------------------------------------------------------
# Task dispatch helper
# ---------------------------------------------------------------------------

def dispatch_task(task, *args, **kwargs):
    """
    Dispatches a task. In dev mode (REPOBRAIN_SYNC_MODE=true), runs synchronously.
    Otherwise, enqueues in Celery.
    """
    sync_mode = os.getenv("REPOBRAIN_SYNC_MODE", "false").lower() == "true"

    if sync_mode:
        logger.info("[worker] SYNC MODE — executing task %s synchronously", task.name)
        return task.apply(args=args, kwargs=kwargs)

    logger.info("[worker] ENQUEUING task %s", task.name)
    return task.delay(*args, **kwargs)