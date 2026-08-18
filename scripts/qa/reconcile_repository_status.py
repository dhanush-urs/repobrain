import os
import sys

# Add apps/api to path so imports work correctly
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../apps/api')))

from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.db.models.repo_job import RepoJob
from app.services.ingestion_service import IngestionService
from app.workers.tasks_ingest import index_repository
from app.utils.time import utc_now
from sqlalchemy import select, or_

def reconcile():
    db = SessionLocal()
    ingestion_service = IngestionService(db)
    
    # 1. Discover repositories stuck in non-terminal states OR explicitly "embedded" or "ready" without artifacts
    # Wait, the prompt says: A. Status = EMBEDDED -> finalize -> READY.
    stuck_repos = db.execute(
        select(Repository).where(
            or_(
                Repository.status == "embedded",
                Repository.status == "indexing",
                Repository.status == "indexing_graph",
                Repository.status == "classifying",
                Repository.status == "cloning"
            )
        )
    ).scalars().all()
    
    print(f"Found {len(stuck_repos)} potentially stuck non-terminal repositories.")
    
    for repo in stuck_repos:
        print(f"Reconciling {repo.full_name} (Current Status: {repo.status})")
        
        # Check actual artifacts
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        if is_ready:
            print(f"  -> All artifacts present. Marking as READY.")
            repo.status = "ready"
            repo.ready_at = utc_now()
            db.commit()
            print(f"  [RESULT] {repo.full_name}: {repo.status} -> READY")
        else:
            # Need to resume ingestion
            print(f"  -> Artifacts missing. Resuming ingestion pipeline...")
            
            # Find an active or latest job to resume
            latest_job = db.execute(
                select(RepoJob)
                .where(RepoJob.repository_id == repo.id)
                .order_by(RepoJob.created_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            
            job_id = latest_job.id if latest_job else "reconciled_job_" + repo.id[:8]
            
            if not latest_job:
                new_job = RepoJob(
                    id=job_id,
                    repository_id=repo.id,
                    job_type="ingestion",
                    status="running",
                    started_at=utc_now()
                )
                db.add(new_job)
                db.commit()
                
            try:
                # Dispatch the pipeline again. PipelineOrchestrator will skip already completed stages
                index_repository.apply_async(args=[repo.id, job_id])
                print(f"  [RESULT] {repo.full_name}: Resumed ingestion pipeline (Job: {job_id})")
            except Exception as e:
                print(f"  [ERROR] {repo.full_name}: Failed to resume pipeline: {e}")
                repo.status = "failed"
                repo.failure_reason = str(e)
                db.commit()

    # 2. Check for False Ready States (E. Status = READY, artifacts missing -> flag inconsistent state)
    ready_repos = db.execute(
        select(Repository).where(Repository.status == "ready")
    ).scalars().all()
    
    print(f"\nVerifying {len(ready_repos)} READY repositories for consistency...")
    for repo in ready_repos:
        is_ready = ingestion_service.is_repository_ready(repo.id)
        if not is_ready:
            print(f"  [WARNING] {repo.full_name} is marked READY but is missing artifacts! Flagging as FAILED.")
            repo.status = "failed"
            repo.failure_reason = "Reconciliation: Missing required ingestion artifacts despite READY status."
            db.commit()

    db.close()
    print("\nReconciliation complete.")

if __name__ == "__main__":
    reconcile()
