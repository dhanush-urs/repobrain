import logging
import struct
import uuid
from typing import Optional

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models.repository import Repository
from app.db.models.repo_job import RepoJob
from app.db.models.repository_pipeline_run import RepositoryPipelineRun
from app.utils.time import utc_now

logger = logging.getLogger(__name__)


def get_repo_lock_id(repo_id: str) -> int:
    """Generate a stable 64-bit integer lock ID from a UUID string."""
    return struct.unpack("q", uuid.UUID(repo_id).bytes[:8])[0]


class PipelineOrchestrator:
    """
    Manages deterministic pipeline dispatch, resumability, and concurrency locks.
    """

    def __init__(self, db: Session):
        self.db = db

    def acquire_lock(self, repo_id: str) -> bool:
        """
        Acquire a TRANSACTION-level PostgreSQL advisory lock.

        Using pg_try_advisory_xact_lock instead of pg_try_advisory_lock because:
        - Transaction-level locks are automatically released at the end of the
          transaction (commit or rollback). No explicit release call needed.
        - Session-level locks (pg_advisory_lock) persist for the connection's
          lifetime and can cause false conflicts when Celery workers reuse
          connections from the pool across chained pipeline stages.
        """
        lock_id = get_repo_lock_id(repo_id)
        try:
            result = self.db.execute(
                text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                {"lock_id": lock_id}
            ).scalar()
            return bool(result)
        except Exception as e:
            logger.warning("Advisory lock acquisition failed for repo %s: %s", repo_id, e)
            return False

    def release_lock(self, repo_id: str) -> None:
        """
        No-op: pg_try_advisory_xact_lock releases automatically on transaction end.
        Kept for API compatibility with callers that call release_lock() in finally blocks.
        """
        pass  # xact-level locks auto-release — explicit release is neither needed nor allowed

    def get_or_create_pipeline_run(self, repository_id: str, job_id: str) -> RepositoryPipelineRun:
        """Fetch the active pipeline run or create a new one."""
        run = self.db.execute(
            select(RepositoryPipelineRun).where(
                RepositoryPipelineRun.repository_id == repository_id,
                RepositoryPipelineRun.job_id == job_id
            )
        ).scalar_one_or_none()

        if not run:
            run = RepositoryPipelineRun(
                repository_id=repository_id,
                job_id=job_id,
                current_stage="init",
                stage_status="pending"
            )
            self.db.add(run)
            self.db.commit()
            self.db.refresh(run)
        
        return run

    def mark_stage_started(self, run: RepositoryPipelineRun, stage_name: str, worker_id: str = None):
        run.current_stage = stage_name
        run.stage_status = "running"
        run.worker_id = worker_id
        self.db.commit()

    def mark_stage_completed(self, run: RepositoryPipelineRun, stage_name: str, duration_ms: float, metrics: dict = None):
        run.stage_status = "completed"
        
        # Merge metrics immutably for JSON column update
        import copy
        current_metrics = copy.deepcopy(run.stage_metrics) if run.stage_metrics else {}
        stage_data = current_metrics.get(stage_name, {})
        stage_data["duration_ms"] = duration_ms
        if metrics:
            stage_data.update(metrics)
        current_metrics[stage_name] = stage_data
        
        from sqlalchemy.orm.attributes import flag_modified
        run.stage_metrics = current_metrics
        flag_modified(run, "stage_metrics")
        
        self.db.commit()

    def mark_stage_failed(self, run: RepositoryPipelineRun, stage_name: str, reason: str, degraded: bool = False):
        run.stage_status = "degraded" if degraded else "failed"
        run.failure_reason = reason
        if degraded:
            run.degraded_reason = reason
        self.db.commit()

    def should_skip_stage(self, run: RepositoryPipelineRun, stage_name: str) -> bool:
        """Idempotency check: if stage already completed in this run, skip it."""
        if not run.stage_metrics:
            return False
        
        stage_data = run.stage_metrics.get(stage_name)
        if stage_data and stage_data.get("duration_ms"):
            # A completed stage always has a duration_ms recorded.
            return True
            
        return False

    def get_pipeline_state(self, repository_id: str) -> Optional[dict]:
        """Format the latest pipeline run for the frontend timeline API."""
        run = self.db.execute(
            select(RepositoryPipelineRun)
            .where(RepositoryPipelineRun.repository_id == repository_id)
            .order_by(RepositoryPipelineRun.started_at.desc())
        ).scalars().first()

        if not run:
            return None

        return {
            "id": run.id,
            "job_id": run.job_id,
            "current_stage": run.current_stage,
            "stage_status": run.stage_status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "retry_count": run.retry_count,
            "worker_id": run.worker_id,
            "failure_reason": run.failure_reason,
            "degraded_reason": run.degraded_reason,
            "stage_metrics": run.stage_metrics or {}
        }

    def update_stage_progress(self, run: RepositoryPipelineRun, stage: str, progress_dict: dict):
        """Update live progress metrics for a running stage."""
        if not run.stage_metrics:
            run.stage_metrics = {}
        if stage not in run.stage_metrics:
            run.stage_metrics[stage] = {}
            
        # SQLAlchemy JSON mutations require re-assignment or flag_modified
        from sqlalchemy.orm.attributes import flag_modified
        
        run.stage_metrics[stage].update(progress_dict)
        flag_modified(run, "stage_metrics")
        self.db.commit()
