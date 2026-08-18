import os
import sys
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.db.models.repository import Repository
from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.file import File
from app.services.embedding_service import EmbeddingService
from app.llm.providers import get_embedding_provider
from app.db.session import SessionLocal

def main():
    print("========================================")
    print("EMBEDDING DIAGNOSTIC REPORT")
    print("========================================")

    with SessionLocal() as db:
        # Provider Check
        try:
            provider = get_embedding_provider()
            print(f"Configured Embedding Model : {provider.model_name}")
            
            # Dimension Check
            sample_text = "Where is the FastAPI application class defined?"
            sample_vector = provider.embed_text(sample_text)
            print(f"Embedding Dimension        : {len(sample_vector)}")
        except Exception as e:
            print(f"Embedding Model            : ERROR ({e})")
            return
            
        repo = db.scalar(select(Repository).where(Repository.name.ilike("%fastapi%")).limit(1))
        if not repo:
            print("Repository 'fastapi' not found in database. Please index it first.")
            return

        print(f"Target Repository          : {repo.name} ({repo.id})")
        print(f"Repository Status          : {repo.status}")

        total_files = db.scalar(select(func.count(File.id)).where(File.repository_id == repo.id))
        total_chunks = db.scalar(select(func.count(EmbeddingChunk.id)).where(EmbeddingChunk.repository_id == repo.id))
        print(f"Total Parsed Files         : {total_files}")
        print(f"Total Embedding Chunks     : {total_chunks}")
        
        if total_chunks > 0:
            sample_chunk = db.scalar(select(EmbeddingChunk).where(EmbeddingChunk.repository_id == repo.id).limit(1))
            from app.embeddings.embedding_engine import LocalEmbeddingEngine
            engine_utils = LocalEmbeddingEngine()
            vec = engine_utils.deserialize(sample_chunk.embedding_vector)
            print(f"Database Vector Dimension  : {len(vec)}")
            print(f"Sample Vector Snippet      : [{vec[0]:.4f}, {vec[1]:.4f}, {vec[2]:.4f}, ...]")
            
        print("\n--- Semantic Retrieval Test ---")
        print(f"Query: \"{sample_text}\"")
        svc = EmbeddingService(db)
        
        try:
            # Semantic search directly
            results = svc.semantic_search(repo.id, sample_text, top_k=3)
            if not results:
                print("No semantic matches returned.")
            else:
                for i, r in enumerate(results):
                    print(f"[{i+1}] Score: {r['score']:.4f} | File: {r['file_path']}")
                    
            print("\n--- Hybrid Search Integration Test ---")
            hybrid_results = svc.hybrid_search(repo.id, sample_text, top_k=3)
            if not hybrid_results:
                print("No hybrid matches returned.")
            else:
                for i, r in enumerate(hybrid_results):
                    print(f"[{i+1}] Score: {r['score']:.4f} | Type: {r.get('match_type')} | File: {r['file_path']}")
                    
        except Exception as e:
            print(f"Retrieval Error: {e}")

if __name__ == "__main__":
    main()
