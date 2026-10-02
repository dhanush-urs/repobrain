import sys
import os

from dotenv import load_dotenv
load_dotenv(dotenv_path="/Users/dhanushursmk/Documents/Repo/repobrain/.env")
os.environ["DATABASE_URL"] = "postgresql+psycopg://repobrain:repobrain@localhost:5432/repobrain"

sys.path.append("/Users/dhanushursmk/Documents/Repo/repobrain/apps/api")
from app.db.session import SessionLocal
from app.db.models.file import File
from app.db.models.repository import Repository

def check_react():
    db = SessionLocal()
    try:
        repos = db.query(Repository).filter(Repository.repo_url.ilike('%react%')).all()
        for repo in repos:
            file_count = db.query(File).filter(File.repository_id == repo.id).count()
            print(f"Repo {repo.id} ({repo.name}) has {file_count} files in DB.")
    finally:
        db.close()

if __name__ == "__main__":
    check_react()
