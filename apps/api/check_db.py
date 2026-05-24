import sys
import os
sys.path.append(".")
os.environ["APP_ENV"] = "development"
from app.db.session import engine
from sqlalchemy import text

with engine.connect() as conn:
    res = conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='files'"))
    cols = [r[0] for r in res]
    print("Columns:", cols)
