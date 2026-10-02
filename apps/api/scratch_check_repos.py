import sys
import os

from dotenv import load_dotenv
load_dotenv(dotenv_path="/Users/dhanushursmk/Documents/Repo/repobrain/.env")
os.environ["DATABASE_URL"] = "postgresql+psycopg://repobrain:repobrain@localhost:5432/repobrain"

sys.path.append("/Users/dhanushursmk/Documents/Repo/repobrain/apps/api")
from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.db.models.repo_job import RepoJob

def check_repos():
    db = SessionLocal()
    try:
        repos = db.query(Repository).all()
        print(f"Total repos: {len(repos)}")
        for repo in repos:
            print(f"Repo: {repo.id} | Name: {repo.name} | Status: {repo.status}")
    finally:
        db.close()

if __name__ == "__main__":
    check_repos()
