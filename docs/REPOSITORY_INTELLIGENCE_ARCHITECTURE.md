# Repository Intelligence Architecture

## Overview

The Repository Intelligence layer transforms RepoBrain from a RAG chatbot into an intelligent software architect. Every repository becomes an executable knowledge graph rather than a collection of vector chunks.

## Core Principles

1. **Graph-First**: Every repository is a graph, not text chunks
2. **Deterministic**: Same input → same graph, no randomness
3. **Evidence-Based**: Every answer must be traceable to graph nodes
4. **Persistent**: Graphs built once, queried many times
5. **Fast**: Sub-second graph traversal for common queries (<2s target)

## Architecture Components

### 1. Symbol Graph (Highest Priority)

**Location**: `app/graph/symbol_graph.py`

**Purpose**: Transform repositories into executable knowledge graphs

**Features**:
- Each symbol becomes a node (functions, methods, classes, interfaces, structs, traits, modules, packages, variables, constants, routes, database models)
- Typed edges (CALLS, CALLED_BY, IMPLEMENTS, EXTENDS, USES, IMPORTS, EXPORTS, DEPENDS_ON, DECLARES, OWNS, WRITES, READS)
- Fast traversal with adjacency caching
- Path finding between symbols
- Subgraph extraction

**Node Schema**:
```python
SymbolNode:
    id: str                    # Unique identifier
    repository_id: str           # Repository this symbol belongs to
    name: str                    # Symbol name
    qualified_name: str           # Fully qualified name
    type: SymbolType             # Symbol type enum
    language: str                # Programming language
    file_path: str               # File path
    line_start: int              # Start line number
    line_end: int                # End line number
    signature: str               # Function/class signature
    documentation: str            # Docstring/comments
    visibility: Visibility          # PUBLIC, PRIVATE, PROTECTED, INTERNAL
    annotations: List[str]         # Decorators/annotations
    framework: str                # Framework if applicable
    metadata: Dict                # Additional metadata
```

**Edge Schema**:
```python
Edge:
    source_id: str                # Source node ID
    target_id: str                # Target node ID
    edge_type: EdgeType           # Relationship type
    metadata: Dict                  # Additional metadata
    confidence: float              # Edge confidence score
```

**Supported Languages**:
- Python (ast module)
- JavaScript/TypeScript (regex-based, can be upgraded to tree-sitter)
- Go (regex-based, can be upgraded to go/ast)
- Java (placeholder for JavaParser)
- Rust (placeholder for syn)

### 2. Repository Brain

**Location**: `app/brain/repository_brain.py`

**Purpose**: Generate persistent summaries during indexing

**Summaries Generated**:
- **Repository Summary**: High-level overview (name, description, primary language, technologies, file counts, entry points)
- **Architecture Summary**: Architecture patterns, layer structure, key components, data flow
- **API Summary**: Endpoints, frameworks, categories, authentication, base paths
- **Database Summary**: Database type, tables, relationships, ORM, migration system
- **Workflow Summary**: Workflow types, key workflows, async patterns, event systems
- **Domain Summary**: Business domains, domain boundaries, business entities
- **Security Summary**: Authentication, authorization, middleware, encryption, libraries
- **Deployment Summary**: Deployment methods, containerization, cloud platforms, CI/CD, monitoring

**Data Sources**:
- Folder hierarchy
- Symbol Graph
- Import graph
- Dependency graph
- Database schema
- API graph
- Configuration files
- README

**NOT from README alone** - uses multiple structured sources

### 3. Workflow Extraction

**Location**: `app/workflow/workflow_extractor.py`

**Purpose**: Automatically detect execution paths through the codebase

**Workflow Types**:
- Request lifecycles (HTTP request → Controller → Service → Repository → Database)
- Authentication flows (login → validate → token → response)
- Payment flows (order → payment → inventory → notification)
- Notification flows (trigger → process → deliver)
- Background workers (queue → process → result)
- Queue-based workflows (RabbitMQ, Redis)
- Event-driven workflows (emit → publish → subscribe)
- Cron jobs (scheduled tasks)

