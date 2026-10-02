import sys
import re
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.session import SessionLocal
from app.services.blueprint_service import BlueprintService

db = SessionLocal()
repo = db.query(Repository).filter(Repository.name == 'fastapi').first()

svc = BlueprintService(db)
ctx = svc._gather_context(repo)

for fid, path in ctx["path_map"].items():
    if "test_dependency_contextmanager.py" in path:
        lang = next((r[2] for r in ctx["file_rows"] if r[0] == fid), "unknown") or "unknown"
        print(f"Lang for test_dependency_contextmanager.py: {lang}")
