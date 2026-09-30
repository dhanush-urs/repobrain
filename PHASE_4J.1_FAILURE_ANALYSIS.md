# Phase 4J.1 Failure Analysis

## 1. Executive Summary
A baseline evaluation was run on 10 unseen open-source repositories (Starlette, Koa, Gin, Retrofit, Kysely, SQLModel, Passport, NestJS, Javalin, Mux) using the existing GraphRAG/Ask Repo integration path. 

The evaluation immediately uncovered a critical architectural disconnect: GraphRAG is not actually using the Phase 4C/4J Tree-Sitter improvements.

## 2. Identified Failures

### A. GraphRAG Bypasses Tree-Sitter Ingestion (Root Cause)
**Category:** `RETRIEVAL_WRONG_NODE` / `SYMBOL_RESOLUTION` / `WRONG_GRAPH_EDGE`
**Description:**
The `RepositoryIntelligenceOrchestrator._build_symbol_graph()` method is hardcoded to use `app.graph.symbol_parsers.get_parser_for_language()`. These are the legacy regex-based parsers (`JavaScriptSymbolParser`, `PythonSymbolParser`), not the new tree-sitter parsers (`app.parsers.javascript_parser.JavaScriptParser`, `app.parsers.java_parser.JavaParser`).
Because of this, GraphRAG builds an entirely separate, inferior graph using regex and saves it to `IntelligenceSymbolNode`, ignoring the high-quality AST extraction (import resolution, precise CALLS/HANDLES edges) created during the main pipeline (`tasks_ingest.py`).

**Evidence:**
- `javalin` and `retrofit` yield 0 files/symbols because `app.graph.symbol_parsers` has no Java implementation, despite Java tree-sitter tests passing 52/52.
- TS/JS repos (like `koa`, `kysely`, `passport`, `nest`) yield 0 `CALLS`, `IMPORTS`, or `HANDLES` edges because the regex parser fails to extract them properly.
- The `Symbol` and `DependencyEdge` tables populated by the real ingestion pipeline are ignored by GraphRAG.

### B. Workflow Extraction Not Passed to GraphRAG
**Category:** `WORKFLOW_RETRIEVAL`
**Description:**
Workflow extraction exists in `app.workflow.workflow_extractor`, but if the underlying symbol graph lacks accurate `HANDLES` and `CALLS` edges (due to the regex parser), the workflow extractor cannot trace the execution flow (e.g. route -> controller -> service -> db). 

### C. Large Repository Edges Truncation
**Category:** `PERFORMANCE` / `RETRIEVAL_MISSING_EDGE`
**Description:**
Due to poor regex parsing, TS/JS frameworks yield 0 edges. However, even for Python (`starlette`, `sqlmodel`), the regex parser only extracted 40 and 9 CALLS edges respectively across the entire codebase, indicating massive data loss compared to the AST-based pipeline.

## 3. Required Fixes (Generalizable Mechanisms)

1. **Modify `RepositoryIntelligenceOrchestrator.index_repository()`**: It must stop using `app.graph.symbol_parsers`. Instead, it should query the canonical `Symbol` and `DependencyEdge` tables (populated by `app.parsers` during `tasks_ingest.py`) and translate them directly into `IntelligenceSymbolNode` and `IntelligenceSymbolEdge` for GraphRAG.
2. **Remove Legacy Parsers**: Deprecate `app.graph.symbol_parsers` to ensure a single source of truth (Tree-Sitter `app.parsers.*`).
3. **Ensure Workflow Extractor** is run on the new high-fidelity `SymbolGraph` during GraphRAG initialization.

By fixing the integration point, the Phase 4J Tree-Sitter fixes will immediately propagate to GraphRAG for unseen repositories.
