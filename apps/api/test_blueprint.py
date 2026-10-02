import asyncio
import os
import sys

# Setup django/fastapi environment if needed, but since it's FastAPI, we can just use the db context directly
from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.services.blueprint_service import BlueprintService

def main():
    db = SessionLocal()
    try:
        repo = db.query(Repository).first()
        if not repo:
            print("No repository found in db")
            return
        print(f"Generating blueprint for repo: {repo.id} ({repo.name})")
        service = BlueprintService(db)
        blueprint = service.generate(repo)
        print("Generated successfully! Keys:", blueprint.keys())
    except Exception as e:
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    sys.path.append(os.getcwd())
    main()
