import sys
import os
sys.path.insert(0, os.path.abspath('apps/api'))

from app.db.session import SessionLocal
from app.db.models.repository import Repository

db = SessionLocal()

repos = db.query(Repository).all()
for r in repos:
    r.summary = None
db.commit()
print(f"Cleared summary cache for {len(repos)} repositories")
