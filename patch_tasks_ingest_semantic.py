import re

with open("apps/api/app/workers/tasks_ingest.py", "r") as f:
    content = f.read()

# 1. Add "Repository cloned"
if "CLONE OK" in content and "Repository cloned" not in content:
    content = content.replace(
        '                 clone_ms=f"{clone_elapsed:.0f}")',
        '                 clone_ms=f"{clone_elapsed:.0f}")\n            logger.info("Repository cloned")'
    )

# 2. Add "Repository scanned"
if "DETECT OK" in content and "Repository scanned" not in content:
    content = content.replace(
        '                 detect_ms=f"{detect_elapsed:.0f}")',
        '                 detect_ms=f"{detect_elapsed:.0f}")\n            logger.info("Repository scanned")'
    )

# 3. Add "Parser initialized" and "Semantic initialized"
if "semantic_service = SemanticService(db)" in content and "Parser initialized" not in content:
    content = content.replace(
        '        semantic_service = SemanticService(db)',
        '        semantic_service = SemanticService(db)\n        logger.info("Parser initialized")\n        logger.info("Semantic initialized")'
    )

# 4. Safe semantic parsing
# We need to wrap parse_files_batch
old_parse = """                if indexing_tier != "lightweight":
                    parse_result = semantic_service.parse_files_batch(repository, file_batch, local_path)
                    parsed_files += parse_result["parsed_files"]
                    symbols_extracted += parse_result["total_symbols"]"""

new_parse = """                if indexing_tier != "lightweight":
                    try:
                        parse_result = semantic_service.parse_files_batch(repository, file_batch, local_path)
                        parsed_files += parse_result["parsed_files"]
                        symbols_extracted += parse_result["total_symbols"]
                        
                        # Initialize tracking flag for partial analysis
                        if repository.analysis_metrics is None:
                            repository.analysis_metrics = {}
                        repository.analysis_metrics["semantic_enabled"] = True
                    except Exception as e:
                        logger.error(f"[SEMANTIC ERROR]\\nRepository: {repository.name}\\nError: {e}")
                        indexing_tier = "partial"
                        repository.indexing_mode = "partial"
                        if repository.analysis_metrics is None:
                            repository.analysis_metrics = {}
                        repository.analysis_metrics["semantic_enabled"] = False
                        _safe_commit(db, "partial_degrade", repo_id=repository_id, status="indexing")"""

content = content.replace(old_parse, new_parse)

# 5. Enrich & finalize parsing safe wrapper and "Graph generation started"
old_intel = """            if indexing_tier != "lightweight":
                job.message = "Stage: PARSE — Building repository intelligence"
                _safe_commit(db, "intel_start", repo_id=repository_id, status="parsing")
                
                semantic_service.enrich_repository(repository)
                semantic_service.finalize_parsing(repository)
                
                intel_service = RepoIntelligenceService(db)
                intel_service.build_repo_intelligence(repository)
                
                repository.status = "parsed"
                _safe_commit(db, "parse_done", repo_id=repository_id, status="parsed")"""

new_intel = """            if indexing_tier not in ("lightweight", "partial"):
                job.message = "Stage: PARSE — Building repository intelligence"
                _safe_commit(db, "intel_start", repo_id=repository_id, status="parsing")
                
                try:
                    semantic_service.enrich_repository(repository)
                    logger.info("Graph generation started")
                    semantic_service.finalize_parsing(repository)
                    
                    intel_service = RepoIntelligenceService(db)
                    intel_service.build_repo_intelligence(repository)
                    
                    repository.status = "parsed"
                    _safe_commit(db, "parse_done", repo_id=repository_id, status="parsed")
                except Exception as e:
                    logger.error(f"[SEMANTIC ERROR]\\nRepository: {repository.name}\\nError: {e}")
                    indexing_tier = "partial"
                    repository.indexing_mode = "partial"
                    if repository.analysis_metrics is None:
                        repository.analysis_metrics = {}
                    repository.analysis_metrics["semantic_enabled"] = False
                    
                    repository.status = "parsed" # Still proceed
                    _safe_commit(db, "partial_parse_done", repo_id=repository_id, status="parsed")
            elif indexing_tier == "partial":
                job.message = f"Partial Mode: {total_files} files ingested. Deep indexing degraded due to errors."
                repository.status = "parsed"
                _safe_commit(db, "partial_done", repo_id=repository_id, status="parsed")"""

content = content.replace(old_intel, new_intel)

# 6. Add "Embedding started" and bypass embeddings on "partial"
# Find STAGE 5: EMBED
# We just need to check if indexing_tier in ("sampled", "partial", "lightweight") for skipping embeddings.
old_embed = """        if indexing_tier == "sampled":
            _log("warning", repository_id, "embedding", "SAMPLED TIER: Skipping embedding generation.")
            repository.status = "ready"
            job.status = "completed"
            job.message = f"Sampled Mode: {total_files} files ingested. Embeddings skipped."
            _safe_commit(db, "sampled_done", repo_id=repository_id, status="ready")"""

new_embed = """        if indexing_tier in ("sampled", "partial", "lightweight"):
            _log("warning", repository_id, "embedding", f"{indexing_tier.upper()} TIER: Skipping embedding generation.")
            repository.status = "ready"
            job.status = "completed"
            job.message = f"{indexing_tier.capitalize()} Mode: {total_files} files ingested. Embeddings skipped."
            _safe_commit(db, f"{indexing_tier}_done", repo_id=repository_id, status="ready")"""

content = content.replace(old_embed, new_embed)

# 7. Before embed_repository.apply_async, add "Embedding started"
old_defer = """                try:
                    from app.workers.tasks_embed import embed_repository
                    embed_repository.apply_async("""
new_defer = """                try:
                    logger.info("Embedding started")
                    from app.workers.tasks_embed import embed_repository
                    embed_repository.apply_async("""

content = content.replace(old_defer, new_defer)

with open("apps/api/app/workers/tasks_ingest.py", "w") as f:
    f.write(content)

print("tasks_ingest.py patched successfully")
