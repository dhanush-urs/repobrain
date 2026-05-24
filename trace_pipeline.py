import os
import sys
import time
from pathlib import Path

# Add the apps/api dir to PYTHONPATH
sys.path.insert(0, str(Path(__file__).parent / "apps/api"))

from sqlalchemy import select
from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.db.models.repo_job import RepoJob
from app.services.ingestion_service import IngestionService
from app.services.semantic_service import SemanticService
from app.services.repo_intelligence_service import RepoIntelligenceService
from app.services.embedding_service import EmbeddingService
from app.utils.git_utils import clone_repository

def print_stage(name, input_val, output_val, duration_ms):
    print(f"\n{name}:")
    print(f"input: {input_val}")
    print(f"output: {output_val}")
    print(f"processing duration: {duration_ms:.0f}ms")

class PipelineIntegrityError(Exception):
    pass

def trace_pipeline():
    repo_url = "https://github.com/flutter/flutter"
    repo_name = "flutter"
    
    db = SessionLocal()
    try:
        # 1. Setup/Get Repository
        repo = db.scalar(select(Repository).where(Repository.repo_url == repo_url))
        if not repo:
            repo = Repository(
                repo_url=repo_url,
                name=repo_name,
                owner="flutter",
                default_branch="master",
                status="pending"
            )
            db.add(repo)
            db.commit()
            db.refresh(repo)
            
        print(f"Tracing repository: {repo.owner}/{repo.name} (ID: {repo.id})")
        
        ingestion_service = IngestionService(db)
        semantic_service = SemanticService(db)
        intel_service = RepoIntelligenceService(db)
        embedding_service = EmbeddingService(db)
        
        # --- STAGE 1: CLONE ---
        t0 = time.monotonic()
        try:
            local_path, commit_sha, snapshot = ingestion_service.clone_and_snapshot(repo)
            clone_duration = (time.monotonic() - t0) * 1000
            print_stage("CLONE", repo.repo_url, f"{local_path} (SHA: {commit_sha[:8]})", clone_duration)
        except Exception as e:
            print(f"CLONE FAILED: {e}")
            return
            
        # --- STAGE 2: CLASSIFY ---
        t0 = time.monotonic()
        try:
            metadata = ingestion_service.detect_repo_metadata(repo, local_path)
            classify_duration = (time.monotonic() - t0) * 1000
            print_stage(
                "CLASSIFY", 
                str(local_path), 
                f"lang={metadata.get('primary_language')} framework={metadata.get('detected_frameworks')}", 
                classify_duration
            )
        except Exception as e:
            print(f"CLASSIFY FAILED: {e}")
            return
            
        # --- STAGE 3: INGEST (FILE DISCOVERY) ---
        t0 = time.monotonic()
        try:
            import os as _os
            raw_count = sum(len(files) for _, _, files in _os.walk(str(local_path)))
            
            total_files = ingestion_service.ingest_file_inventory(repo, local_path)
            ingest_duration = (time.monotonic() - t0) * 1000
            
            print_stage("SCAN", str(local_path), f"{total_files} files (raw os.walk: {raw_count})", ingest_duration)
            
            if raw_count > 0 and total_files == 0:
                raise PipelineIntegrityError(f"SCAN integrity failed: {raw_count} files on disk, but 0 ingested.")
        except Exception as e:
            print(f"INGEST FAILED: {e}")
            return

        # --- STAGE 4: PARSE ---
        t0 = time.monotonic()
        try:
            from app.db.models.file import File
            parser_input_count = db.scalar(select(db.func.count(File.id)).where(File.repository_id == repo.id, File.parse_status == "content_extracted"))
            
            parse_result = semantic_service.parse_repository(repo)
            parse_duration = (time.monotonic() - t0) * 1000
            
            # Count output symbols
            from app.db.models.symbol import Symbol
            symbols_extracted = db.scalar(select(db.func.count(Symbol.id)).where(Symbol.repository_id == repo.id))
            
            print_stage("PARSE", f"{parser_input_count} files to parse", f"{symbols_extracted} symbols extracted", parse_duration)
            
            if parser_input_count > 0 and symbols_extracted == 0:
                raise PipelineIntegrityError(f"PARSE integrity failed: {parser_input_count} files parsed, but 0 symbols extracted.")
                
        except Exception as e:
            print(f"PARSE FAILED: {e}")
            return
            
        # --- STAGE 5: GRAPH/ENRICH ---
        t0 = time.monotonic()
        try:
            semantic_service.enrich_repository(repo)
            enrich_duration = (time.monotonic() - t0) * 1000
            print_stage("ENRICH (Dependencies)", f"{symbols_extracted} symbols", "Done", enrich_duration)
            
            t0 = time.monotonic()
            intel_service.build_repo_intelligence(repo)
            intel_duration = (time.monotonic() - t0) * 1000
            print_stage("INTELLIGENCE (Graph)", f"Repo {repo.id}", "Done", intel_duration)
            
        except Exception as e:
            print(f"GRAPH FAILED: {e}")
            import traceback
            traceback.print_exc()
            return
            
        print("\nPIPELINE TRACE COMPLETE.")
            
    finally:
        db.close()

if __name__ == "__main__":
    trace_pipeline()
