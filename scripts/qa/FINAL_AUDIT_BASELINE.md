# RepoBrain Final Audit: Baseline Documentation (Phase 0)

## 1. Current Architecture
RepoBrain is a repository intelligence platform consisting of:
- **Backend API**: FastAPI (Python)
- **Background Workers**: Celery (Python) for asynchronous ingestion
- **Database**: PostgreSQL (Relational metadata, File inventory, AST Symbols, Dependency Edges)
- **Vector Store**: Qdrant / pgvector (for semantic search via OpenAI/Ollama)
- **Graph Store**: Neo4j (for Dependency Graph, Impact Analysis, Blueprint)
- **Frontend**: Next.js (React, TypeScript)

## 2. Current Services
- `RepositoryService`: Manages repository lifecycle and cloning.
- `IngestionService`: Orchestrates AST parsing, semantic enrichment, graph generation, embeddings, and finalization.
- `AskRepoService` / `GuidedDemoService`: Handles LLM QA and Guided Demo execution.
- `GraphService` / `ImpactSimulator`: Powers graph traversal and impact blast radius calculation.
- `RepoClassifier` / `OverviewInsightsService`: Computes stack, languages, and architecture patterns.

## 3. Current Ingestion States
The pipeline flows linearly through a Celery chain:
`QUEUED` → `CLONING` → `PARSING` (AST) → `indexing_graph` (Semantic Enrichment) → `graph_generation` (Graph) → `embedding` (Embeddings) → `finalize_indexing` → `READY`.
*Note*: Block B recently linearized this to fix repositories getting stuck at `EMBEDDED`. `is_repository_ready()` is used for atomic transitions.

## 4. Current AskRepo Flow
- **Input**: User Question
- **Query Normalization**: Cleaned and vectorized.
- **Retrieval**: Combined lexical and semantic (vector) search against chunked embeddings. (Currently missing strict deterministic exact-match fallback for symbols).
- **LLM**: Context fed to Gemma 3:4B via Ollama.
- **Output**: Answer with citations.

## 5. Current Retrieval & LLM Flow
Uses standard Vector Similarity Search (top-K) over chunked files. The LLM synthesizes answers from these chunks. The `ClaimVerifier` (Block C) filters out completely hallucinated claims in the Guided Demo, but AskRepo still relies heavily on the LLM's internal knowledge if chunks are inadequate.

## 6. Current Evidence Flow
- `DependencyEdge` table tracks deterministic `source_file` -> `target_file` imports.
- `Symbol` table tracks AST-extracted classes and functions.
- The Overview page currently infers architecture via `OverviewInsightsService` and `RepoClassifier`, which generates classifications (e.g., "Backend Service") based on simple folder/package keywords. Evidence is collected but currently decoupled from the final struct (Pending Block D).

## 7. Current Graph Flow
Neo4j / NetworkX computes inbound/outbound dependencies. The `ImpactSimulator` performs a reverse-BFS to calculate how many modules depend on a target file.

## 8. Current Frontend Routes
- `/repos/[repoId]` (Overview)
- `/repos/[repoId]/graph` (Architecture Graph)
- `/repos/[repoId]/agents` (Specialized Agents)
- `/repos/[repoId]/impact` (Impact Analysis)
- `/repos/[repoId]/ask` (Ask Repo / Chat)
- `/repos/[repoId]/blueprint` (Architecture Blueprint)
- `/repos/[repoId]/guided-demo` (Guided Demo)
- `/repos/[repoId]/files` (File Explorer)
- `/repos/[repoId]/search` (Global Search)

## 9. Current Known Issues (Targeted by upcoming blocks)
- **Overview Intelligence (Block D)**: Displays inferred info as fact, fails to categorize multi-layer systems (e.g., `unLearn` is just "Backend Service"), UI maps `embedded` state incorrectly.
- **Agents (Block D/E)**: Agent Critic blindly marks findings "VERIFIED" without requiring direct logical connection to source lines.
- **Blueprint (Block E)**: Hallucinates components (e.g., invents Vector Databases or CI/CD pipelines) not present in the repository.
- **File Accounting**: UI shows parsed/excluded files but does not provide reasons or distinguish failed files accurately.

## 10. Current Test Suites
- Standard Pytest suite for FastAPI backend endpoints.
- Integration tests for Celery workers.
- Regression scripts in `scripts/qa/` (`impact_consistency.py`, `reconcile_repository_status.py`, etc.).
- Playwright E2E tests for Frontend UI flows.
