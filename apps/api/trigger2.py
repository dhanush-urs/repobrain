import sys
import logging
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models.repository import Repository
from app.services.repository_service import RepositoryService
from app.services.job_service import JobService
from app.workers.celery_app import dispatch_task
from app.workers.tasks_ingest import index_repository
from app.db.session import SessionLocal

logging.basicConfig(level=logging.DEBUG)

db = SessionLocal()
rs = RepositoryService(db)
js = JobService(db)

repo = db.query(Repository).filter(Repository.name == "react").first()
if repo:
    print(f"Creating job for {repo.name}", flush=True)
    job = js.create_job(repository_id=repo.id, job_type="index_repository", status="queued", message="Manual trigger")
    repo.status = "pending"
    db.commit()
    print("Dispatching...", flush=True)
    dispatch_task(index_repository, str(repo.id), str(job.id))
    print("Dispatched!", flush=True)
