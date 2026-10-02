# RepoBrain Actual Architecture Documentation

**Generated from codebase audit - describes ACTUAL implementation, not imagined architecture.**

---

## 1. System Overview

RepoBrain is a repository intelligence platform with:
- **Frontend**: Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS
- **Backend**: FastAPI, SQLAlchemy 2.0, Pydantic 2, Python 3.11
- **Database**: PostgreSQL 16 + pgvector (metadata, embeddings, symbols, graph)
- **Graph DB**: Neo4j 5.x (code relationships, workflows)
- **Cache/Queue**: Redis 7 (Celery broker, result backend, caching)
- **Async Processing**: Celery 5.4 (6-stage ingestion pipeline)
- **LLM Providers**: Ollama (local), Google Gemini, NVIDIA NIM
- **Embeddings**: sentence-transformers (local), Gemini (cloud)

---

## 2. Frontend Architecture

### 2.1 Structure
```
apps/web/
├── app/
│   ├── page.tsx                    # Dashboard (repo list)
│   ├── repos/
│   │   ├── page.tsx                # Repository list
│   │   └── [repoId]/
│   │       ├── page.tsx            # Overview (dynamic)
│   │       ├── layout.tsx          # Repo shell + nav
│   │       ├── ask/                # Ask Repo chat
│   │       ├── blueprint/          # Blueprint page
│   │       ├── files/              # File explorer
│   │       ├── graph/              # Knowledge graph
│   │       ├── flows/              # Execution flows
│   │       ├── impact/             # Impact analysis
│   │       ├── agents/             # Agent findings
│   │       ├── search/             # Search page
│   │       ├── hotspots/           # Risk hotspots
│   │       ├── chat/               # Legacy chat
│   │       ├── guided-demo/        # Guided demo
│   │       ├── onboarding/         # Onboarding
│   │       └── refresh-jobs/       # Refresh jobs
│   ├── globals.css
│   ├── layout.tsx
│   └── error.tsx
├── components/
│   ├── repo/                       # Repo-specific components
│   │   ├── AskRepoChat.tsx         # Main chat interface
│   │   ├── OverviewContent.tsx     # Overview with polling
│   │   ├── BlueprintClient.tsx     # Blueprint display
│   │   ├── GraphClient.tsx         # Graph visualization
│   │   ├── FlowCanvas.tsx          # Flow visualization
│   │   ├── ImpactLayout.tsx        # Impact analysis
│   │   ├── AgentsCommandCenter.tsx # Agents display
│   │   ├── FileFilters.tsx         # File filtering
│   │   ├── SearchForm.tsx          # Search input
│   │   └── ... (30+ components)
│   └── common/
│       └── ErrorBoundary.tsx
├── lib/
│   ├── api.ts                      # API client
│   └── types.ts                    # TypeScript types
└── hooks/                          # Custom React hooks
```

### 2.2 Key Frontend Patterns

**OverviewContent.tsx** - Server-rendered with client-side polling:
- SSR: Initial repo data + skeleton
- Client: 4s polling for status + insights
- Terminal states: `ready`, `failed`, `error`, `embedded`
- Slow poll (15s) for `retrying` state
- Auto-refresh on repo switch

**AskRepoChat.tsx** - Streaming chat with evidence:
- In-memory session store (per session_id)
- Suggestion chips for first message
- Evidence panel with mode/confidence badges
- LLM vs deterministic fallback detection
- Copy button, citation links to files

**Error Handling**: ErrorBoundary wraps major sections, but no global error boundary for API failures.

---

## 3. Backend Architecture

### 3.1 API Layer (`apps/api/app/api/v1/`)
```
repos.py              # Repository CRUD, pipeline state, intelligence endpoints
search.py             # Ask Repo (/ask, /ask-v2, /ask-stream, /ask-agents, /copilot)
intelligence.py       # Predictive intelligence (simulate, action-priority, risk-forecast)
agents.py             # Multi-agent endpoints
blueprint.py          # Blueprint generation
graph.py              # Graph visualization (nodes, edges, health)
flows.py              # Execution flows
files.py              # File listing, intelligence
health.py             # Health checks
jobs.py               # Job status
self_heal.py          # System health scoring
webhooks.py           # GitHub webhooks
```

### 3.2 Service Layer (`apps/api/app/services/`) - 46 Services

**Core Pipeline Services:**
| Service | Purpose |
|---------|---------|
| `ingestion_service.py` | Clone, file discovery, classification, framework hints |
| `semantic_service.py` | AST parsing (Python, JS/TS, Java), symbol extraction, dependencies |
| `pipeline_orchestrator.py` | Stage locking, checkpoints, PipelineRun persistence |
| `indexing_healer.py` | Watchdog for stuck/zombie repos, auto-retry |

