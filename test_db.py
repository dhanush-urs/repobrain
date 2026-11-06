import sys
import os
sys.path.insert(0, os.path.abspath('apps/api'))

from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine
from app.db.database import DATABASE_URL
from app.models.repository import Repository

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
db = SessionLocal()

r = db.query(Repository).filter(Repository.id == 'b345a8db-7fa0-4ac6-b8ce-244f5632a368').first()
print(r.summary)
