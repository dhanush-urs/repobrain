# RepoBrain Source of Truth Documentation

**Generated from codebase audit - identifies canonical sources for every piece of intelligence.**

---

## 1. Source of Truth Matrix

| Intelligence Type | Canonical Source | Table/Location | Fallback | Confidence | Notes |
|-------------------|------------------|----------------|----------|------------|-------|
| **Repository Files** | File inventory | `files` table (parse_status=content_extracted) | — | 1.0 | Atomic swap on re-ingest |
| **File Metadata** | File records | `files` table | — | 1.0 | language, kind, size, lines, checksum |
| **File Content** | File.content | `files.content` | — | 1.0 | Null for binary/large files |
| **Parse Status** | File.parse_status | `files.parse_status` | — | 1.0 | Enum: content_extracted/parsed/failed/skipped_* |
| **Framework Hints** | File.framework_hints | `files.framework_hints` | Config scan | 0.9 | Injected at ingest time |
| **Symbols** | AST extraction | `symbols` table | — | 0.95 | Python/JS/Java only |
| **Symbol Metadata** | Symbol fields | `symbols` table | — | 0.95 | type, signature, lines, summary |
| **Dependencies** | Resolved edges | `dependency_edges` (target_file_id NOT NULL) | Inferred edges | 0.9 / 0.5 | Resolved via GraphService |
| **Inferred Edges** | compute_inferred_edges() | Runtime (not persisted) | — | 0.5 | imports_list, content scan, naming |
| **Technologies** | Manifest files | `files` (package.json, requirements.txt, etc.) | Imports | 0.95 | OverviewInsightsService |
| **Frameworks** | Config + manifests | `files.framework_hints` + OverviewInsights | Import patterns | 0.9 | _CONFIG_HINTS + _NPM_DEP_HINTS |
| **APIs** | Route decorators | Symbol names + framework detection | Symbol name patterns | 0.9 / 0.6 | api_detector.py |
| **Database Schema** | ORM models + migrations | Symbol (class) + migration files | Config + raw SQL | 0.9 / 0.7 | SQLAlchemy, Alembic, Prisma, Django |
| **Entrypoints** | Archetype detection | EntrypointService | Main files | 0.85 | Archetype-aware |
| **Workflows** | Graph traversal | Workflow extraction from entrypoints | Naming patterns | 0.8 | FlowService |
| **Environment Variables** | Config files + code | File.content (.env.example, settings.py) | — | 0.8 | Grep for os.getenv/config.get |
| **Architecture** | Folder + imports + graph | RepoIntelligenceService | Folder structure | 0.8 | Patterns: Clean, Hexagonal, DDD |
| **Embeddings** | Chunk vectors | `embedding_chunks` + pgvector | — | 0.8 | sentence-transformers/Gemini |
| **Risk Scores** | RiskService | Computed from graph + symbols + tests | — | 0.7 | Coupling, complexity, test ratio |

---

## 2. Duplicate Intelligence Calculations (Identified)

### 2.1 Technology Stack Detection - 3+ Implementations

| Location | Method | Issue |
|----------|--------|-------|
| `ingestion_service.py:_ingest_framework_hints()` | Config file basename + content scan | Injected at ingest |
| `framework_detector.py:detect_frameworks()` | Manifest + config + Docker + CI | Called during metadata detection |
| `overview_insights_service.py:get_overview_insights()` | SQL aggregation + framework_state JSON | Called on Overview page |
| `blueprint_service.py:TechStackIntelligenceAgent` | 10-agent pipeline | Generates own detection |
| `archetype_service.py:ArchetypeService` | Archetype classification | Includes tech in signals |

**Problem**: Each produces slightly different results. Blueprint may show "Next.js" while Overview shows "React".

### 2.2 Architecture Detection - 2+ Implementations

| Location | Method |
|----------|--------|
| `repo_intelligence_service.py:build_repo_intelligence()` | Folder hierarchy + imports + graph |
| `blueprint_service.py:ArchitectureDiscoveryAgent` | Agent-based from graph patterns |
| `architecture_detector.py` | Standalone detector |

### 2.3 API Detection - 2+ Implementations

| Location | Method |
|----------|--------|
| `api_detector.py` | Symbol name patterns (route, mapping, endpoint) |
| `blueprint_service.py:APIIntelligenceAgent` | Framework decorators + handler tracing |
| `graph_service.py:enrich_repository_edges()` | inferred_api edge type |

### 2.4 Entrypoint Detection - 2+ Implementations

