import sys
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

found_test = False
for fid, path in ctx["path_map"].items():
    if "test_dependency_contextmanager.py" in path:
        found_test = True
        print(f"Found file in path_map! Content length: {len(ctx['content_map'].get(fid, ''))}")

print(f"Total files in path_map: {len(ctx['path_map'])}")
print(f"Total files in content_map: {len(ctx['content_map'])}")
