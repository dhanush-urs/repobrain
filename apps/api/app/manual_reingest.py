import sys
from app.db.session import SessionLocal
from app.services.ingestion_service import IngestionService

def main():
    db = SessionLocal()
    repo_id = "3887cef1-29a8-4bc5-875f-2e078d15ef25"
    print(f"Triggering manual re-ingestion for {repo_id}...")
    service = IngestionService(db)
    service.run_pipeline(repo_id)
    print("Re-ingestion complete!")
    
if __name__ == "__main__":
    main()