| Location | Method |
|----------|--------|
| `entrypoint_service.py:EntrypointService` | Archetype-aware (Java main, CLI __main__, web app.py) |
| `blueprint_service.py` | RepositoryClassifierAgent |
| `repos.py:/archetype` endpoint | ArchetypeService |

### 2.5 File Role Classification - 2+ Implementations

| Location | Method |
|----------|--------|
| `repos.py:_classify_file_role_server()` | Path patterns + connectivity + tier priority |
| `file_role_service.py:FileRoleService` | Archetype-aware with evidence |

---

## 3. Recommended Canonical Sources

| Intelligence | Canonical Source | Deprecate |
|--------------|------------------|-----------|
| **Tech Stack** | `OverviewInsightsService.get_overview_insights()` → `stack` field | Blueprint agent, framework_detector standalone |
| **Architecture** | `RepoIntelligenceService.build_repo_intelligence()` → `architecture_summary` | Blueprint agent, architecture_detector |
| **APIs** | `GraphService.enrich_repository_edges()` → `inferred_api` edges | api_detector.py, API agent |
| **Entrypoints** | `EntrypointService.detect_entrypoints()` | Blueprint agent, ArchetypeService |
| **File Roles** | `FileRoleService.classify_file_roles()` | repos.py:_classify_file_role_server() |
| **Frameworks** | `framework_detector.py:detect_frameworks()` (single source) | _ingest_framework_hints() duplicate logic |
| **Archetypes** | `ArchetypeService.detect_archetypes()` | Blueprint agent |
| **Database** | `DatabaseIntelligenceAgent` (single) | repo_intelligence duplicate |

---

## 4. Repository Lifecycle - State Definitions

| Status | Meaning | Files | Symbols | Embeddings | Graph | Ready For |
|--------|---------|-------|---------|------------|-------|-----------|
| `pending` | Just created | 0 | 0 | 0 | 0 | — |
| `connected` | Cloned, no scan | 0 | 0 | 0 | 0 | — |
| `cloning` | Git clone in progress | 0 | 0 | 0 | 0 | — |
| `classifying` | Language/framework detection | 0 | 0 | 0 | 0 | — |
| `indexing` | File inventory complete | >0 | 0 | 0 | 0 | File listing |
| `parsing` | AST extraction in progress | >0 | >0 (partial) | 0 | 0 | Symbols (partial) |
| `embedding` | Vector generation | >0 | >0 | >0 (partial) | >0 | Search (partial) |
| `ready` | **ALL COMPLETE** | >0 | >0* | >0* | >0 | **ALL FEATURES** |
| `failed` | Terminal error | Any | Any | Any | Any | — |
| `retrying` | Healer scheduled retry | Any | Any | Any | Any | — |
| `error` | Legacy failed | Any | Any | Any | Any | — |

*For parseable languages (Python, JS, TS, Java). Non-parseable langs (Go, Rust) can be ready with 0 symbols.

### Readiness Check (`IngestionService.is_repository_ready()`)

```python
def is_repository_ready(repository_id: str) -> bool:
    # 1. Must have files
    file_count > 0
    
    # 2. Must have symbols if parseable language
    if primary_language in {"Python", "JavaScript", "TypeScript", "Java", "Go", "Rust", ...}:
        symbol_count > 0
    
    # 3. Must have embeddings (unless huge repo > 50k files)
    if file_count <= 50000:
        embed_count > 0
    
    # 4. Graph edges (soft check - not enforced)
    # edge_count > 0 if symbols > 0
```

---

## 5. Evidence Hierarchy for Ask Repo

### 5.1 Tier System (from `ask_repo_pipeline.py:_rank_and_deduplicate`)

| Tier | Source | Example | Score Base |
|------|--------|---------|------------|
| 1 | **Manifests** | package.json, requirements.txt, pyproject.toml | 1.0 |
| 1 | **Stack Classification** | OverviewInsights.stack | 1.0 |
| 2 | **Config Files** | .env.example, docker-compose.yml, settings.py | 0.9 |
| 2 | **Documentation** | README.md, docs/ | 0.9 |
| 2 | **Metadata Chunks** | EmbeddingChunk (file_id=NULL) | 0.95 |
| 3 | **Graph Relationships** | DependencyEdge (resolved) | 0.8 |
| 4 | **Source Code (Lexical)** | Exact file/symbol match | 0.9-0.95 |
| 5 | **Semantic/Vector** | Embedding similarity | 0.5 |

**Rule**: Higher tier (lower number) always wins. Never let tier 5 outrank tier 1.

### 5.2 Retrieval Sources by Intent

