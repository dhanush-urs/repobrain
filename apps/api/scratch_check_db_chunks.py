import sys
import os

from dotenv import load_dotenv
load_dotenv(dotenv_path="/Users/dhanushursmk/Documents/Repo/repobrain/.env")
os.environ["DATABASE_URL"] = "postgresql+psycopg://repobrain:repobrain@localhost:5432/repobrain"

sys.path.append("/Users/dhanushursmk/Documents/Repo/repobrain/apps/api")
from app.db.session import SessionLocal
from app.db.models.embedding_chunk import EmbeddingChunk

def check_chunks():
    db = SessionLocal()
    try:
        chunks = db.query(EmbeddingChunk).filter(EmbeddingChunk.content.ilike('%dawidd6%')).all()
        for chunk in chunks:
            print(f"Repo ID: {chunk.repository_id} | File ID: {chunk.file_id} | Content: {chunk.content[:100]}")
    finally:
        db.close()

if __name__ == "__main__":
    check_chunks()