**Extraction Method**:
- Trace call chains from entry points
- Follow CALLS edges in symbol graph
- Detect patterns (async, queue, event keywords)
- Store as graph paths with step types (entry, processing, exit, async)

### 4. Query Router

**Location**: `app/router/query_router.py`

**Purpose**: Classify questions and route to appropriate intelligence sources

**Supported Intents**:
- Repository → Repository Brain
- Architecture → Architecture Summary
- API → API Graph
- Workflow → Workflow Graph
- Database → Database Schema
- Security → Security Summary
- Deployment → Deployment Summary
- Dependency → Dependency Graph
- Function → Symbol Graph
- Class → Symbol Graph
- File → Symbol Graph
- Bug → Symbol Graph
- Performance → Symbol Graph
- Configuration → Repository Brain
- Infrastructure → Deployment Summary
- General → Vector Search (fallback only)

**Routing Logic**:
1. Classify intent using keyword matching and entity extraction
2. Route to appropriate intelligence source
3. Never use vector search as default
4. Fallback to vector search only for general queries

### 5. Evidence Engine

**Location**: `app/evidence/evidence_engine.py`

**Purpose**: Extract and verify evidence for every answer

**Evidence Types**:
- Files Used
- Functions Used
- Classes Used
- Routes Used
- Tables Used
- Configurations Used
- Workflows Used
- Graph Nodes Used
- Repository Brain Sections Used

**Validation**:
- Every answer must contain evidence
- If evidence is insufficient, return "UNKNOWN" instead of guessing
- Evidence is extracted from answer text and intelligence sources
- Confidence calculated from evidence quality and quantity

### 6. Confidence Calculator

**Location**: `app/evidence/confidence_calculator.py`

**Purpose**: Calculate evidence-based confidence scores

**Confidence Categories**:
- Technology (from manifest files, source files, config files)
- Architecture (from folder hierarchy, dependency graph, imports)
- Workflow (from verified call chains)
- API (from route definitions, symbol graph verification)
- Database (from table definitions, ORM, migration system)
- Symbol (from symbol graph verification)
- General (from evidence diversity)

**Calculation Rules**:
- Evidence from manifest files: 0.95 confidence
- Evidence from source code: 0.85 confidence
- Evidence from configuration: 0.80 confidence
- Evidence from documentation: 0.60 confidence
- Evidence from inference: 0.50 confidence
- More diverse evidence = higher confidence
- Same evidence → same confidence (reproducible)

### 7. Symbol Intelligence

**Location**: `app/intelligence/symbol_intelligence.py`

**Purpose**: Answer symbol-level navigation questions

**Supported Queries**:
- Where is X implemented?
- Who calls X()?
- What depends on X?
- Which classes implement X?
- What files use X?
- Where is this interface used?

**Returns**:
- Definition (location, signature, documentation)
- Calls (what this symbol calls)
- Called By (what calls this symbol)
- Dependencies (what this symbol depends on)
- Imports/Exports
- Implementations/Inheritance
- Related files

### 8. Hybrid Graph RAG

**Location**: `app/rag/graph_rag.py`

**Purpose**: Combine multiple intelligence sources for answer generation

**Context Sources** (in priority order):
1. Repository Brain
2. Symbol Graph
3. Dependency Graph
4. Workflow Graph
5. Vector Search (fallback only)

**Retrieval Process**:
1. Classify query intent
2. Route to appropriate intelligence source
3. Retrieve structured context
4. Generate answer from context (LLM integration point)
5. Extract evidence
6. Calculate confidence
7. Generate follow-ups

**Never uses vector search as default** - only for general queries with no structured match.

### 9. Follow-up Generator

**Location**: `app/followup/followup_generator.py`

**Purpose**: Automatically generate contextual follow-up questions

**Follow-up Types**:
- Workflow (show related workflows, explain execution path)
- API (show authentication, explain related APIs)
- Symbol (explain dependencies, show related files)
- Architecture (show components, explain data flow)
- General (open source files, explore structure)