| Intent | Primary Sources | Fallback |
|--------|----------------|----------|
| `REPOSITORY_OVERVIEW` | Repository meta, manifests, OverviewInsights | README |
| `ARCHITECTURE` | RepoIntelligence.architecture_summary, folder hierarchy | Graph structure |
| `FRAMEWORK` | Manifests, config files, framework_hints | Imports |
| `API` | Route decorators (AST), inferred_api edges | Symbol names |
| `DATABASE` | ORM models (Symbol), migrations, config | Raw SQL grep |
| `SECURITY` | Auth middleware, crypto imports, config | Security agent |
| `DEPLOYMENT` | Docker, CI/CD configs, cloud configs | — |
| `DEPENDENCY` | DependencyEdge (resolved), Symbol graph | Import inference |
| `FUNCTION` | Symbol table, exact match | Vector |
| `CLASS` | Symbol table, exact match | Vector |
| `FILE` | File table, exact path | Path match |
| `WORKFLOW` | Workflow graph, entrypoint traces | Symbol paths |
| `GENERAL` | Vector search (LAST RESORT) | — |

---

## 6. Citation Validity Rules

### 6.1 Required Citation Fields

```json
{
  "file_id": "uuid",           // MUST exist in files table
  "file_path": "path/to/file", // MUST match files.path
  "start_line": 42,            // MUST be within file line range
  "end_line": 55,              // MUST be >= start_line
  "symbol": "function_name",   // OPTIONAL: MUST exist in symbols table
  "chunk_id": "uuid"           // OPTIONAL: MUST exist in embedding_chunks
}
```

### 6.2 Validation Before Return (`_verify_claims` replacement)

```python
def validate_citations(answer, claims, evidence_pool):
    for claim in claims:
        for citation in claim.evidence:
            # 1. File exists in evidence_pool
            file_match = find_evidence_by_file(citation.file_path)
            if not file_match:
                claim.state = "UNSUPPORTED"
                continue
            
            # 2. Symbol exists in that file
            if citation.symbol:
                symbol_match = find_symbol_in_file(citation.symbol, citation.file_path)
                if not symbol_match:
                    claim.state = "UNSUPPORTED"
                    continue
            
            # 3. Line range has content
            if citation.start_line and citation.end_line:
                lines = file_match.content.splitlines()[citation.start_line-1:citation.end_line]
                if not lines or not any(citation.symbol in l for l in lines if citation.symbol):
                    claim.state = "UNSUPPORTED"
                    continue
            
            claim.state = "SUPPORTED"
    
    return claims
```

---

## 7. Agent Output Requirements (Per Override J)

Every agent MUST produce:

```json
{
  "finding": "Specific repository-specific finding",
  "evidence": [
    {"file": "path/to/file.py", "line_start": 10, "line_end": 25, "symbol": "login"}
  ],
  "file": "path/to/file.py",
  "line_start": 10,
  "line_end": 25,
  "symbol": "login",
  "reasoning": "Step-by-step reasoning from evidence to finding",
  "severity": "high|medium|low|info",
  "confidence": 0.85,
  "provenance": "VERIFIED|INFERRED|UNKNOWN"
}
```

### 7.1 Current Agents Audit

| Agent | Current Output | Meets Requirement? | Action |
|-------|----------------|-------------------|--------|
| Flow Agent | Generic workflow text | ❌ No evidence/file/line | Redesign |
| Code Agent | Generic code advice | ❌ No evidence/file/line | Redesign |
| Risk Agent | Generic risk text | ❌ No evidence/file/line | Redesign |
| Coordinator | Merges generic text | ❌ No validation | Add Critic |
| Architecture | Generic patterns | ❌ | Redesign |
| Security | Generic vulnerabilities | ❌ | Redesign |
| Dependency | Generic coupling | ❌ | Redesign |
| Performance | Generic bottlenecks | ❌ | Redesign |
| Code Quality | Generic style issues | ❌ | Redesign |
| API | Generic endpoints | ❌ | Redesign |
| Database | Generic schema advice | ❌ | Redesign |
| Documentation | Generic doc advice | ❌ | Redesign |
| Testing | Generic test advice | ❌ | Redesign |

**All agents need redesign to meet evidence-backed requirement.**

---

## 8. Blueprint Field Provenance (Per Override K)

Every Blueprint field MUST have:

```json
{
  "field_name": "value",
  "provenance": "VERIFIED|INFERRED|UNKNOWN",
  "evidence": [
    {"source": "manifest", "file": "package.json", "line": 5, "content": "\"fastapi\": \"^0.115\""},
    {"source": "symbol", "file": "src/main.py", "symbol": "app", "line": 1}
  ]
}
```

