import sys
print("Starting script...")
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models.repository import Repository
from app.services.repository_service import RepositoryService
from app.services.job_service import JobService
from app.workers.celery_app import dispatch_task
from app.workers.tasks_ingest import index_repository
from app.db.session import SessionLocal

print("Imports done.")
db = SessionLocal()
rs = RepositoryService(db)
js = JobService(db)

for name in ["react", "next.js", "vscode"]:
    print(f"Checking {name}...")
    repo = db.query(Repository).filter(Repository.name == name).first()
    if repo:
        job = js.create_job(repository_id=repo.id, job_type="index_repository", status="queued", message="Manual trigger")
        repo.status = "pending"
        db.commit()
        dispatch_task(index_repository, repo.id, job.id)
        print(f"Triggered index for {name}")
    else:
        print(f"Repo {name} not found")
