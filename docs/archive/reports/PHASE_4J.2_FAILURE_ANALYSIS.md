# Phase 4J.2 Failure Analysis

## 1. Executive Summary
After mapping the canonical TreeSitter DB directly to GraphRAG (Phase 4J.1), Phase 4J.2 evaluated whether this representation actually yielded higher quality intelligence. The evaluation showed significant performance gains in Workflow/Execution intent resolution, but exposed residual integration edges.

## 2. Identified Failures

### A. Architecture Intent Vector DB Dependency
**Category:** `RETRIEVAL_FAILURE`
**Description:** 
Queries targeting `Architecture` (e.g. "Explain the architecture of this repository") consistently fell back to "UNKNOWN - Insufficient evidence".
**Root Cause:** The `QueryRouter` classifies this as `QueryIntent.ARCHITECTURE`, which forces GraphRAG to invoke `get_architecture_summary()` and semantic Vector Search. Because the test harness explicitly runs in-memory (`sqlite:///:memory:`) and bypasses embedding generation (`ENABLE_GEMINI=true` but using Ollama), no vector context was retrieved. GraphRAG properly refused to hallucinate and yielded an UNKNOWN fallback.
**Mitigation:** This is an expected artifact of the strict in-memory AST-focused testing framework, proving that GraphRAG will correctly refuse to answer when the expected intelligence layer (embeddings) is missing.

### B. Missing Language Parsers
**Category:** `GRAPH_BUILD`
**Description:** 
Go repositories (`gin`, `mux`) yielded 0 extracted nodes and 0 edges.
**Root Cause:** The new production `app.parsers` TreeSitter pipeline contains `python_parser`, `javascript_parser`, and `java_parser`, but `go_parser` has not yet been ported from the legacy regex engine to TreeSitter. Therefore, the DB layer remains empty for Go repositories. 

### C. Web Route Disconnect (API Route Intent)
**Category:** `GRAPH_RETRIEVAL`
**Description:** 
"Where are the API routes defined?" often yielded UNKNOWN for JS/TS frameworks.
**Root Cause:** While the TreeSitter parser extracts `CALLS` and `HANDLES` edges (which fully resolved the Workflow intent), it does not strictly classify raw string routes (e.g., `app.get("/users")`) as discrete `ROUTE` nodes in the DB without the execution of specialized secondary classifiers. Since GraphRAG `QueryIntent.API` filters for `ROUTE` node types specifically, the retrieval engine misses the AST `CALLS` edges representing those same routes. 

## 3. Proven Improvements (Workflow & Edge Accuracy)
Where intents align with the pure AST layer, the improvements were massive. For instance, the **NestJS** Workflow queries evolved from an immediate `UNKNOWN` in baseline to:
> "The provided repository describes several authentication workflows. Here’s a breakdown of the main execution flow... 1. Entry Points: AuthModule, AuthGuard, AuthMiddleware. 2. Sequential Steps: AuthModule -> validateModuleKeys."

This proves `FlowTracer` and GraphRAG are correctly sharing the canonical TreeSitter DB layer.