**Intelligence Services:**
| Service | Purpose |
|---------|---------|
| `ask_repo_pipeline.py` | Main Ask Repo pipeline (query understanding → retrieval → LLM → verification) |
| `ask_repo_v2.py` | Graph-RAG fusion (structural→graph, semantic→RAG, location→hybrid) |
| `ask_agents.py` | 4-agent system (Flow, Code, Risk, Coordinator) + streaming |
| `blueprint_service.py` | 10-agent pipeline for reverse engineering |
| `impact_simulator.py` | Graph-backed change impact with relationship paths |
| `graph_service.py` | Dependency resolution, inferred edges, graph health |
| `flow_service.py` | Execution path tracing from entrypoints |
| `repo_brain_service.py` | Repository summaries (architecture, API, DB, security, etc.) |
| `repo_intelligence_service.py` | Orchestrates intelligence generation |
| `archetype_service.py` | Multi-label repo classification |
| `entrypoint_service.py` | Entrypoint detection per archetype |
| `file_role_service.py` | Semantic file role classification |
| `universal_analysis_service.py` | Canonical analysis snapshot |

**Support Services:**
| Service | Purpose |
|---------|---------|
| `embedding_service.py` | Hybrid search (lexical + semantic + rerank), chunking |
| `graph_rag_fusion.py` | Combines graph + RAG for structural queries |
| `graph_engine.py` | Neo4j graph operations |
| `semantic_service.py` | AST parsing, symbol extraction |
| `context_assistant.py` | Context-aware developer assistant |
| `auto_debug.py` | Root cause analysis |
| `copilot_service.py` | Interactive assistant with streaming |

### 3.3 Workers (`apps/api/app/workers/`)
```
celery_app.py         # Celery config, task dispatch
tasks_ingest.py       # 6-stage ingestion chain (clone→parse→semantic→graph→embed→finalize)
tasks_parse.py        # Semantic parsing tasks
tasks_embed.py        # Embedding generation
tasks_graph.py        # Graph building tasks
tasks_admin.py        # Admin tasks (flush queue, etc.)
tasks_watchdog.py     # Watchdog for stuck repos
```

**Ingestion Pipeline (Celery Chain):**
```
stage_clone_and_scan
    → stage_ast_discovery_and_parse
    → stage_semantic_enrichment
    → stage_graph_generation
    → stage_embed_generation
    → stage_finalize_indexing
```

Each stage:
- Acquires PostgreSQL advisory lock
- Creates/updates PipelineRun record
- Commits checkpoints
- Releases lock on completion/failure

### 3.4 Parsers (`apps/api/app/parsers/`)
| Parser | Language | Method |
|--------|----------|--------|
| `python_parser.py` | Python | AST (stdlib) |
| `javascript_parser.py` | JS/TS | **Regex** (needs tree-sitter) |
| `java_parser.py` | Java | Placeholder (needs JavaParser) |

**Missing parsers:** Go, Rust, C#, C++, Ruby, PHP

### 3.5 LLM Providers (`apps/api/app/llm/providers.py`)
| Provider | Class | Model Source |
|----------|-------|--------------|
| Ollama | `OllamaChatProvider` | Local (configurable via `OLLAMA_MODEL`) |
| Gemini | `GeminiChatProvider` | Google GenAI API |
| NVIDIA NIM | `NvidiaLlamaChatProvider` | NVIDIA API |

**Embedding Providers:**
| Provider | Class | Model |
|----------|-------|-------|
| sentence-transformers | `SentenceTransformerEmbeddingProvider` | `all-MiniLM-L6-v2` (default) |
| Gemini | `GeminiEmbeddingProvider` | `text-embedding-004` |
| Local fallback | `LocalEmbeddingProvider` | Hashing-based |

**Key Behavior:**
- Provider selection via `LLM_PROVIDER` env var
- Health check at startup (Ollama: `/api/tags`)
- Concurrency limit: 1 for Ollama (threading.Lock)
- Timeouts: 600s default, configurable
- Retry: 2 attempts with exponential backoff
- Errors surfaced: `LLM_BUSY`, `LLM_TIMEOUT`, `LLM_UNAVAILABLE`, `RATE_LIMITED`

---

## 4. Database Architecture

### 4.1 PostgreSQL Schema (pgvector enabled)

