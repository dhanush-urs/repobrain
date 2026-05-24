import sys
import os

# Add to sys path
sys.path.append("/Users/dhanushursmk/Desktop/repo/repobrain/apps/api")

from app.db.session import SessionLocal
from app.services.overview_insights_service import OverviewInsightsService

def test():
    with SessionLocal() as db:
        # Get first repo
        from app.db.models.repository import Repository
        repo = db.query(Repository).first()
        if not repo:
            print("No repos found")
            return
            
        print(f"Testing repo: {repo.name} ({repo.id})")
        svc = OverviewInsightsService(db)
        insights = svc.get_overview_insights(repo.id)
        
        print("Total Files:", insights.get("totalFiles"))
        print("Primary Framework:", insights.get("primaryFramework"))
        print("Architecture Mode:", insights.get("architectureMode"))
        
        print("\nLanguages:")
        for lang in insights.get("languages", []):
            print(f"  {lang['name']}: {lang['count']} (scaled: {lang.get('scaledCount')})")
            
        print("\nStack:")
        for cat, techs in insights.get("stack", {}).items():
            print(f"  {cat}:")
            for t in techs:
                print(f"    - {t['name']} (conf: {t['confidence']:.2f})")
                for ev in t.get("evidence", []):
                    print(f"        {ev}")

if __name__ == "__main__":
    test()
