# RepoBrain Functional Repair Audit

## 1. Architecture Discovered
- **Backend API**: FastAPI running in `apps/api/app`.
- **Database**: PostgreSQL with pgvector, managed by SQLAlchemy.
- **Task Queue**: Celery with Redis broker, splitting ingestion into 6 isolated stages.
- **LLM / Embedding Layer**: Abstraction layer in `app.llm.providers`. Supposed to use `sentence-transformers` for local embeddings and `Ollama` for local LLM text generation.
- **Graph Layer**: Relationships extracted from AST into `DependencyEdge` and `Symbol` tables.
- **Search Engine**: `EmbeddingService` implementing `hybrid_search` (lexical exact + BM25 + semantic vector).

## 2. Ingestion Flow
1. `stage_clone_and_scan`: Clones repo and detects languages.
2. `stage_ast_discovery_and_parse`: Parses code into AST, creating `File` and `Symbol` records.
3. `stage_semantic_enrichment`: High-level intelligence generation.
4. `stage_graph_generation`: Extracts dependency edges.
5. `stage_embed_generation`: Generates vectors and stores in `EmbeddingChunk`.
6. `stage_finalize_indexing`: Checks if all pieces are ready and marks repository as `ready`.

## 3. Retrieval Flow
- Orchestrated by `EmbeddingService.hybrid_search`.
- Tries exact token/substring matches (`ilike`).
- Falls back to `semantic_search` (cosine similarity using pgvector).
- Tries path matches.
- Applies cross-encoder reranking and noise filtering (drops low-scoring semantic matches).

## 4. Ask Repo Flow
- Endpoint: `POST /api/v1/repos/{repo_id}/ask`.
- Handled by `AskRepoPipeline.ask`.
- Normalizes query → extracts intents (e.g. `ARCHITECTURE`) and entities (files, symbols).
- Retrieves evidence via metadata matching, lexical entity matching, and `hybrid_search`.
- Ranks evidence, constructs context, and synthesizes JSON response via `Ollama`.
- Verifies claims against evidence.

## 5. Current Failures
- **Semantic Retrieval Precision/Recall = 0.00**.
- Ask Repo cannot answer cross-file or semantic questions because it receives no relevant evidence from the database.
- Missing dependencies cause silent degradation of core AI systems.

## 6. Root Causes
1. **Missing Vector Embedding Dependency**: `sentence-transformers` is not present in `requirements.txt`. The embedding engine silently catches `ImportError` and falls back to a dummy "hashing-based vectorizer" (`LocalEmbeddingProvider`). This generates meaningless vectors that fail cosine similarity checks.
2. **Aggressive Code-Query Filtering**: `hybrid_search` flags queries containing words like "class" or "return" as code queries. It then applies a strict identity-token filter that throws away semantic results if they don't contain specific query tokens, killing recall.
3. **Graph Integration Missing from Core Search**: The `AskRepoPipeline` only uses `DependencyEdge` if it hits an exact lexical symbol match. It doesn't actively retrieve graph neighbors for semantic chunks.

## 7. Files Responsible
- `apps/api/requirements.txt` (Missing `sentence-transformers`)
- `apps/api/app/llm/providers.py` (Fallback logic hiding the missing dependency)
- `apps/api/app/services/embedding_service.py` (Strict token filtering in `hybrid_search`)
- `apps/api/app/services/ask_repo_pipeline.py` (Graph expansion limits)

## 8. Fixes Required
1. Add `sentence-transformers>=3.4.1` and required PyTorch dependencies to `requirements.txt` and ensure the Docker container rebuilds correctly.
2. Remove the "hashing-based vectorizer" fallback — the pipeline should fail loudly if the embedding model is unavailable, not silently produce garbage.
3. Fix the `is_code_query` heuristic in `hybrid_search` so natural language queries like "Where is the FastAPI main application class defined?" are not incorrectly classified as raw code snippets.
4. Run `POST /repos/{repo_id}/reindex` to force the system to generate real semantic embeddings for the test repositories.
5. Create a suite of 10 simple control questions to guarantee grounding before re-running the ruthless evaluation.

## 9. Verification Strategy
- **Phase 1**: Execute a standalone `test_vectors.py` query after fixes to ensure `SentenceTransformerEmbeddingProvider` is loaded and returns high-score semantic matches.
- **Phase 2**: Use the 10 simple questions directly against `POST /api/v1/repos/{id}/ask` and assert that the `citations` list contains the ground truth files.
- **Phase 3**: Verify Graph retrieval with caller/callee questions on a test file.