**Core Tables:**
```sql
repositories          # Repository metadata, status, intelligence
files                 # File inventory, content, parse_status, framework_hints
symbols               # AST symbols (functions, classes, etc.)
dependency_edges      # File-to-file and symbol-to-symbol relationships
embedding_chunks      # Vector embeddings with pgvector
repo_jobs             # Background job tracking
repo_snapshots        # Git clone metadata
branches              # Branch tracking
repository_pipeline_runs  # Pipeline stage checkpoints
repo_intelligence     # Generated intelligence (brain, workflows, etc.)
intelligence_symbol_nodes   # Symbol graph nodes (separate from symbols)
intelligence_symbol_edges   # Symbol graph edges
intelligence_workflows      # Extracted workflows
intelligence_brain_summaries # Repository brain summaries
intelligence_versions       # Intelligence versioning
agent_results         # Multi-agent findings
risk_metrics          # Hotspot scores
pr_analyses           # PR impact analyses
onboarding_documents  # Generated guides
chat_sessions/messages # Chat history
webhook_events        # GitHub webhooks
github_installations  # GitHub App installations
```

### 4.2 Neo4j Schema
- **Nodes**: Files, Symbols, Classes, Functions, APIs
- **Relationships**: CALLS, IMPORTS, EXTENDS, IMPLEMENTS, DEPENDS_ON, ROUTE_TO_SERVICE, SERVICE_TO_MODEL
- **Indexes**: On repository_id, symbol name, file path

### 4.3 Redis Usage
- Celery broker (DB 0)
- Celery results (DB 1)
- Caching (DB 2)
- Rate limiting
- Session storage (Ask Repo conversations)

---

## 5. Data Flows

### 5.1 Repository Ingestion Lifecycle
```
GitHub URL
    ↓
POST /api/v1/repos → create_repo (status: "connected")
    ↓
Job created (index_repository) → Celery chain dispatched
    ↓
STAGE 1: clone_and_scan
    - git clone (shallow, single branch)
    - detect_repo_metadata (languages, frameworks from manifests)
    - status: "cloning" → "classifying"
    ↓
STAGE 2: ast_discovery_and_parse (iter_ingest_file_inventory)
    - iter_repo_files (respects .gitignore, excludes vendor/generated)
    - classify_file (kind: source/test/config/build/doc/vendor/generated/asset)
    - detect_file_language
    - framework_hints injection (config files)
    - content_extracted → parse_status
    - Batch insert File records (500/batch)
    - SemanticService.parse_files_batch (ThreadPoolExecutor, 8 workers)
    - PythonParser (AST), JavaScriptParser (regex), JavaParser (placeholder)
    - Symbols + DependencyEdges inserted
    - Indexing tier: deep → sampled (15k+) → lightweight (30k+)
    - status: "indexing"
    ↓
STAGE 3: semantic_enrichment
    - enrich_repository (LLM summary from README + manifests)
    - build_repo_intelligence (architecture, domains, services)
    - status: "parsing" → "indexing_graph"
    ↓
STAGE 4: graph_generation
    - finalize_parsing (resolve dependencies, enrich edges)
    - compute_inferred_edges (imports_list, content scan, naming heuristics)
    - archetype-aware edge enrichment
    - status: "indexing_graph"
    ↓
STAGE 5: embed_generation (if files ≤ 50k)
    - EmbeddingService.embed_repository
    - Chunker (symbol-aware, 80 lines, 10 overlap)
    - sentence-transformers / Gemini embeddings
    - pgvector storage
    - status: "embedding"
    ↓
STAGE 6: finalize_indexing
    - is_repository_ready check (files > 0, symbols > 0 for parseable langs, embeddings > 0)
    - If ready: status="ready", build_repository_brain (non-fatal)
    - If not ready: status="failed" with failure_reason
    ↓
READY
```

**State Transitions:**
```
CREATED → CLONING → CLASSIFYING → INDEXING → PARSING → EMBEDDING → READY
                    ↓              ↓           ↓           ↓
               CLONE_FAIL     CLASSIFY_FAIL  PARSE_FAIL  EMBED_FAIL
                    ↓              ↓           ↓           ↓
               RETRYING (exponential backoff, max 3, logged reason)
                    ↓
                 FAILED (terminal)
```