**Generation Logic**:
- Based on query intent
- Based on retrieved context
- Based on available intelligence
- Limited to 5 follow-ups per answer

### 10. Execution Flow Visualization

**Location**: `app/visualization/flow_visualizer.py`

**Purpose**: Render structured flow data for UI

**Flow Types**:
- Linear flow (step-by-step execution)
- Tree structure (branching flows)
- Graph structure (complex flows with cycles)

**Visualization Formats**:
- UI format (JSON with render options)
- Text format (CLI display with arrows)

**Flow Node Types**:
- Entry (→)
- Processing (→)
- Exit (→)
- Async (~)
- Database (◉)
- Queue (◇)
- External (→)

**Supported Flows**:
- Workflow visualization
- Symbol path tracing
- API request flow
- Database operation flow

### 11. Knowledge Storage

**Location**: `app/storage/knowledge_storage.py`

**Purpose**: Persistent storage of all intelligence

**Stored Components**:
- Symbol Graph (nodes and edges)
- Repository Brain (all summaries)
- Workflows (execution paths)
- Metadata (versioning, timestamps, indexing duration)

**Storage Rules**:
- All intelligence generated during indexing
- No regeneration on every Ask Repo request
- Query becomes retrieval only (fast)
- Version tracking for intelligence updates
- Storage size tracking

### 12. Main Orchestrator

**Location**: `app/intelligence/repository_intelligence_orchestrator.py`

**Purpose**: Tie all components together into a cohesive system

**Indexing Pipeline**:
1. Build Symbol Graph (AST parsing, relationship extraction)
2. Generate Repository Brain (from multiple data sources)
3. Extract Workflows (execution path detection)
4. Store Intelligence (persistent storage)
5. Initialize Runtime Components (for querying)

**Query Pipeline**:
1. Load intelligence (if not already loaded)
2. Classify query intent
3. Route to appropriate source
4. Retrieve structured context
5. Generate answer (LLM integration point)
6. Extract evidence
7. Calculate confidence
8. Generate follow-ups
9. Optionally include execution flow

**Performance Target**: <2 seconds for queries

## Data Flow

### Indexing Flow

```
Repository Files
    ↓
Symbol Parsers (AST)
    ↓
Symbol Graph (nodes + edges)
    ↓
Repository Brain Generator
    ↓
Workflow Extractor
    ↓
Knowledge Storage (persistent)
```

### Query Flow

```
User Question
    ↓
Query Router (intent classification)
    ↓
Intelligence Source (based on intent)
    ↓
Context Retrieval
    ↓
Answer Generation (LLM)
    ↓
Evidence Extraction
    ↓
Confidence Calculation
    ↓
Follow-up Generation
    ↓
Response (with evidence, confidence, follow-ups)
```

## Integration Points

### Database Models Required

