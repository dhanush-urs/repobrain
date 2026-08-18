import os
import sys
import json
sys.path.insert(0, os.path.abspath('apps/api'))
from app.db.session import SessionLocal
from app.services.overview_insights_service import OverviewInsightsService
from app.db.models.repository import Repository

db = SessionLocal()
service = OverviewInsightsService(db)
repo = db.query(Repository).filter(Repository.name == "unLearn").first()
if repo:
    insights = service.get_overview_insights(repo.id)
    print(json.dumps(insights, indent=2))
else:
    print("unLearn repo not found")