### 5.2 Ask Repo Flow
```
User Question
    ↓
POST /api/v1/repos/{id}/ask
    ↓
AskRepoPipeline.ask()
    ↓
1. _resolve_conversation (LLM rewrites follow-up with context)
    ↓
2. _query_understanding (keyword-based intent + entity extraction)
    ↓
3. _retrieve_all_sources (multi-source retrieval)
    - Deterministic metadata (manifests, stack, brain)
    - Exact file/symbol lexical search
    - Hybrid semantic search (embedding_service.hybrid_search)
    ↓
4. _rank_and_deduplicate (tier-based: manifests=1, code=2, graph=3, semantic=5)
    ↓
5. _build_context (grouped by source type)
    ↓
6. _synthesize (LLM with strict JSON schema)
    ↓
7. _verify_claims (token overlap check - WEAK, needs replacement)
    ↓
8. _compute_confidence (verified claims ratio + evidence score)
    ↓
Response: answer, claims, citations, evidence, debug
```

### 5.3 Blueprint Flow
```
POST /api/v1/repos/{id}/blueprint
    ↓
BlueprintService.build_blueprint()
    ↓
10-Agent Pipeline:
1. RepositoryClassifierAgent     → system_type (cli_tool, backend_api, fullstack_web, etc.)
2. TechStackIntelligenceAgent    → tech stack from manifests + imports
3. ArchitectureDiscoveryAgent    → patterns from graph + folders
4. DomainIntelligenceAgent       → business domains from symbols
5. ServiceIntelligenceAgent      → service classes from graph
6. WorkflowIntelligenceAgent     → execution paths from flows
7. DatabaseIntelligenceAgent     → ORM models + migrations
8. APIIntelligenceAgent          → routes + handlers + auth + tables
9. SecurityAnalysisAgent         → auth, middleware, crypto
10. BlueprintCriticAgent         → validation, hallucination removal
    ↓
Output: Blueprint with provenance (VERIFIED/INFERRED/UNKNOWN)
```

### 5.4 Impact Analysis Flow
```
POST /api/v1/repos/{id}/impact-simulate
    ↓
ImpactSimulator.simulate(target: {type, value})
    ↓
1. Resolve target (file/function/api) to graph nodes
2. BFS reverse traversal (CALLS, IMPORTS, DEPENDS_ON edges)
3. For each affected item, build relationship path
4. Classify: DIRECT (1 hop) / TRANSITIVE (2+ hops)
5. Enrich with: APIs, workflows, risk scores, hotspots
6. Return: affected files, paths, alerts, recommended changes
```

---

## 6. Key Integration Points

### 6.1 API → Service → DB
```
FastAPI Router
    → Dependency Injection (get_db)
    → Service Classes (instantiated per request)
    → SQLAlchemy Session
    → PostgreSQL / Neo4j
```

### 6.2 Worker → Service → DB
```
Celery Task
    → WorkerSessionLocal (new session per task)
    → Service Classes
    → SQLAlchemy Session
    → PostgreSQL / Neo4j
    → PipelineRun updates
```

### 6.3 LLM Integration
```
Service
    → get_chat_provider() / get_embedding_provider()
    → Provider.answer() / Provider.embed_text()
    → Ollama / Gemini / NVIDIA
```

### 6.4 Frontend → Backend
```
Next.js API Routes (/api/v1/*)
    → FastAPI (CORS enabled)
    → JSON responses
    → Polling for long-running (ingestion status)
    → SSE for streaming (ask-stream, copilot)
```

---

## 7. Configuration

### 7.1 Environment Variables (`.env`)
```bash
# App
APP_ENV=development
APP_NAME=RepoBrain
APP_VERSION=0.1.0

# Database
DATABASE_URL=postgresql+psycopg://repobrain:repobrain@postgres:5432/repobrain

# Redis
REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/1

# Neo4j
NEO4J_URI=bolt://neo4j:7687
NEO4J_PASSWORD=repobrainneo4j

# LLM
LLM_PROVIDER=ollama          # ollama | gemini | nvidia | none
EMBEDDING_PROVIDER=local     # local | gemini
OLLAMA_BASE_URL=http://ollama:11434
OLLAMA_MODEL=gemma3:12b
OLLAMA_TIMEOUT=600

# Optional
GEMINI_API_KEY=
ENABLE_GEMINI=false
NVIDIA_API_KEY=
NVIDIA_CHAT_MODEL=meta/llama-3.3-70b-instruct

# GitHub
GITHUB_TOKEN=
GITHUB_WEBHOOK_SECRET=

# Storage
REPO_STORAGE_PATH=/app/data/repos
TEMP_STORAGE_PATH=/app/data/tmp
```

### 7.2 Docker Compose (Dev)
```yaml
services:
  web:      # Next.js dev server (port 3000)
  api:      # FastAPI + uvicorn (port 8000)
  worker:   # Celery worker + beat
  postgres: # pgvector/pgvector:pg16 (port 5432)
  redis:    # redis:7-alpine (port 6379)
  neo4j:    # neo4j:5.26 (ports 7474, 7687)
```

