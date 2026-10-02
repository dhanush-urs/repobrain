import sys
import os

from dotenv import load_dotenv
load_dotenv(dotenv_path="/Users/dhanushursmk/Documents/Repo/repobrain/.env")
os.environ["DATABASE_URL"] = "postgresql+psycopg://repobrain:repobrain@localhost:5432/repobrain"

sys.path.append("/Users/dhanushursmk/Documents/Repo/repobrain/apps/api")
from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.db.models.repo_job import RepoJob

def check_status():
    db = SessionLocal()
    try:
        repos = db.query(Repository).filter(Repository.repo_url.ilike('%react%')).all()
        for repo in repos:
            print(f"Repo: {repo.id} | Name: {repo.name} | Status: {repo.status} | Tier: {repo.indexing_tier}")
            jobs = db.query(RepoJob).filter(RepoJob.repository_id == repo.id).all()
            for job in jobs:
                print(f"  Job: {job.id} | Status: {job.status} | Stage: {job.current_stage}")
    finally:
        db.close()

if __name__ == "__main__":
    check_status()
