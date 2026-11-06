import sys
import json
import logging
import os
logging.basicConfig(level=logging.ERROR)

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.services.ask_repo_pipeline import AskRepoPipeline

engine = create_engine('postgresql+psycopg2://repobrain:repobrain@localhost/repobrain')
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
db = SessionLocal()

repos_to_test = {
    'click': "2155f38e-50b1-46cf-b19b-9d617c98bb14",
    'requests': "e912bd86-b780-4e68-ac72-213aeaeed8e0",
    'werkzeug': "b345a8db-7fa0-4ac6-b8ce-244f5632a368",
    'flask': "9475c06c-bf50-4cf7-b410-9b57e7d7883a",
    'httpx': "8d7dfe52-3bb9-4b43-8e27-385aa65aaef5",
    'fastapi': "37af9426-3a4d-437e-8748-c9e30440aa60"
}

def main():
    pipeline = AskRepoPipeline(db)
    for name, repo_id in repos_to_test.items():
        print(f"\n--- Testing {name} ---")
        try:
            result = pipeline.ask(repo_id, "What is the primary purpose of this repository?")
            print(f"Answer snippet: {result.get('answer', '')[:100]}...")
            print(f"Claims count: {len(result.get('claims', []))}")
        except Exception as e:
            print(f"Error: {e}")

if __name__ == "__main__":
    main()
