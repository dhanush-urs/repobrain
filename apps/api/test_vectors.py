import os
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.db.models.repository import Repository
from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.file import File
from app.services.embedding_service import EmbeddingService

from app.db.session import SessionLocal

def main():
    with SessionLocal() as db:
        # Find fastapi repo
        repo = db.scalar(select(Repository).where(Repository.name == "fastapi").limit(1))
        if not repo:
            print("FastAPI repo not found.")
            return

        print(f"Repo ID: {repo.id}, Status: {repo.status}")
        
        # Check files
        files_count = db.scalar(select(func.count(File.id)).where(File.repository_id == repo.id))
        print(f"Files: {files_count}")
        
        # Check chunks
        chunks_count = db.scalar(select(func.count(EmbeddingChunk.id)).where(EmbeddingChunk.repository_id == repo.id))
        print(f"Chunks: {chunks_count}")
        
        # Check semantic search
        svc = EmbeddingService(db)
        query = "Where is the FastAPI main application class defined?"
        print(f"\nQuerying: {query}")
        
        try:
            semantic_res = svc.semantic_search(repo.id, query, top_k=5)
            for i, r in enumerate(semantic_res):
                print(f"  [{i}] Score: {r['score']:.4f} File: {r['file_path']}")
        except Exception as e:
            print(f"Semantic search failed: {e}")
            
        print(f"\nHybrid search:")
        try:
            hybrid_res = svc.hybrid_search(repo.id, query, top_k=5)
            for i, r in enumerate(hybrid_res):
                print(f"  [{i}] Score: {r['score']:.4f} File: {r['file_path']} Type: {r.get('match_type')}")
        except Exception as e:
            print(f"Hybrid search failed: {e}")

if __name__ == "__main__":
    main()
