# RepoBrain Complete Data Flow Documentation

**Generated from codebase audit - describes ACTUAL data flows.**

---

## 1. Repository Ingestion Lifecycle

### 1.1 Complete Flow: GitHub URL → READY

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        REPOSITORY INGESTION LIFECYCLE                        │
└─────────────────────────────────────────────────────────────────────────────┘

GitHub URL (e.g., https://github.com/tiangolo/fastapi.git)
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 1. REPOSITORY CREATION (POST /api/v1/repos)                                 │
│    - RepositoryService.create_repository()                                  │
│    - Creates Repository record: status="connected"                          │
│    - Creates RepoJob: job_type="index_repository", status="queued"         │
│    - Dispatches Celery chain: index_repository                              │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 2. CELERY CHAIN EXECUTION (apps/api/app/workers/tasks_ingest.py)           │
│    Chain: clone_and_scan → ast_discovery_and_parse → semantic_enrichment   │
│           → graph_generation → embed_generation → finalize_indexing        │
│                                                                             │
│    Each stage:                                                              │
│    - Acquires PostgreSQL advisory lock (prevents concurrent runs)          │
│    - Creates/updates RepositoryPipelineRun record                          │
│    - Commits checkpoints to DB                                              │
│    - Releases lock on completion/failure                                   │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 1: clone_and_scan (stage_clone_and_scan)                             │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ IngestionService.clone_and_snapshot()                              │  │
│    │   - git clone --depth=1 --single-branch --branch=<branch>         │  │
│    │   - Creates RepoSnapshot (local_path, commit_sha, branch)         │  │
│    │   - Updates Repository.local_path, default_branch                  │  │
│    │   - status: "cloning" → "classifying"                             │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ IngestionService.detect_repo_metadata()                            │  │
│    │   - detect_languages() → primary_language, language_counts        │  │
│    │   - detect_frameworks() → frameworks from manifests + config     │  │
│    │   - Sets repo_tier (small/medium/large/huge) by file count        │  │
│    │   - Updates Repository: primary_language, detected_frameworks     │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 2: ast_discovery_and_parse (stage_ast_discovery_and_parse)          │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ IngestionService.iter_ingest_file_inventory() (GENERATOR)         │  │
│    │   - iter_repo_files() → yields Path objects                       │  │
│    │   - Respects .gitignore, excludes:                                │  │
│    │     * vendor/, node_modules/, .git/, __pycache__/                 │  │
│    │     * dist/, build/, .next/, target/, *.min.js, *.map             │  │
│    │     * Binary files (is_probably_text_file)                        │  │
│    │   - classify_file() → file_kind: source/test/config/build/        │  │
│    │       doc/markup/style/data/unknown/vendor/generated/asset        │  │
│    │   - detect_file_language() by extension                           │  │
│    │   - safe_read_text() + count_lines()                              │  │
│    │   - parse_status: "content_extracted" / "discovered" / "metadata_only" │  │
│    │   - framework_hints injection (config files)                      │  │
│    │   - Batch insert File records (500/batch, atomic swap)            │  │
│    │   - Yields file batches to caller                                 │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ SemanticService.parse_files_batch() (ThreadPoolExecutor, 8 workers)│  │
│    │   - For each file:                                                 │  │
│    │     * Select parser by language                                   │  │
│    │     * PythonParser (AST): functions, classes, imports, calls      │  │
│    │     * JavaScriptParser (REGEX): classes, functions, imports       │  │
│    │     * JavaParser (PLACEHOLDER)                                    │  │
│    │     * Extract: symbols, dependencies, imports_list                │  │
│    │     * Insert Symbol + DependencyEdge records                      │  │
│    │     * Update File.parse_status = "parsed"                         │  │
│    │   - Indexing tier logic:                                          │  │
│    │     * deep (default) → sampled (>15k files) → lightweight (>30k) │  │
│    │   - Updates Repository.total_symbols                               │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
│    Status: "indexing"                                                      │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 3: semantic_enrichment (stage_semantic_enrichment)                  │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ SemanticService.enrich_repository()                               │  │
│    │   - Fetches README, package.json, pyproject.toml                  │  │
│    │   - LLM summary (3 paragraphs: purpose, tech stack, entrypoints)  │  │
│    │   - Updates Repository.summary                                     │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ RepoIntelligenceService.build_repo_intelligence()                 │  │
│    │   - Architecture detection (folder hierarchy + imports)           │  │
│    │   - Domain extraction (symbol clustering)                         │  │
│    │   - Service detection (class suffixes + graph centrality)         │  │
│    │   - Workflow extraction (entrypoint tracing)                      │  │
│    │   - Stores in RepoIntelligence table                              │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
│    Status: "parsing" → "indexing_graph"                                    │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 4: graph_generation (stage_graph_generation)                        │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ SemanticService.finalize_parsing()                                │  │
│    │   - GraphService.resolve_repository_dependencies()               │  │
│    │     * Builds path_index (exact, dot-notation, basename, index)   │  │
│    │     * Resolves import/from_import/call edges to target_file_id   │  │
│    │     * Deduplicates resolved edges                                │  │
│    │   - enrich_repository_edges()                                    │  │
│    │     * Route→Service, Service→Model, UsesSymbol, InferredAPI    │  │
│    │   - compute_inferred_edges() (when density < 0.15)             │  │
│    │     * imports_list scan                                         │  │
│    │     * Content import scan                                       │  │
│    │     * Naming heuristics (route→service→repo→model)             │  │
│    │     * Constructor instantiation (new ClassName)                │  │
│    │   - Archetype-aware edge enrichment                             │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
│    Status: "indexing_graph"                                                │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 5: embed_generation (stage_embed_generation) — SKIPPED if >50k files │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ EmbeddingService.embed_repository()                               │  │
│    │   - Gets files with parse_status IN ("parsed", "content_extracted")│  │
│    │   - Priority sort: root files, configs, entrypoints first        │  │
│    │   - Chunker.chunk_file() → symbol-aware chunks (80 lines, 10 overlap)│ │
│    │   - EmbeddingProvider.embed_batch() (sentence-transformers/Gemini)│  │
│    │   - LocalEmbeddingEngine.serialize() → pgvector storage          │  │
│    │   - Batch commit every 100 chunks                                 │  │
│    │   - ThreadPoolExecutor (8 workers) for file processing           │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
│    Status: "embedding"                                                     │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 6: finalize_indexing (stage_finalize_indexing)                      │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ IngestionService.is_repository_ready()                            │  │
│    │   - files > 0                                                     │  │
│    │   - symbols > 0 (for parseable languages: Python, JS, TS, Java)  │  │
│    │   - embeddings > 0 (if files ≤ 50k)                              │  │
│    │   - Returns boolean                                               │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
│    ┌─────────────────────────────────────────────────────────────────────┐  │
│    │ IF ready:                                                         │  │
│    │   - Repository.status = "ready"                                   │  │
│    │   - Repository.ready_at = utc_now()                               │  │
│    │   - Job.status = "completed"                                      │  │
│    │   - RepoBrainService.build_brain() (NON-FATAL)                   │  │
│    │     * Generates: repository_summary, architecture_summary,        │  │
│    │       api_summary, database_summary, workflow_summary,           │  │
│    │       domain_summary, security_summary, deployment_summary       │  │
│    │     * Stores in intelligence_brain_summaries table               │  │
│    │ ELSE:                                                             │  │
│    │   - Repository.status = "failed"                                 │  │
│    │   - failure_reason = "Missing required ingestion artifacts"     │  │
│    └─────────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
                    READY (or FAILED with reason)
```

### 1.2 State Machine (Actual Implementation)

```
                    ┌─────────────────────────────────────────────────────────┐
                    │              REPOSITORY STATE MACHINE                    │
                    └─────────────────────────────────────────────────────────┘

CREATED
   │
   ▼
CLONING ─────────────────────┐
   │                          │
   ▼                          ▼
CLASSIFYING          CLONE_FAILED ──► RETRYING (max 3, exp backoff)
   │                          │              │
   ▼                          │              ▼
INDEXING ────────────────────┤         FAILED (terminal)
   │                          │
   ▼                          ▼
PARSING              CLASSIFY_FAILED ──► RETRYING
   │
   ▼
EMBEDDING ────────────────┐
   │                      │
   ▼                      ▼
FINALIZING         PARSE_FAILED ──► RETRYING
   │                      │
   ▼                      ▼
READY ◄───────────── EMBED_FAILED ──► RETRYING
   │
   │ (if is_repository_ready() returns False)
   ▼
FAILED (with failure_reason)
```

**Failure Handling:**
- Each stage: try/except → log error → set status=failed → commit → IndexingHealer.handle_failure()
- Healer: schedules retry with backoff, updates status="retrying", increments retry_count
- Watchdog (tasks_watchdog.py): Detects stuck (>2h in non-terminal) and zombie (ready but files=0) repos

---

## 2. Ask Repo Flow (Actual Implementation)

### 2.1 Current Pipeline (`ask_repo_pipeline.py`)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        ASK REPO PIPELINE (v1)                                │
└─────────────────────────────────────────────────────────────────────────────┘

User Question
     │
     ▼
POST /api/v1/repos/{repo_id}/ask (search.py)
     │
     ▼
Capability Check:
  - Repo not in ACTIVE_STATUSES (indexing, parsing, embedding, etc.)
  - Chunk count > 0 OR file count > 0
     │
     ▼
AskRepoPipeline.ask(repo_id, query, history, top_k=12)
     │
     ├──────────────────────────────────────────────────────────────────────┤
     │ 1. _resolve_conversation(query, history)                            │
     │    - If history exists: LLM rewrites follow-up to self-contained    │
     │    - System prompt: "replace pronouns with explicit subject"       │
     │    - Returns rewritten query OR original if LLM fails              │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ 2. _query_understanding(query)  [KEYWORD-BASED, NO LLM]           │
     │    - Intent map: REPOSITORY_OVERVIEW, ARCHITECTURE, SECURITY,      │
     │      DATABASE, FRAMEWORK, API, DEPLOYMENT, DATA_FLOW              │
     │    - Entity extraction: files (with .), symbols (PascalCase/_ )   │
     │    - Returns: {"intents": [...], "entities": {files: [], symbols: []}} │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ 3. _retrieve_all_sources(repo_id, query, intents, entities, top_k) │
     │    Evidence Pool = []                                                │
     │    ├─ Deterministic metadata (if REPOSITORY_OVERVIEW, ARCHITECTURE,│
     │    │  DATABASE, API, FRAMEWORK in intents)                         │
     │    │  - _get_deterministic_metadata()                              │
     │    │    * Documentation files (file_kind="documentation")         │
     │    │    * Config files (file_kind="config")                        │
     │    │    * MANIFEST FILES (package.json, requirements.txt, etc.)  │
     │    │    * Repository meta (name, language, frameworks)            │
     │    │    * OverviewInsights (languages, stack, architecture)       │
     │    │    * Metadata EmbeddingChunks (file_id=NULL)                │
     │    ├─ Exact file lexical search (entities.files)                  │
     │    ├─ Exact symbol lexical search (entities.symbols)              │
     │    │  - Expands graph: callers + callees via DependencyEdge      │
     │    ├─ Hybrid semantic search (embedding_service.hybrid_search)   │
     │    └──────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ 4. _rank_and_deduplicate(evidence)                                 │
     │    - Sort by: (tier ASC, score DESC)                               │
     │    - Tier priority: metadata=1, lexical=2, graph=3, vector=5      │
     │    - Deduplicate by file:content[:50]                              │
     │    - Keep top 25                                                   │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ 5. _build_context(ranked_evidence)                                 │
     │    - Groups: METADATA → SOURCE CODE → GRAPH RELATIONSHIPS          │
     │    - Formats with numbered citations [1], [2], ...                │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ 6. _synthesize(query, context)                                     │
     │    - get_chat_provider() → Ollama/Gemini/NVIDIA                   │
     │    - System prompt: "answer ONLY from evidence, JSON output"      │
     │    - User prompt: "Question: {query}\n\n{context}"                │
     │    - Expects JSON: {answer, limitations, claims[]}               │
     │    - Handles: LLM_BUSY, LLM_TIMEOUT, LLM_UNAVAILABLE, RATE_LIMITED│
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ 7. _verify_claims(answer, claims, evidence)  [WEAK - TOKEN OVERLAP]│
     │    - For each claim:                                               │
     │      * Check if cited file appears in evidence pool               │
     │      * If yes → VERIFIED (confidence 0.95/0.75)                  │
     │      * If no → UNKNOWN (confidence 0.1)                          │
     │    - Returns: (answer, verified_claims, cited_files)             │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ 8. _compute_confidence(citations, evidence, claims)               │
     │    - If claims: verified_ratio * 0.7 + evidence_score * 0.3       │
     │    - If citations only: citation_ratio * 0.5 + evidence_score * 0.5│
     │    - If neither: evidence_score * 0.3                             │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
Response: {
  answer, claims[], confidence, confidence_label, mode,
  sources[], citations[], evidence[], debug{}
}
```

### 2.2 Ask Repo V2 (`ask_repo_v2.py` - Graph-RAG Fusion)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    ASK REPO V2 — GRAPH-RAG FUSION                           │
└─────────────────────────────────────────────────────────────────────────────┘

Question + file_scope (optional) + use_graph (default: true)
     │
     ▼
Query Classification (Intent Router):
  ┌─────────────────────────────────────────────────────────────────────────┐
  │ STRUCTURAL QUERIES     → GRAPH RETRIEVAL                              │
  │   - "endpoints", "APIs", "routes", "controllers"                     │
  │   - "flow", "how does X work", "request flow"                        │
  │   - "dependencies", "depends on", "imports", "calls"                │
  │   - "where is", "find", "locate"                                     │
  └─────────────────────────────────────────────────────────────────────────┘
  ┌─────────────────────────────────────────────────────────────────────────┐
  │ SEMANTIC QUERIES       → RAG RETRIEVAL                                │
  │   - "what", "why", "explain", "describe"                             │
  │   - "how to", "best practice"                                        │
  └─────────────────────────────────────────────────────────────────────────┘
  ┌─────────────────────────────────────────────────────────────────────────┐
  │ LOCATION QUERIES       → HYBRID (Graph + RAG)                         │
  │   - "where is X implemented", "show me X"                            │
  └─────────────────────────────────────────────────────────────────────────┘

Retrieval by Intent:
  ┌─────────────────────────────────────────────────────────────────────────┐
  │ GRAPH RETRIEVAL                                                        │
  │   - Symbol graph traversal (callers, callees, dependencies)           │
  │   - API graph (route → handler → service → repository → DB)          │
  │   - Dependency graph (file-to-file, symbol-to-symbol)                │
  │   - Workflow graph (entrypoint → steps → exit)                       │
  └─────────────────────────────────────────────────────────────────────────┘
  ┌─────────────────────────────────────────────────────────────────────────┐
  │ RAG RETRIEVAL                                                          │
  │   - embedding_service.hybrid_search() (lexical + semantic + rerank)  │
  │   - Top-K chunks with snippets                                       │
  └─────────────────────────────────────────────────────────────────────────┘

Evidence Fusion:
  - Graph evidence: structured (symbol, file, line, relationship)
  - RAG evidence: chunks with scores
  - Deduplication + ranking
  - Context building with citations

LLM Synthesis:
  - Same as v1 but with graph-aware context
  - Structured output with sources + citations

Response:
{
  answer, confidence, confidence_label,
  mode: "graph" | "rag" | "hybrid" | "grounded" | "not_found",
  sources: [{path, score}],
  citations: [...],
  debug: {intent, retrieval_mode, retrieved_chunks, grounded_chunks, top_files}
}
```

### 2.3 Multi-Agent Ask Repo (`ask_agents.py`)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    MULTI-AGENT ASK REPO (4 Agents)                          │
└─────────────────────────────────────────────────────────────────────────────┘

Question + optional file_id
     │
     ▼
AskAgentOrchestrator.run()
     │
     ├──────────────────────────────────────────────────────────────────────┤
     │ PARALLEL AGENT EXECUTION                                              │
     ├──────────────────────────────────────────────────────────────────────┤
     │                                                                       │
     │ ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐       │
     │ │  FLOW AGENT     │  │  CODE AGENT     │  │  RISK AGENT     │       │
     │ ├─────────────────┤  ├─────────────────┤  ├─────────────────┤       │
     │ │ - Workflows     │  │ - Symbol lookup │  │ - Hotspots      │       │
     │ │ - Entrypoints   │  │ - Call graph    │  │ - Coupling      │       │
     │ │ - API traces    │  │ - File analysis │  │ - Test coverage │       │
     │ │ - Execution     │  │ - Dependencies  │  │ - Complexity    │       │
     │ │   paths         │  │                 │  │                 │       │
     │ └────────┬────────┘  └────────┬────────┘  └────────┬────────┘       │
     │          │                   │                   │                │
     └──────────┼───────────────────┼───────────────────┼────────────────┘
                ▼                   ▼                   ▼
     ┌─────────────────────────────────────────────────────────────────────┐
     │ COORDINATOR AGENT                                                   │
     │   - Merges agent findings                                           │
     │   - Detects conflicts (debate)                                      │
     │   - Assigns confidence per finding                                  │
     │   - Produces final answer                                           │
     └─────────────────────────────────────────────────────────────────────┘
                │
                ▼
Output:
{
  answer: "merged answer",
  agent_insights: {
    flow: {...}, code: {...}, risk: {...}
  },
  debate_summary: [...],
  limitations: [...],
  sources: [...]
}
```

---

## 3. Blueprint Flow (Actual Implementation)

### 3.1 10-Agent Pipeline (`blueprint_service.py`)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    BLUEPRINT 10-AGENT PIPELINE                              │
└─────────────────────────────────────────────────────────────────────────────┘

Repository Evidence (files, symbols, graph, manifests, brain)
     │
     ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ SEQUENTIAL AGENT EXECUTION (each builds on previous)                        │
└─────────────────────────────────────────────────────────────────────────────┘
     │
     ├─► 1. RepositoryClassifierAgent
     │     - Detects TRUE system type from evidence
     │     - NOT folder-name based
     │     - Types: cli_tool, backend_api, fullstack_web, frontend_app,
     │       library, mobile_app, desktop_gui, java_desktop_gui,
     │       ml_pipeline, data_platform, workflow_platform, BaaS, etc.
     │     - Evidence: entrypoints, package.json main/bin, folder structure
     │
     ├─► 2. TechStackIntelligenceAgent
     │     - Zero-hallucination tech detection
     │     - Sources: manifests, imports, config, Docker, CI
     │     - Categories: Backend, Frontend, Database, Infra, AI/ML, Testing
     │     - Confidence per technology
     │
     ├─► 3. ArchitectureDiscoveryAgent
     │     - Real patterns: Clean, Hexagonal, DDD, Microservices, Monolith
     │     - Layer structure from folder hierarchy + imports
     │     - Component diagram from graph centrality
     │
     ├─► 4. DomainIntelligenceAgent
     │     - Business domains from symbol clustering + naming
     │     - Domain boundaries from folder structure
     │
     ├─► 5. ServiceIntelligenceAgent
     │     - Actual service classes (suffixes: Service, Manager, Handler...)
     │     - Graph centrality for service identification
     │
     ├─► 6. WorkflowIntelligenceAgent
     │     - Real workflows from route→service→DB traces
     │     - Step types: entry, processing, database, queue, external, exit
     │
     ├─► 7. DatabaseIntelligenceAgent
     │     - Deep DB analysis: ORM models, migrations, raw SQL
     │     - Tables, relationships, indexes
     │
     ├─► 8. APIIntelligenceAgent
     │     - Enriched APIs: auth, service, tables, middleware
     │     - Framework-specific extraction
     │
     ├─► 9. SecurityAnalysisAgent
     │     - Auth, middleware, crypto, secrets, headers
     │
     ├─► 10. BlueprintCriticAgent
     │     - Validates ALL findings
     │     - Removes hallucinations
     │     - Assigns provenance: VERIFIED / INFERRED / UNKNOWN
     │
     ▼
Output: Blueprint with provenance on EVERY field
```

### 3.2 Blueprint Output Structure

```json
{
  "system_type": "backend_api",
  "system_type_provenance": "VERIFIED",
  "system_type_evidence": ["entrypoint: src/main.py", "package.json main=src/main.py"],
  
  "architecture": "clean_architecture",
  "architecture_provenance": "INFERRED",
  "architecture_evidence": ["layers: domain, application, infrastructure"],
  
  "technologies": {
    "Backend": [
      {"name": "FastAPI", "provenance": "VERIFIED", "evidence": ["requirements.txt: fastapi"]},
      {"name": "Pydantic", "provenance": "VERIFIED", "evidence": ["requirements.txt: pydantic"]}
    ],
    "Database": [
      {"name": "PostgreSQL", "provenance": "VERIFIED", "evidence": ["alembic.ini", "models.py"]}
    ]
  },
  
  "apis": [
    {"method": "POST", "path": "/login", "handler": "auth_controller.login", "provenance": "VERIFIED"}
  ],
  
  "database": {
    "type": "PostgreSQL",
    "tables": [
      {"name": "users", "provenance": "VERIFIED", "evidence": ["models/user.py"]}
    ]
  },
  
  "environment_variables": [
    {"name": "DATABASE_URL", "source": "config/settings.py", "required": true, "provenance": "VERIFIED"}
  ]
}
```

---

## 4. Impact Analysis Flow

### 4.1 Graph-Backed Impact (`impact_simulator.py`)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    IMPACT ANALYSIS FLOW                                     │
└─────────────────────────────────────────────────────────────────────────────┘

Target: {type: "file"|"function"|"api", value: "path/to/file.py"}
     │
     ▼
1. RESOLVE TARGET TO GRAPH NODES
   - file → File record → DependencyEdge.source_file_id
   - function → Symbol record → DependencyEdge (source_ref/target_ref)
   - api → route pattern → Symbol + File
     │
     ▼
2. REVERSE BFS TRAVERSAL (DependencyEdge)
   - Edge types: CALLS, IMPORTS, DEPENDS_ON, route_to_service, service_to_model
   - Max depth: 3 hops
   - Tracks: dependency_depth, edge_types
     │
     ▼
3. FOR EACH AFFECTED NODE, BUILD RELATIONSHIP PATH
   Target → calls Helper → imports Service → accesses Table
     │
     ▼
4. CLASSIFY IMPACT
   - DIRECT (1 hop): immediate callers/importers
   - TRANSITIVE (2+ hops): indirect dependents
   - HIGH/MEDIUM/LOW by: risk_score, dependency_depth, api_exposure
     │
     ▼
5. ENRICH WITH CONTEXT
   - Affected APIs (from API graph)
   - Affected Workflows (from workflow graph)
   - Hotspots (risk scores)
   - Test coverage proxy
     │
     ▼
Output:
{
  "target": {...},
  "direct_dependents": [
    {"file": "AuthController.java", "path": "AuthController → calls UserService.login", "depth": 1}
  ],
  "transitive_dependents": [...],
  "affected_apis": ["/login", "/refresh"],
  "affected_workflows": ["auth_flow"],
  "relationship_paths": [
    ["UserService.login", "AuthController.handleLogin", "/login"]
  ],
  "risk_increase": 15,
  "confidence": 0.72
}
```

---

## 5. Graph & Flow Data Flows

### 5.1 Dependency Graph Resolution

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    DEPENDENCY GRAPH RESOLUTION                              │
└─────────────────────────────────────────────────────────────────────────────┘

Input: Unresolved DependencyEdge (source_file_id, target_ref, edge_type)
     │
     ▼
GraphService.resolve_repository_dependencies()
     │
     ├──────────────────────────────────────────────────────────────────────┤
     │ BUILD INDEXES                                                         │
     ├──────────────────────────────────────────────────────────────────────┤
     │ 1. Path Index (from all Files):                                       │
     │    - exact: "app/utils.py" → file_id                                 │
     │    - dot: "app.utils" → file_id                                      │
     │    - basename: "utils" → file_id (low confidence)                   │
     │    - index: "app/utils/index.ts" → "app/utils"                      │
     │    - partial: "api.v1.routes.auth" → multiple candidates            │
     │    - Prefer shorter path (more central)                             │
     │                                                                       │
     │ 2. Symbol Index: symbol_name_lower → [(file_id, file_path)]        │
     │                                                                       │
     │ 3. Import Map: source_file_id → set(resolved_target_file_ids)      │
     │    (built from resolved import/from_import edges)                  │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ PASS 1: RESOLVE IMPORT/FROM_IMPORT/REQUIRE EDGES                     │
     │    _resolve_import_ref(target_ref, source_ref, path_index, source_path)│
     │    Strategies (in order):                                            │
     │    1. source_ref (for from_import) — most reliable                  │
     │    2. target_ref direct                                              │
     │    3. Strip last component (fastapi.FastAPI → fastapi)              │
     │    4. Relative path normalization (./utils → utils)                 │
     │    5. Path aliases (@/, ~/, $)                                      │
     │    6. Dot → path conversion (app.utils → app/utils)                │
     │    Result: target_file_id OR None (never guess)                     │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ PASS 2: RESOLVE CALL EDGES                                           │
     │    _resolve_call_ref(target_ref, source_file_id, symbol_index,      │
     │                      path_index, import_map)                        │
     │    Strategies:                                                       │
     │    1. Symbol index lookup (exact name match)                        │
     │    2. If multiple: prefer files in import_map                       │
     │    3. If still multiple (≤3): prefer shorter path                  │
     │    4. Skip: stdlib names, common builtins                          │
     │    Result: target_file_id OR None                                   │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ DEDUPLICATION                                                        │
     │    Group by (source_file_id, target_file_id, edge_type)             │
     │    Keep first, delete rest                                           │
     └──────────────────────────────────────────────────────────────────────┘
     │
     ▼
     ├──────────────────────────────────────────────────────────────────────┤
     │ EDGE ENRICHMENT (enrich_repository_edges)                           │
     │    - route_to_service: route file → service file                    │
     │    - service_to_model: service file → model file                   │
     │    - uses_symbol: file → symbol (from symbol table)               │
     │    - inferred_api: route decorators → API endpoints               │
     │    - Archetype-specific edges (Java GUI, CLI, etc.)              │
     └──────────────────────────────────────────────────────────────────────┘
```

### 5.2 Inferred Edges (Sparse Graph Fallback)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    INFERRED EDGE COMPUTATION                                │
└─────────────────────────────────────────────────────────────────────────────┘

Trigger: resolved_edge_density < 0.15 (edges/files)

Step 1: imports_list field (fast, pre-stored during parsing)
  - File.imports_list → _infer_edges_from_imports_list()
  - Resolves via path_index

Step 2: Content scan (for files without imports_list)
  - _extract_import_targets() with generic patterns:
    * Python: from X import Y, import X
    * JS/TS: import ... from 'X', require('X')
    * Java: import X.Y.Z
    * Go: import "X"
    * Ruby: require 'X'
  - _resolve_import_ref() each target
  - Filters: stdlib prefixes, JVM packages, URLs

Step 3: Constructor instantiation (new ClassName)
  - _extract_constructor_targets()
  - Filters: JVM stdlib classes, ALL_CAPS constants

Step 4: Naming heuristics (architectural patterns)
  - _classify_and_stem(): route/controller/handler → "route"
    service/manager/usecase → "service"
    repo/dao/store → "repository"
    model/entity/schema → "model"
    test/spec → "test"
  - _DOWNSTREAM mapping: route→service, service→repo/model, test→all
  - Connect by entity_stem (user_route → user_service → user_repo)
  - Marks: edge_type="inferred_naming"

Cap: 500 inferred edges max
Returns: List[(source_file_id, target_file_id, "inferred"|"inferred_naming")]
```

---

## 6. Embedding & Retrieval Flow

### 6.1 Embedding Generation

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    EMBEDDING GENERATION                                     │
└─────────────────────────────────────────────────────────────────────────────┘

Files to embed: parse_status IN ("parsed", "content_extracted")
     │
     ▼
Priority sort:
  0: Root files, configs, entrypoints (package.json, main.py, app.py)
  5: Normal source files
  10: /docs/, /tests/, /examples/, /vendor/, /dist/
Cap: 5000 files max

Chunker.chunk_file():
  - Symbol-aware chunking (functions, classes as units)
  - Fallback: 80 lines, 10 overlap
  - Returns: chunks with content, symbol_name, start_line, end_line, chunk_type

EmbeddingProvider.embed_batch():
  - sentence-transformers (all-MiniLM-L6-v2) OR Gemini
  - Vector dimension: 384 (MiniLM) or 768 (Gemini)

Storage:
  EmbeddingChunk(
    repository_id, file_id, chunk_type, content,
    symbol_name, start_line, end_line,
    embedding_model, embedding_vector (pgvector)
  )
```

### 6.2 Hybrid Search (`embedding_service.py`)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    HYBRID SEARCH PIPELINE                                   │
└─────────────────────────────────────────────────────────────────────────────┘

Query: "How does authentication work?"
     │
     ▼
1. QUERY MODE DETECTION
   - Code query: contains ., /, _, (, ), {, }, =, >, <, or keywords
     (import, from, async, await, export, def, function, var, let, const)
   - Natural language: otherwise

2. EXACT SUBSTRING + TOKEN SEARCH (HIGHEST PRIORITY)
   - File.content ILIKE '%query%'
   - Token regex: \bquery\b (word boundaries)
   - Score: 1.0 (token) / 0.85 (substring)
   - Case-sensitive boost: +0.05

3. SEMANTIC SEARCH (if not lexical_only mode)
   - embedding_service.semantic_search()
   - Cosine similarity with query vector
   - Filters: noise patterns (lockfiles, vendor, dist, .min.js)

4. PATH MATCHES (if not file-scoped)
   - File.path ILIKE '%query%'
   - Score: 0.98 (exact suffix) / 0.9 (partial)

5. MERGE & DEDUPLICATE
   - Priority: Exact/Token > Path > Semantic
   - Dedupe by chunk_id + file:line
   - Identity token filtering for semantic fallback

6. POST-MERGE FILTERING
   - Drop low-relevance CODE_WINDOW if high-confidence matches exist
   - Drop semantic < 0.2

7. CROSS-ENCODER RERANKING (always)
   - BM25 (token frequency)
   - Cross-encoder signals:
     * Token overlap ratio
     * Exact phrase bonus (+0.3)
     * Symbol definition bonus (+0.4)
     * Position bonus (+0.1 if in first 20%)
   - Combined: original*0.4 + BM25*0.3 + CE*0.3

8. RETURN TOP-K (default 8)
```

---

## 7. Intelligence Generation Flow

### 7.1 Repository Brain (`repo_brain_service.py`)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    REPOSITORY BRAIN GENERATION                              │
└─────────────────────────────────────────────────────────────────────────────┘

Trigger: After successful indexing (non-fatal in finalize_indexing)
     │
     ▼
RepoBrainService.build_brain(repository_id)
     │
     ├─► Repository Summary
     │    - Name, description, primary language, file counts
     │    - Entry points (main, CLI, web)
     │    - Sources: folder hierarchy, symbols, imports, README
     │
     ├─► Architecture Summary
     │    - Patterns: Clean, Hexagonal, DDD, Microservices
     │    - Layer structure: presentation, application, domain, infrastructure
     │    - Key components from graph centrality
     │    - Data flow from workflow extraction
     │
     ├─► API Summary
     │    - Endpoints by framework (FastAPI, Express, Spring)
     │    - Categories: auth, CRUD, admin, webhooks
     │    - Auth types, base paths
     │
     ├─► Database Summary
     │    - Type: PostgreSQL, MongoDB, etc.
     │    - Tables from ORM models + migrations
     │    - Relationships from foreign keys
     │
     ├─► Workflow Summary
     │    - Request lifecycles, auth flows, payment flows
     │    - Async patterns: Celery, RabbitMQ, Redis queues
     │    - Event-driven: emit → publish → subscribe
     │
     ├─► Domain Summary
     │    - Business domains from symbol clustering
     │    - Domain boundaries (folder + namespace)
     │
     ├─► Security Summary
     │    - Auth: JWT, OAuth, session, API keys
     │    - Middleware: CORS, rate limit, CSRF
     │    - Encryption: TLS, password hashing
     │
     ├─► Deployment Summary
     │    - Docker, Kubernetes, serverless, PaaS
     │    - CI/CD: GitHub Actions, GitLab CI, Jenkins
     │    - Monitoring: Prometheus, Datadog, Sentry
     │
     ▼
Storage: intelligence_brain_summaries table (JSON per summary_type)
```

### 7.2 Canonical Analysis Snapshot (`universal_analysis_service.py`)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    UNIVERSAL ANALYSIS SNAPSHOT                              │
└─────────────────────────────────────────────────────────────────────────────┘

GET /api/v1/repos/{id}/analysis-snapshot
     │
     ▼
Single source of truth for ALL product surfaces
     │
     ├─► Archetypes (multi-label + confidence + evidence)
     ├─► Multi-language analysis (primary + secondary)
     ├─► Entrypoints (archetype-aware + confidence)
     ├─► File roles (archetype-aware classification)
     ├─► 3-layer graph intelligence:
     │    1. File-level (imports, calls)
     │    2. Symbol-level (definitions, references)
     │    3. Architectural (route→service→model)
     ├─► Execution flow strategy
     ├─► Quality metrics + limitations
     │
     ▼
Used by: Overview, Ask Repo, Knowledge Graph, Execution Map, PR Impact, Search, Files
```

---

## 8. Data Source Provenance (Source of Truth)

| Information | Canonical Source | Fallback | Confidence |
|-------------|------------------|----------|------------|
| Repository files | `files` table (content_extracted) | — | 1.0 |
| File metadata | `files` table | — | 1.0 |
| Symbols | `symbols` table (AST) | — | 0.95 |
| Relationships | `dependency_edges` (resolved) | Inferred edges | 0.9 / 0.5 |
| Technologies | Manifest files (package.json, etc.) | Imports + config | 0.95 / 0.85 |
| Frameworks | Manifest + config files | Import patterns | 0.9 / 0.8 |
| APIs | Route decorators (AST) | Symbol names | 0.9 / 0.6 |
| Database schema | ORM models + migrations | Config + raw SQL | 0.9 / 0.7 |
| Entrypoints | Archetype-aware detection | Main files | 0.85 / 0.6 |
| Workflows | Graph traversal from entrypoints | Naming patterns | 0.8 / 0.5 |
| Environment vars | Config files + code access (.env.example) | — | 0.8 |
| Embeddings | `embedding_chunks` table | — | 0.8 |

---

## 9. Cross-Repository Isolation

All queries scoped by `repository_id`:
- PostgreSQL: `WHERE repository_id = ?` on every table
- Neo4j: `WHERE repository_id = ?` on every query
- Redis: Keys prefixed with `repo:{repository_id}:`
- Embeddings: `EmbeddingChunk.repository_id` filter
- Pipeline: `PipelineRun.repository_id` isolation

---

*This document reflects ACTUAL data flows from codebase audit.*