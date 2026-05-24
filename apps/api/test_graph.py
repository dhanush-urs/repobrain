import sys
import os
sys.path.append(".")
os.environ["APP_ENV"] = "development"
from app.db.session import engine
from sqlalchemy import text

with engine.connect() as conn:
    res = conn.execute(text("SELECT COUNT(*), edge_type FROM dependency_edges WHERE target_file_id IS NOT NULL GROUP BY edge_type"))
    for row in res:
        print("Resolved:", row)
    
    res2 = conn.execute(text("SELECT COUNT(*), edge_type FROM dependency_edges WHERE target_file_id IS NULL GROUP BY edge_type"))
    for row in res2:
        print("Unresolved:", row)