**Never generate without provenance:**
- ❌ Fake APIs
- ❌ Fake database tables
- ❌ Fake services
- ❌ Fake architecture labels
- ❌ Fake environment variables

**If evidence unavailable:**
```json
{
  "database_schema": {
    "tables": [],
    "provenance": "UNKNOWN",
    "note": "No ORM models, migrations, or raw SQL found in indexed repository"
  }
}
```

---

## 9. Impact Analysis Evidence (Per Override L)

Every affected item MUST include relationship path:

```json
{
  "target": "UserService.login",
  "direct_dependents": [
    {
      "file": "AuthController.java",
      "symbol": "handleLogin",
      "line": 45,
      "relationship_path": "AuthController.handleLogin → calls UserService.login",
      "depth": 1
    }
  ],
  "transitive_dependents": [
    {
      "file": "AuthMiddleware.java",
      "symbol": "validateToken",
      "line": 23,
      "relationship_path": "AuthMiddleware.validateToken → calls AuthController.handleLogin → calls UserService.login",
      "depth": 2
    }
  ],
  "affected_apis": [
    {"route": "/login", "method": "POST", "handler": "AuthController.handleLogin"}
  ]
}
```

**Never claim impact based on:**
- ❌ Filename similarity
- ❌ Folder proximity
- ❌ Naming convention alone (without graph edge)

---

## 10. Testing Evidence Requirements

### 10.1 Per-Repository Test Evidence

| Test | Evidence Required |
|------|-------------------|
| Overview accuracy | Screenshot + JSON response matching repo |
| Technology detection | Manifest file lines cited |
| Architecture | Graph edges cited |
| API list | Route decorator lines cited |
| Symbol lookup | Symbol table row + file lines |
| Dependency | DependencyEdge row (source→target) |
| Flow | Workflow steps with file+line |
| Impact | Relationship paths (A→B→C) |
| Blueprint | Provenance on every field |
| Ask Repo | Citation file+line verified |

### 10.2 Adversarial Test Evidence

| Adversarial Query | Expected Evidence |
|-------------------|-------------------|
| "Where is FluxCapacitor implemented?" | "Not found in repository context" + 0 evidence |
| "Which table stores UnicornTokens?" | "Not found in repository context" + 0 evidence |
| "Who calls NonexistentAuthService?" | "Not found in repository context" + 0 evidence |

---

## 11. Configuration as Source of Truth

### 11.1 Environment Variables (`.env`)

```bash
# LLM - SOURCE OF TRUTH FOR MODEL SELECTION
LLM_PROVIDER=ollama          # ollama | gemini | nvidia | none
OLLAMA_MODEL=gemma3:12b      # Configured model - NEVER HARDCODE
OLLAMA_BASE_URL=http://ollama:11434
OLLAMA_TIMEOUT=600

# Embeddings
EMBEDDING_PROVIDER=local     # local | gemini
# Local = sentence-transformers (all-MiniLM-L6-v2)

# Database
DATABASE_URL=postgresql+psycopg://repobrain:repobrain@postgres:5432/repobrain

# GitHub (for private repos)
GITHUB_TOKEN=
```

### 11.2 Never Hardcode

| Never Hardcode | Use Instead |
|----------------|-------------|
| `"gemma3:4b"` | `settings.OLLAMA_MODEL` |
| `"gemini-3.5-flash"` | `settings.GEMINI_CHAT_MODEL` |
| `"all-MiniLM-L6-v2"` | EmbeddingProvider auto-detection |
| FastAPI-specific logic | Framework detection from evidence |
| Repository-specific answers | Dynamic retrieval |

---

## 12. Monitoring & Alerting Sources

| Metric | Source | Alert Threshold |
|--------|--------|-----------------|
| Ingestion stuck | `Repository.status` in non-terminal > 2h | Watchdog |
| Zombie repos | `status=ready` AND `total_files=0` | Startup check |
| Pipeline failures | `RepoJob.status=failed` | Dashboard |
| LLM unavailable | `get_chat_provider()` returns None | Startup + per-request |
| Model missing | Ollama `/api/tags` lacks model | Startup + per-request |
| Embedding drift | `embedding_model` mismatch | Re-embed trigger |
| Graph sparsity | `edges/files < 0.15` | Graph health endpoint |

---

*This document defines the SINGLE SOURCE OF TRUTH for every piece of intelligence in RepoBrain. All code must reference these canonical sources.*