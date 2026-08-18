import sys
import logging
logging.basicConfig(level=logging.INFO)

from app.db.session import get_db
from app.services.ask_repo_pipeline import AskRepoPipeline

db = next(get_db())
repo_id = "bde3d802-bd10-4128-bd52-26c8b42f6017"
pipeline = AskRepoPipeline(db)

print("Starting test...")
res = pipeline.ask(repo_id, "what is this repo about?", top_k=5)
print("Finished!")
print(res)
