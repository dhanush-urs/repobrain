import sys
import os

from dotenv import load_dotenv
load_dotenv(dotenv_path="/Users/dhanushursmk/Documents/Repo/repobrain/.env")
os.environ["DATABASE_URL"] = "postgresql+psycopg://repobrain:repobrain@localhost:5432/repobrain"

sys.path.append("/Users/dhanushursmk/Documents/Repo/repobrain/apps/api")
from app.db.session import SessionLocal
from sqlalchemy import text

def check_db():
    db = SessionLocal()
    try:
        repo_count = db.execute(text("SELECT COUNT(*) FROM repositories")).scalar()
        file_count = db.execute(text("SELECT COUNT(*) FROM files")).scalar()
        print(f"Repositories: {repo_count}")
        print(f"Files: {file_count}")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    check_db()
