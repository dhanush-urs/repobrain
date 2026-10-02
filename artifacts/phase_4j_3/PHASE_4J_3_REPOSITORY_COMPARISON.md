# Phase 4J.3 Repository Comparison

## 1. expressjs/express (JS/TS)
- **Indexing Speed**: Extremely fast (<10s).
- **Graph Density**: High. `app.use` and `Router` calls were fully mapped by TreeSitter JS.
- **Workflow Intelligence**: Ask Repo successfully traced HTTP request routing lifecycles down to individual handler functions.
- **API Extraction**: Fully extracted endpoints natively.

## 2. pallets/flask (Python)
- **Indexing Speed**: Very fast (<15s).
- **Graph Density**: High. Python decorators `@app.route` were properly parsed into `Route` metadata and linked to handlers.
- **Workflow Intelligence**: Ask Repo correctly identified WSGI setup, Blueprints, and request context mechanics.
- **API Extraction**: Handlers extracted correctly with decorator metadata.

## 3. google/gson (Java)
- **Indexing Speed**: Moderate (~20s).
- **Graph Density**: Very high due to OOP density. Extensive Class and Interface inheritance mapped.
- **Workflow Intelligence**: Ask Repo precisely detailed the serialization/deserialization lifecycle (`Gson.fromJson() -> TypeAdapter`).
- **API Extraction**: N/A (Gson is a library, not an API server). Handled correctly without hallucinating endpoints.
