# Ingestion Performance & Concurrency Report

## 1. Context and Problem Statement
Users observed repositories staying stuck at the `EMBEDDED` state, while occasionally some would reach `READY`. Further, for large repositories, the UI falsely claimed readiness while embeddings and graphs were still generating in the background. This obfuscated actual pipeline duration and slowness.

## 2. Structural Root Causes for Slowness and State Errors
The previous monolithic and falsely asynchronous ingestion pipeline was structured as a Celery Chain containing the stages up to graph generation, but it *detached* the `embed_repository` task in `stage_finalize_indexing`. 

### The "Stuck at EMBEDDED" Race Condition:
- `tasks_embed.py` was dispatched asynchronously at the end.
- `tasks_ingest.py` committed `status = "ready"` immediately after dispatching the embedding task.
- Once `tasks_embed.py` finished (which could take several minutes), it committed `status = "embedded"`.
- Because there was no stage to bring it back to `READY` after embedding, the repository remained forever at `EMBEDDED`.
- For very large repos (>50k files), embedding was entirely skipped. Thus, these large repos falsely reached `READY` immediately, while smaller repos got permanently stuck.

## 3. The Resolution: Strict Linear Pipeline & Atomic Readiness
The pipeline is now strictly serialized via a Celery Chain, preventing arbitrary overwrites and hiding slowness:
`clone_and_scan` → `ast_discovery_and_parse` → `semantic_enrichment` → `graph_generation` → **`embed_generation`** → `finalize_indexing`.

The false "Fast Path" readiness state during `semantic_enrichment` has been completely eliminated. The UI will now display `indexing_graph` and `embedding` properly instead of flashing `ready`.

At the end of the pipeline, `stage_finalize_indexing` performs an **Atomic Readiness Check** using `is_repository_ready(repo_id)` before setting `status = "ready"`.

## 4. Performance Expectations
With the chain strictly linear, the UI will accurately reflect the following genuine delays:

### Clone & Scan Stage
- **Time**: ~1-10s depending on repository size.
- **Bottleneck**: Network I/O to GitHub, initial disk writes.

### AST Discovery & Parse Stage
- **Time**: ~10s-3m
- **Bottleneck**: Tree-sitter parsing in parallel processes. CPU-bound. 

### Semantic Enrichment Stage
- **Time**: ~10s-30s
- **Bottleneck**: Fast DB aggregations to determine domains/archetypes. (No LLM calls yet).

### Graph Generation Stage
- **Time**: ~10s-5m
- **Bottleneck**: In-memory reverse BFS resolution and dependency matching across `DependencyEdge` tables. Memory and DB I/O bound.

### Embedding Generation Stage
- **Time**: ~30s-15m+
- **Bottleneck**: Chunking thousands of files and hitting the vector embedding model. This is the **slowest stage**.
- **Change**: By bringing this back into the linear chain, the repository will correctly display `embedding` until it finishes. 

### Finalization
- **Time**: <5s
- **Bottleneck**: Atomic checks and committing the final `ready` state.

## 5. Conclusion
By ensuring the pipeline is completely linear and idempotent, we no longer hide the slowness of Graph Generation and Embedding behind a false "ready" status. Users will see exactly what the pipeline is doing, and no repository will ever become stranded at an intermediate state without a recoverable error.