---

## 8. Known Architecture Issues (from Audit)

### 8.1 Critical
1. **No explicit error states in ingestion** - repos stuck in `indexing`/`parsing`/`embedding` without failure reason
2. **Token-overlap verification** - Ask Repo uses weak heuristic, not evidence-grounded validation
3. **File-level citations only** - No line numbers, weak citation validation
4. **Regex-based JS parser** - Misses TS/JSX patterns, no tree-sitter
5. **Missing language parsers** - Go, Rust, C#, C++, Ruby, PHP not supported
6. **Hard caps on large repos** - 10k/5k file limits, no streaming
7. **No conversation context resolution** - Follow-ups make LLM call but don't re-retrieve
8. **Agents produce generic text** - No evidence-backed findings, no critic validation

### 8.2 Major
1. **Blueprint hardcodes "Full Stack Application"** - Doesn't detect CLI, library, BaaS, etc.
2. **Impact uses inferred edges** - Naming heuristics treated as verified
3. **Flow doesn't distinguish static vs runtime** - Invents missing layers
4. **Graph resolution confuses imports with calls** - `_resolve_call_ref` precision issues
5. **Frontend error handling incomplete** - Loading states can hang, no retry UI
6. **Sparse graph detection** - Edges/files < 0.15 warns but doesn't degrade gracefully

### 8.3 Medium
1. **Technology detection from README** - Should be manifests + imports only
2. **API detection from symbol names** - Should be framework decorators
3. **Framework detection confidence** - No scoring, binary present/absent
4. **Conversation context** - Only rewrites query, doesn't re-retrieve
5. **Agent critic missing** - No validation of agent findings
6. **Citation validation** - No pre-return verification of citations

---

## 9. File-to-Service Mapping (Key Services)

| Feature | API Endpoint | Service | Key Models |
|---------|-------------|---------|------------|
| Create Repo | POST /repos | RepositoryService, JobService | Repository, RepoJob |
| Ingestion | Celery chain | IngestionService, SemanticService | File, Symbol, DependencyEdge |
| Ask Repo | POST /repos/{id}/ask | AskRepoPipeline | EmbeddingChunk, File, Symbol |
| Ask Repo V2 | POST /repos/{id}/ask-v2 | Graph-RAG Fusion | Graph + RAG |
| Multi-Agent | POST /repos/{id}/ask-agents | AskAgentOrchestrator | AgentResult |
| Blueprint | GET /repos/{id}/blueprint | BlueprintService | RepoIntelligence |
| Impact | POST /repos/{id}/impact-simulate | ImpactSimulator | DependencyEdge, Symbol |
| Graph | GET /repos/{id}/graph | GraphService | DependencyEdge, Symbol |
| Flow | GET /repos/{id}/flows | FlowService | Workflow, Symbol |
| Files | GET /repos/{id}/files | FileService | File |
| Search | POST /repos/{id}/search | EmbeddingService | EmbeddingChunk |
| Overview | GET /repos/{id}/overview-insights | OverviewInsightsService | File, Repository |

---

## 10. Testing Architecture

### 10.1 Backend Tests (`apps/api/app/tests/`)
- 88 tests passing (health, ingestion, repos, files, search, overview, knowledge storage, etc.)
- Uses pytest, pytest-asyncio, httpx test client

### 10.2 E2E Tests (`tests/e2e/`)
- Playwright with Safari/WebKit
- Safari contract test: add repo → verify overview
- Contract tests: API schemas, invariants, regressions

### 10.3 Contract Tests (`tests/e2e/test_repobrain_contracts.py`)
- Core API (5), Graph (5), Flow (4), Ask Repo (5), PR Impact (5), Files/Search (4), Intelligence (3), Timeout (1)
- Endpoint availability, schema validation, null checks, sparse safety

---

## 11. Security Architecture

- CORS: Configurable origins
- Rate limiting: Per-IP middleware
- Input validation: Middleware + Pydantic schemas
- Auth: None currently (open API)
- Secrets: Environment variables only
- GitHub token: For private repos only
- No code execution from repositories

---

## 12. Observability

- Structured logging (JSON-ready)
- PipelineRun checkpoints with metrics
- Startup sanity checks (zombies, stuck repos, orphan runs)
- Health endpoints: `/health/live`, `/health/ready`
- LLM provider health check at startup
- Redis queue monitoring

---

*This document reflects the ACTUAL codebase as of audit date. Update when architecture changes.*