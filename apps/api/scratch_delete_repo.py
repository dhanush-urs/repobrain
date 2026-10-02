import sys
import os

from dotenv import load_dotenv
load_dotenv(dotenv_path="/Users/dhanushursmk/Documents/Repo/repobrain/.env")
os.environ["DATABASE_URL"] = "postgresql+psycopg://repobrain:repobrain@localhost:5432/repobrain"

sys.path.append("/Users/dhanushursmk/Documents/Repo/repobrain/apps/api")
from app.db.session import SessionLocal
from app.db.models.repository import Repository

def delete_react_repo():
    db = SessionLocal()
    try:
        repos = db.query(Repository).filter(Repository.repo_url.ilike('%react/react%')).all()
        if not repos:
            print("React repository not found in DB.")
            return

        for repo in repos:
            print(f"Deleting repository: {repo.name} ({repo.id})")
            db.delete(repo)
            db.commit()
            print(f"Successfully deleted {repo.name}.")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    delete_react_repo()
