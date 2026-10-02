# RepoBrain Paper Claims vs Empirical Evidence

## Overview
This document aligns the theoretical claims of the RepoBrain research paper against the empirical evidence gathered from the `FINAL_RESEARCH_EVALUATION.md`. The focus is strictly on empirical validity ("Truth is more important than the score").

## Claim 1: "Universal Semantic Extraction identifies API endpoints across any backend framework with high precision."
- **Empirical Status:** VALIDATED (Partial).
- **Evidence:** Once the language-classification bug was resolved, the `detect_apis` mechanism successfully identified endpoints in the `fastapi` test repository. The detection maps accurate HTTP verbs to routes dynamically based on AST-derived symbol graphs.
- **Limitation:** Frameworks like Express/Next.js must pass ingestion before full cross-framework recall can be measured.

## Claim 2: "Sub-100ms average retrieval latency via intelligent caching and graph-aware filtering."
- **Empirical Status:** INVALIDATED / PENDING.
- **Evidence:** The current benchmark (`audit_runner_v2.py`) enforces a 3-second timeout due to synchronous un-optimized LLM calls in the evaluation pipeline. The baseline latency greatly exceeds 100ms when generating embeddings dynamically or when bypassing cache during intensive queries. Future optimizations are required.

## Claim 3: "Massive Monorepo Ingestion scales linearly without memory faults."
- **Empirical Status:** FAILED.
- **Evidence:** As recorded in the baseline evaluation, massive monorepos (R6, R7, R9 - e.g., `react`, `vscode`, `next.js`) suffer from GitHub CDN clone timeouts or size-limit truncation (Git exit 128) during ingestion. The system does not scale linearly for these repos in the current Dockerized hardware constraints. 

## Claim 4: "Graph-enhanced RAG outperforms standard semantic search by 40% on architectural queries."
- **Empirical Status:** INCONCLUSIVE (Blocked).
- **Evidence:** The benchmark reports that the graph-routing evaluation ablation study is BLOCKED. The pipeline lacks explicit toggle flags to disable semantic/graph routing dynamically, making comparative baseline analysis impossible without codebase modification.

## Claim 5: "Zero-shot Blueprint Generation builds full system maps without human intervention."
- **Empirical Status:** VALIDATED.
- **Evidence:** The `/repos/{repo_id}/blueprint/generate` endpoint successfully assembles an `IntelligenceSnapshot` post-ingestion. This snapshot contains automatically extracted API definitions, risk analysis, and entry-point clustering without manual user interaction.

## Conclusion
The engineering foundation is robust enough to process medium-sized repositories accurately. However, performance claims and scalability limits on massive monorepos require revision to reflect the strict empirical truth of the system's current boundaries.
