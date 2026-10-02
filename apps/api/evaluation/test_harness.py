import sys
import os
from pathlib import Path
import tempfile

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ENABLE_GEMINI"] = "true"
os.environ["LLM_PROVIDER"] = "gemini"

# Read gemini api key from .env
with open(".env") as f:
    for line in f:
        if line.startswith("GEMINI_API_KEY="):
            os.environ["GEMINI_API_KEY"] = line.strip().split("=")[1]
            break

sys.path.insert(0, str(Path.cwd() / "apps" / "api"))

from app.db.session import engine, SessionLocal
from app.db.base import Base
from app.intelligence.repository_intelligence_orchestrator import RepositoryIntelligenceOrchestrator

# Ensure tables exist
Base.metadata.create_all(bind=engine)

def run():
    db = SessionLocal()
    orchestrator = RepositoryIntelligenceOrchestrator(db)
    
    # Create dummy repo
    temp_dir = Path(tempfile.mkdtemp())
    (temp_dir / "index.js").write_text("""
    function hello() { return 'world'; }
    """)
    
    try:
        res = orchestrator.index_repository("test_repo", temp_dir)
        print("Indexed:", res.success)
        
        q_res = orchestrator.query("test_repo", "Where is the hello function?")
        print("Answer:", q_res.answer)
    finally:
        db.close()

if __name__ == "__main__":
    run()