```sql
-- Symbol nodes table
CREATE TABLE symbol_nodes (
    id VARCHAR(255) PRIMARY KEY,
    repository_id VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    qualified_name VARCHAR(500) NOT NULL,
    type VARCHAR(50) NOT NULL,
    language VARCHAR(50) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    line_start INT NOT NULL,
    line_end INT NOT NULL,
    signature TEXT,
    documentation TEXT,
    visibility VARCHAR(20),
    annotations JSONB,
    framework VARCHAR(100),
    metadata JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    INDEX idx_repository_id (repository_id),
    INDEX idx_type (type),
    INDEX idx_qualified_name (qualified_name),
    INDEX idx_file_path (file_path),
    INDEX idx_language (language)
);

-- Symbol edges table
CREATE TABLE symbol_edges (
    id SERIAL PRIMARY KEY,
    repository_id VARCHAR(255) NOT NULL,
    source_id VARCHAR(255) NOT NULL,
    target_id VARCHAR(255) NOT NULL,
    edge_type VARCHAR(50) NOT NULL,
    metadata JSONB,
    confidence FLOAT DEFAULT 1.0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    FOREIGN KEY (source_id) REFERENCES symbol_nodes(id) ON DELETE CASCADE,
    FOREIGN KEY (target_id) REFERENCES symbol_nodes(id) ON DELETE CASCADE,
    
    INDEX idx_repository_id (repository_id),
    INDEX idx_source_id (source_id),
    INDEX idx_target_id (target_id),
    INDEX idx_edge_type (edge_type),
    INDEX idx_source_target (source_id, target_id)
);

-- Repository brain table
CREATE TABLE repository_brain (
    repository_id VARCHAR(255) PRIMARY KEY,
    repository_summary JSONB,
    architecture_summary JSONB,
    api_summary JSONB,
    database_summary JSONB,
    workflow_summary JSONB,
    domain_summary JSONB,
    security_summary JSONB,
    deployment_summary JSONB,
    generated_at TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Workflows table
CREATE TABLE workflows (
    id VARCHAR(255) PRIMARY KEY,
    repository_id VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    workflow_type VARCHAR(50) NOT NULL,
    description TEXT,
    steps JSONB,
    entry_point VARCHAR(255),
    exit_points JSONB,
    confidence FLOAT,
    evidence JSONB,
    metadata JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    FOREIGN KEY (repository_id) REFERENCES repositories(id) ON DELETE CASCADE,
    INDEX idx_repository_id (repository_id),
    INDEX idx_workflow_type (workflow_type)
);

-- Intelligence metadata table
CREATE TABLE intelligence_metadata (
    repository_id VARCHAR(255) PRIMARY KEY,
    stored_at TIMESTAMP,
    version VARCHAR(50),
    intelligence_components JSONB,
    total_size_bytes BIGINT,
    indexing_duration_seconds,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### API Endpoints Required

```python
# Indexing endpoints
POST /api/repositories/{repo_id}/index
GET /api/repositories/{repo_id}/indexing-status

# Query endpoints
POST /api/repositories/{repo_id}/ask
GET /api/repositories/{repo_id}/intelligence

# Intelligence summary endpoints
GET /api/repositories/{repo_id}/summary
GET /api/repositories/{repo_id}/architecture
GET /api/repositories/{repo_id}/api
GET /api/repositories/{repo_id}/workflows
GET /api/repositories/{repo_id}/database
GET /api/repositories/{repo_id}/security
GET /api/repositories/{repo_id}/deployment

# Symbol intelligence endpoints
GET /api/repositories/{repo_id}/symbols/{symbol_name}
GET /api/repositories/{repo_id}/symbols/{symbol_name}/calls
GET /api/repositories/{repo_id}/symbols/{symbol_name}/called-by
GET /api/repositories/{repo_id}/symbols/{symbol_name}/dependencies

# Flow visualization endpoints
GET /api/repositories/{repo_id}/flows/{workflow_id}
GET /api/repositories/{repo_id}/flows/symbol/{from_symbol}/{to_symbol}
GET /api/repositories/{repo_id}/flows/api/{route}
GET /api/repositories/{repo_id}/flows/database/{table}

