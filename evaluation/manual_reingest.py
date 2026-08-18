import asyncio
from app.db.session import SessionLocal
from app.intelligence.repository_intelligence_orchestrator import RepositoryIntelligenceOrchestrator

async def main():
    db = SessionLocal()
    repo_id = "3887cef1-29a8-4bc5-875f-2e078d15ef25"
    print(f"Triggering manual re-ingestion for {repo_id}...")
    orchestrator = RepositoryIntelligenceOrchestrator(db)
    await orchestrator.process_repository(repo_id)
    print("Re-ingestion complete!")
    
if __name__ == "__main__":
    asyncio.run(main())
