import sys
sys.path.append('.')
from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.services.semantic_service import SemanticService

db = SessionLocal()
# Find the repository that has bbe725fc-19e7-4ba5-954e-6c0a483141b1
repo = db.get(Repository, 'bbe725fc-19e7-4ba5-954e-6c0a483141b1')
if not repo:
    print("Repo not found")
    sys.exit(1)

print(f"Repo found: {repo.name}")
try:
    svc = SemanticService(db)
    res = svc.parse_repository(repo)
    print("Result:", res)
except Exception as e:
    import traceback
    traceback.print_exc()
