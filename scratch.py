from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.db.models.repo_intelligence import RepoIntelligence

db = SessionLocal()
repo = db.query(Repository).filter(Repository.full_name.like("%cal.diy%")).first()
if repo:
    print(f"Found repo: {repo.full_name}")
    print(f"Status: {repo.status}")
    intel = db.query(RepoIntelligence).filter(RepoIntelligence.repository_id == repo.id).first()
    if intel:
        print(f"Intel Repo Type: {getattr(intel, 'repository_type', 'Missing Column')}")
        print(f"Intel Arch: {getattr(intel, 'architecture_summary_text', 'Missing Column')}")
    else:
        print("No intel found.")
else:
    print("Repo cal.diy not found")
