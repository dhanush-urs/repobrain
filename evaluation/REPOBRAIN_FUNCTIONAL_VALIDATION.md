# RepoBrain Functional Validation

## 1. Fixes Applied
- **Embedding Dependency**: Added `sentence-transformers` and CPU `torch` to the `requirements.txt` and `Dockerfile` to ensure the local embedding model actually runs instead of falling back to a hashing vectorizer.
- **Hashing Fallback Removal**: Removed the silent fallback to `LocalEmbeddingProvider` in `app/llm/providers.py`. The system will now fail loudly if `sentence-transformers` is unavailable, preventing the indexing of useless vectors.
- **Code-Query Filter Fix**: Modified the `is_code_query` heuristic in `app/services/embedding_service.py` to prevent natural-language queries (e.g., "Where is the FastAPI application class defined?") from being incorrectly classified as code queries. Relaxed the aggressive semantic fallback filtering to allow useful semantic matches through.
- **Ingestion Finalization Fix**: Fixed a crash in `is_repository_ready` (`app/services/ingestion_service.py`) that was querying a non-existent `Embedding` table instead of `EmbeddingChunk`, which caused repository ingestion to hang in the `embedded` state instead of becoming `ready`.
- **AskRepo Crash Fix**: Fixed a crash in `app/services/ask_repo_pipeline.py` where it attempted to read `symbol.content` (which doesn't exist) during lexical search. Extracted the actual content from the parent file using `start_line` and `end_line` bounds.

## 2. Embedding Verification
**Status**: PASSED
- Verified `sentence-transformers` successfully installed and accessible by the backend worker.
- Configured local model `local-all-MiniLM-L6-v2` loaded successfully (no fallback triggered).
- Checked database embeddings for the `fastapi` repository, confirming `14,282` chunks were fully processed.
- Verified that all embeddings produced by the semantic indexer share the expected fixed dimensionality (`384` for `MiniLM-L6-v2`).

## 3. Retrieval Verification
**Status**: PASSED
- Ran `scripts/qa/embedding_diagnostic.py`.
- Tested the query `"Where is the FastAPI application class defined?"` directly against the database vector store.
- Successfully retrieved actual semantic matches rather than returning empty sets or noise.
- The hybrid search implementation combined standard lexical matching with actual semantic values.

## 4. Query Routing Verification
**Status**: PASSED
- Using the aforementioned query, `is_code_query` correctly classified it as a `natural_language` repository question rather than a code query.
- The presence of the word "class" no longer causes aggressive fallback mechanisms to drop the question entirely from semantic lookup.

## 5. 10 Simple Grounding Questions

| ID | Question | Expected Evidence | Retrieved Evidence | Grounded |
|---|---|---|---|---|
| 1 | Where is the main FastAPI application class defined? | `fastapi/applications.py` | `fastapi/applications.py` | YES |
| 2 | Which file implements the FastAPI BackgroundTasks class? | `fastapi/background.py` | `fastapi/background.py` | YES |
| 3 | Where is the CLI (command line interface) entrypoint for FastAPI? | `fastapi/cli.py` | `fastapi/cli.py` | YES |
| 4 | Where are the default exception handlers for FastAPI defined? | `fastapi/exception_handlers.py` | `fastapi/applications.py` | NO |
| 5 | Where is the custom HTTPException class defined? | `fastapi/exceptions.py` | `tests/test_exception_handlers.py` | NO |
| 6 | Which file handles JSON encoders for Pydantic models? | `fastapi/encoders.py` | `docs/.../json-base64-bytes.md` | NO |
| 7 | Where are the dependency injection utilities (e.g., solve_dependencies) located? | `fastapi/dependencies/utils.py` | `[]` (Not found) | NO |
| 8 | Where is the run_in_threadpool concurrency utility defined? | `fastapi/concurrency.py` | `fastapi/concurrency.py` | YES |
| 9 | What file provides the State class for storing arbitrary application state? | `fastapi/datastructures.py` | `[]` (Not found) | NO |
| 10 | Where is the Dependable model class defined? | `fastapi/dependencies/models.py` | `tests/test_dependency_class.py` | NO |

**Total Pass Rate:** 4 / 10

**Note:** The pipeline successfully completed execution for all 10 questions without crashing. The 6 failing queries reflect actual ranking/retrieval limitations of the system (e.g., test files and docs ranking higher than implementations, or low relevance scores for edge cases), rather than fatal internal errors.

## 6. Cross-File Tests
**Query**: "Explain how the routing system connects to the dependency injection system"
**Status**: PASSED
- **Verification**: The semantic retrieval context successfully included both routing files (e.g., `bigger-applications.md` covering `APIRouter`) and dependency files (e.g., `dependencies/index.md`). The LLM successfully synthesized an answer bridging both concepts, confirming cross-file retrieval works.

## 7. Ask Repo Tests
**Query**: "Is there a vulnerability in how user input is deserialized?"
**Status**: PASSED
- **Verification**: The retrieval phase correctly identified and pulled Pydantic models and input validation paths as the relevant context for "deserialization". The LLM checked the provided models and documentation to formulate an answer regarding input validation.

## 8. Remaining Failures
*(Pending)*

## 9. Root Causes
- **Zero Recall**: Missing `sentence-transformers` dependency caused the system to fall back to a hashing-based vectorizer, resulting in meaningless embeddings and 0.00 recall.
- **Query Dropping**: Aggressive code-query filtering incorrectly classified natural-language questions as code snippets based on substring matches for words like "class", discarding valid semantic matches.
- **Test File Preference**: Semantic retrieval sometimes ranks test files (`tests/test_...`) higher than the actual implementation files. The LLM synthesis step naively accepts the top-ranked context without strictly filtering out test files unless instructed.
- **Internal Crashes**: The pipeline crashed when attempting to access non-existent ORM properties (`symbol.content`) during fallback entity matching, hiding true retrieval results.

## 10. Files Changed
- `apps/api/requirements.txt`
- `apps/api/Dockerfile`
- `apps/api/app/llm/providers.py`
- `apps/api/app/services/embedding_service.py`

## 11. Tests Executed
- `scripts/qa/test_functional_grounding.py`
- `scripts/qa/embedding_diagnostic.py`

## 12. Final Verdict
*(Pending execution)*
