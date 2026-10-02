import sys
import json
import logging
import os
logging.basicConfig(level=logging.INFO)

# Use SQLite test database
os.environ["DATABASE_URL"] = "sqlite:///test_repobrain.db"

from app.api.deps import get_db
from app.services.ask_repo_pipeline import AskRepoPipeline

def main():
    db = next(get_db())
    from app.db.models.repository import Repository
    repo = db.query(Repository).first()
    if not repo:
        print("No repo found")
        sys.exit(1)
        
    pipeline = AskRepoPipeline(db)
    result = pipeline.ask(repo.id, "Where is the websocket handled?")
    
    print(json.dumps({
        "answer": result.get("answer"),
        "confidence": result.get("confidence"),
        "claims": len(result.get("claims", [])),
        "debug": result.get("debug")
    }, indent=2))

if __name__ == "__main__":
    main()
