import sys
import re
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.session import SessionLocal
from app.services.blueprint_service import BlueprintService
from app.services.blueprint_service import _FASTAPI_ROUTE

db = SessionLocal()
repo = db.query(Repository).filter(Repository.name == 'fastapi').first()

svc = BlueprintService(db)
ctx = svc._gather_context(repo)

found_routes = []
for fid, content in ctx["content_map"].items():
    lang = next((r[2] for r in ctx["file_rows"] if r[0] == fid), "unknown") or "unknown"
    if lang == "python":
        for m in _FASTAPI_ROUTE.finditer(content):
            found_routes.append(m.group(1))

print(f"Regex found {len(found_routes)} routes directly!")
