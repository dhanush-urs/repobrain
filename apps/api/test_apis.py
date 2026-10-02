import sys
import logging
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.session import SessionLocal
from app.services.blueprint_service import BlueprintService

db = SessionLocal()
repo = db.query(Repository).filter(Repository.name == 'fastapi').first()
if not repo:
    print("Repo not found")
    sys.exit(1)

svc = BlueprintService(db)
ctx = svc._gather_context(repo)
apis = svc._analyze_apis_deep(ctx, [])
print("Found APIs:", len(apis))
for a in apis[:10]:
    print(a)
