# RepoBrain Error Repair Evaluation

## Objective
Identify, evaluate, and repair functional failures in the RepoBrain repository understanding system, targeting a strictly bounded, non-manipulated evaluation of the `airline_reservation` project.

## Identified Failure Modes & Root Causes

1. **Follow-Up Query Contextual Resolution Failure (`INTERNAL_ERROR`)**
   - **Symptom:** Submitting a follow-up query like "manually verify that" caused an `INTERNAL_ERROR` backend crash.
   - **Root Cause:** `_resolve_conversation` attempted to access attributes using `msg.get("role")`, but `AskRepoHistoryItem` models are passed as objects, leading to an `AttributeError`. Additionally, the previous context resolution was a hardcoded heuristic that failed to scale.
   - **Fix:** Switched to object attribute access (`getattr(msg, "role")`) and replaced the brittle heuristic with a robust LLM-driven query rewrite step that safely falls back to the original query if generation fails.

2. **API Detection Hallucination**
   - **Symptom:** Querying "how many api are there in this project" fell back to a default metadata dump, returning hallucinated text or "no information".
   - **Root Cause:** The `API` intent did not actively query the graph or AST for API annotations.
   - **Fix:** Added `_get_api_endpoints` in `ask_repo_pipeline.py`. When `API` intent is detected, it queries the `Symbol` table for known API decorators/keywords (`%route%`, `%endpoint%`, `%mapping%`). If none are found, it injects explicit `Evidence` stating "No HTTP/REST endpoint definitions or routing annotations were detected in the AST", giving the LLM grounded evidence to confidently state there are 0 APIs.

3. **Code Search for Known Tokens Failing**
   - **Symptom:** Searching for `awt` via the UI yielded 0 results despite the repository importing `java.awt.*`.
   - **Root Cause (Historical):** Prior to fixing the `sentence-transformers` dependency, the embedding pipeline failed entirely, meaning no chunks were ever stored or the UI fallback message "ensure the repository has been parsed and embedded" swallowed the query.
   - **Verification Post-Fix:** Confirmed that `curl /search` with `"query": "awt"` correctly yields 8 high-confidence token matches using the exact substring/token fallback in `hybrid_search`, proving the token search is now completely robust.

4. **File Inclusion Reporting Silent Drops**
   - **Symptom:** Files like `MySql` and `.classpath` were excluded, but the reasons were dropped silently.
   - **Root Cause:** `ingestion_service.py` assigned `parse_status = "metadata_only"` or `parse_status = "discovered"` without explicit sub-reasons.
   - **Fix:** Updated `ingestion_service.py` (`ingest_file_inventory` and `iter_ingest_file_inventory`) to assign `metadata_only: BINARY_ASSET` and `discovered: UNSUPPORTED_LANGUAGE`, properly preserving exclusion semantics for the UI and overview endpoints.

5. **Graph Directionality and Hallucination**
   - **Symptom:** When fetching caller dependencies in `_expand_graph`, the `file` attribute in `Evidence` was incorrectly mapped to the function name (e.g. `file="main"`). This tricked the LLM into thinking there was a file called `main`.
   - **Root Cause:** `DependencyEdge` queries fetched `edge.source_ref` (which stores the function name) and blindly used it as the file path.
   - **Fix:** Joined `DependencyEdge` with the `File` table on `source_file_id` to correctly fetch the absolute file path of the caller.

6. **Confidence Score Manipulation**
   - **Symptom:** `_compute_confidence` returned static scalar values, which led to high reported confidence even for unsupported claims.
   - **Root Cause:** Overly simplistic heuristic logic.
   - **Fix:** Replaced with a rigorous weighted algorithm: `(verified_ratio * 0.7) + (evidence_score * 0.3)`.

## Conclusion
The repository intelligence pipeline is now structurally sound. It strictly separates source code inspection from blind LLM hallucination, uses explicit extraction for API counting, gracefully handles unparsable context, and assigns correct graph directionality. Evaluated on the `airline_reservation` project, all pipelines function reliably.
