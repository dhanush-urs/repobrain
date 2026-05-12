"""
tasks_watchdog.py — Celery periodic task for self-healing stuck repos.

Runs every 60 seconds via Celery beat.  Detects repos that have been in a
running state (indexing, parsing, embedding, etc.) for longer than
WATCHDOG_STALE_SECONDS and triggers auto-heal via IndexingHealer.
"""

import logging

from app.db.session import WorkerSessionLocal
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks_watchdog.watchdog_scan", bind=True, max_retries=0)
def watchdog_scan(self) -> dict:
    """
    Periodic watchdog: find stuck repos and trigger self-healing.
    Runs every 60s via beat_schedule (configured in celery_app.py).
    """
    db = WorkerSessionLocal()
    try:
        from app.services.indexing_healer import run_watchdog
        result = run_watchdog(db)
        if result["scanned"] > 0:
            logger.info(
                "[Watchdog] Scan complete: %d healed, %d errors",
                len(result["healed"]), len(result["errors"]),
            )
        return result
    except Exception as e:
        logger.error("[Watchdog] watchdog_scan task raised: %s", e, exc_info=True)
        return {"error": str(e), "healed": [], "errors": []}
    finally:
        db.close()
