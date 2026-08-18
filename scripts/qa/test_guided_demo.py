import os
import sys

# Add apps/api to path so imports work correctly
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../apps/api')))

from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.services.guided_demo_service import GuidedDemoService
from sqlalchemy import select

def main():
    db = SessionLocal()
    
    # We will test against unLearn repository since it's specifically mentioned
    repos = db.execute(select(Repository).where(Repository.full_name.ilike('%unLearn%'))).scalars().all()
    if not repos:
        print("Could not find unLearn repository. Exiting test.")
        sys.exit(1)
        
    repo = repos[0]
    print(f"Testing against repository: {repo.full_name} ({repo.id})")
    
    # Run guided demo service
    demo_service = GuidedDemoService(db)
    result = demo_service.generate(repo)
    
    viva_questions = result.get("viva_questions", [])
    
    print("\n\n--- VIVA QUESTIONS ---")
    for q in viva_questions:
        print(f"\nQ: {q['question']}")
        print(f"Cat: {q['category']}")
        print(f"Confidence: {q.get('confidence', 'N/A')}")
        print(f"Short: {q['short_answer']}")
        print(f"Long: {q['long_answer']}")

if __name__ == "__main__":
    main()