# Management endpoints
DELETE /api/repositories/{repo_id}/intelligence
GET /api/repositories/{repo_id}/statistics
```

## Performance Optimizations

### Symbol Graph
- Adjacency caching for fast neighbor lookup
- Reverse adjacency cache for incoming edges
- Batch queries for node/edge loading
- Lazy loading of graph sections
- Materialized views for common queries

### Repository Brain
- Generated once during indexing
- Stored as JSON in database
- No regeneration on queries
- Fast retrieval (<100ms)

### Query Pipeline
- Intent classification is fast (keyword matching)
- Intelligence sources are pre-built
- Only LLM call is the slow part
- Evidence extraction is parallelizable

### Storage
- Indexes on all query fields
- JSON storage for complex structures
- Version tracking for incremental updates
- Size tracking for monitoring

## Success Criteria

### Accuracy
- **Graph Coverage**: >95% of code symbols captured
- **Relationship Accuracy**: >90% of relationships correctly identified
- **Answer Accuracy**: >95% of symbol questions answered correctly
- **Evidence Coverage**: 100% of answers have traceable evidence

### Performance
- **Query Performance**: <2 seconds for common queries
- **Indexing Performance**: <5 minutes for medium repositories
- **Storage Efficiency**: Reasonable database size for large repositories

### Validation
- **No Hallucinations**: Returns "UNKNOWN" instead of guessing
- **Evidence-Based**: Every answer backed by evidence
- **Reproducible**: Same question → same answer (deterministic)

## Acceptance Tests

### Test Repositories
- PocketBase
- Appwrite
- Gitea
- Langflow
- OpenHands
- Coolify
- n8n

### Required Questions

1. What does this repository do?
2. Explain architecture.
3. Trace login flow.
4. How many APIs exist?
5. Show authentication.
6. Show database schema.
7. Who calls createUser()?
8. What depends on AuthService?
9. Show deployment architecture.
10. Explain repository structure.

## Migration Path

### Phase 1: Database Schema
1. Create migration for symbol_nodes table
2. Create migration for symbol_edges table
3. Create migration for repository_brain table
4. Create migration for workflows table
5. Create migration for intelligence_metadata table
6. Update Repository model to reference intelligence

### Phase 2: Integration
1. Update indexing pipeline to use new orchestrator
2. Update Ask Repo endpoint to use GraphRAG
3. Add new API endpoints for intelligence access
4. Update UI to display evidence and confidence
5. Add flow visualization to UI

### Phase 3: Enhancement
1. Add tree-sitter for better symbol parsing
2. Add LLM integration for answer generation
3. Add caching for frequently accessed intelligence
4. Add real-time intelligence updates
5. Add intelligence comparison across repositories

## Future Enhancements

1. **Additional Language Support**: Add more parsers (Java, Rust, C#, PHP)
2. **Real-time Updates**: Watch for file changes and update intelligence incrementally
3. **Cross-Repository Intelligence**: Compare intelligence across repositories
4. **Intelligence Diff**: Show changes in intelligence over time
5. **Advanced Workflows**: Detect more complex patterns (CQRS, event sourcing)
6. **Performance Profiling**: Add detailed performance metrics
7. **Intelligence Compression**: Compress large graphs for storage efficiency
8. **Distributed Indexing**: Parallelize symbol extraction for large repositories

## Comparison with Grepit

### Advantages
- **Graph-Based**: Structured knowledge vs vector chunks
- **Evidence-Based**: Every answer traceable vs opaque LLM generation
- **Fast Queries**: Sub-second vs LLM latency
- **Persistent**: Built once, queried many times vs regenerated each time
- **Deterministic**: Same input → same output vs non-deterministic LLM
- **Multi-Modal**: Graph + Brain + Workflows vs text-only

### Target
- **Accuracy**: Compete with Grepit's accuracy
- **Performance**: Match or exceed Grepit's speed
- **Features**: Surpass with graph-based capabilities
- **UX**: Better evidence visualization and flow diagrams

## Conclusion

The Repository Intelligence layer transforms RepoBrain from a RAG chatbot into an intelligent software architect. Every repository becomes an executable knowledge graph with:

- **Symbol Graph**: Complete code structure with relationships
- **Repository Brain**: Comprehensive summaries from multiple data sources
- **Workflow Extraction**: Automatic execution path detection
- **Query Routing**: Intelligent routing to appropriate sources
- **Evidence Engine**: Every answer backed by traceable evidence
- **Confidence Scoring**: Evidence-based, reproducible confidence
- **Symbol Intelligence**: Deep code navigation capabilities
- **Graph RAG**: Hybrid retrieval combining multiple sources
- **Follow-up Generation**: Contextual follow-up questions
- **Flow Visualization**: Structured execution flow diagrams
- **Persistent Storage**: Fast retrieval, no regeneration

This architecture is designed to compete with Grepit while providing superior graph-based intelligence capabilities.
