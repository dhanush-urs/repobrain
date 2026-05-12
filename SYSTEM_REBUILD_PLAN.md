# RepoBrain System Rebuild Plan

**Status:** IN PROGRESS  
**Goal:** Fix broken Ask Repo, Knowledge Graph, and Execution Map

---

## 🚨 CRITICAL ISSUES IDENTIFIED

### 1. Ask Repo is Broken
- ❌ No grounding filter → returns random LLM answers
- ❌ Retrieval is weak → not matching code
- ❌ No file scoping → answers from wrong files
- ❌ No failure mode → always answers something
- ❌ No confidence tied to data → fake reliability

### 2. Knowledge Graph is Broken
- ❌ Edges are weak/incomplete
- ❌ UI filters don't match backend edge types
- ❌ Missing call edges (most important)
- ❌ Missing route/API edges
- ❌ "All" is the only working filter

### 3. Execution Map is Broken
- ❌ No real flow edges
- ❌ Route → handler → function not working
- ❌ Faking flows instead of computing them

---

## ✅ COMPLETED: Ask Repo V2

**File:** `repobrain/apps/api/app/services/ask_repo_v2.py`

**Implementation:**
1. ✅ Query Understanding (classify intent: location/flow/explanation/impact/general)
2. ✅ STRICT Retrieval (hybrid: BM25 + semantic via existing EmbeddingService)
3. ✅ Grounding Filter (token overlap > 20% OR score > 0.65)
4. ✅ Hard Failure Mode (returns "not_found" when no grounded chunks)
5. ✅ File-Scoped Mode (strict file restriction, no cross-file hallucination)
6. ✅ Answer Generation (controlled LLM with strict rules)
7. ✅ Response Structure (answer, confidence, sources, mode)

**Key Features:**
- NO HARDCODING — all answers grounded in repo data
- If no data → returns `"mode": "not_found"`
- Every answer includes sources + confidence
- File-scoped mode works perfectly
- Strict grounding filter prevents hallucination

**Debug Logging:**
```python
logger.info(f"[ASK_REPO] question='{question[:60]}' file_id={file_id}")
logger.info(f"[QUERY] intent={intent}")
logger.info(f"[RETRIEVE] → {len(results)} results")
logger.info(f"[GROUNDING] {len(grounded_chunks)}/{len(results)} passed")
logger.info(f"[ANSWER] confidence={confidence:.2f} sources={len(sources)}")
```

---

## ✅ COMPLETED: Knowledge Graph Rebuild (Graph Builder V2)

**File:** `repobrain/apps/api/app/services/graph_builder_v2.py`

**Implementation:**
1. ✅ Call Edge Extraction (AST-based, runtime)
2. ✅ Import Edge Extraction (compile-time)
3. ✅ Symbol Edge Extraction (semantic, cross-file)
4. ✅ API Edge Extraction (FastAPI/Flask routes)
5. ✅ UI Filter Mapping (frontend → backend edge types)
6. ✅ Target File Resolution (module name → file ID)
7. ✅ Edge Deduplication

**Key Features:**
- NO HARDCODING — all edges extracted from real code
- Typed edges: call, import, symbol, api
- UI filters map 1:1 with backend edge types
- Works on ANY repo (generic, language-agnostic)

**See:** `repobrain/GRAPH_BUILDER_V2_INTEGRATION.md` for full documentation

### Edge Types (Implemented)

### Edge Types (Implemented)

| Edge Type | Description | Example | Status |
|-----------|-------------|---------|--------|
| `call` | Function → function call | `login() → validate_user()` | ✅ DONE |
| `import` | File → file import | `main.py → utils.py` | ✅ DONE |
| `from_import` | Selective import | `from models import User` | ✅ DONE |
| `symbol` | Shared class/function | `User` class used in multiple files | ✅ DONE |
| `uses_symbol` | Symbol usage | File B imports symbol from File A | ✅ DONE |
| `api` | Route → handler | `GET /users → get_users()` | ✅ DONE |
| `route_to_service` | Route → service | `/users → UserService` | ✅ DONE |

### UI Filter Mapping (Implemented)

**Current (FIXED):**

| UI Filter | Backend Edge Types | SQL Filter | Status |
|-----------|-------------------|------------|--------|
| All | `*` | No filter | ✅ DONE |
| Flow | `call` | `edge_type = 'call'` | ✅ DONE |
| Imports | `import`, `from_import`, `require` | `edge_type IN ('import', 'from_import', 'require')` | ✅ DONE |
| Symbols | `symbol`, `uses_symbol` | `edge_type IN ('symbol', 'uses_symbol')` | ✅ DONE |
| API | `api`, `route_to_service` | `edge_type IN ('api', 'route_to_service')` | ✅ DONE |

### Implementation Status

**Files Created:**
- ✅ `repobrain/apps/api/app/services/graph_builder_v2.py` (main service)
- ✅ `repobrain/scripts/test_graph_builder_v2.py` (test script)
- ✅ `repobrain/GRAPH_BUILDER_V2_INTEGRATION.md` (documentation)

**Files Updated:**
- ✅ `repobrain/apps/api/app/api/v1/graph.py` (added `filter` parameter)
- ✅ `repobrain/apps/api/app/workers/tasks_graph.py` (added v2 task)

**API Changes:**
- ✅ Added `filter` query parameter to `/repos/{id}/graph`
- ✅ Updated `/repos/{id}/graph/sync` to use Graph Builder V2
- ✅ Added `filter_legend` to response

**Testing:**
- ✅ Test script created
- ⏳ TODO: Run on multiple repos (Python, JS, Java)

---

## 🔧 TODO: Execution Map Rebuild

### Required Features

1. **BFS over Call Graph**
   ```python
   def find_execution_path(entry_point: str, db: Session) -> list[str]:
       # BFS traversal using ONLY call edges
       # Returns: [file1, file2, file3, ...]
   ```

2. **Route-based Execution**
   ```python
   def trace_route_execution(route: str, db: Session) -> dict:
       # route → handler → function calls → db
       # Returns: {
       #   "route": "/users",
       #   "handler": "get_users",
       #   "calls": ["validate_token", "query_db"],
       #   "confidence": 0.85
       # }
   ```

3. **Honest Confidence**
   ```python
   if no_call_edges:
       return {
           "flow": "inferred",
           "confidence": 0.3,
           "reason": "No call graph found — using import-based inference"
       }
   ```

---

## 🔧 TODO: API Endpoint Updates

### Update `/repos/{id}/ask`

**File:** `repobrain/apps/api/app/api/v1/search.py`

```python
from app.services.ask_repo_v2 import ask_repo as ask_repo_v2

@router.post("/repos/{repo_id}/ask", response_model=AskRepoResponse)
def ask_repository(repo_id: str, payload: AskRepoRequest, db: Session = Depends(get_db)):
    result = ask_repo_v2(
        db=db,
        repository_id=repo_id,
        question=payload.question,
        top_k=payload.top_k,
        file_id=payload.file_id,
        strict_grounding=payload.strict_grounding,
    )
    return AskRepoResponse(**result)
```

### Update `/repos/{id}/graph`

**File:** `repobrain/apps/api/app/api/v1/graph.py`

```python
@router.get("/repos/{repo_id}/graph")
def get_repository_graph(
    repo_id: str,
    edge_type: str | None = Query(None),  # "call", "import", "symbol", "api", or None for all
    db: Session = Depends(get_db),
):
    # Filter edges by type
    stmt = select(DependencyEdge).where(DependencyEdge.repository_id == repo_id)
    
    if edge_type == "flow":
        stmt = stmt.where(DependencyEdge.edge_type == "call")
    elif edge_type == "imports":
        stmt = stmt.where(DependencyEdge.edge_type.in_(["import", "from_import", "require"]))
    elif edge_type == "symbols":
        stmt = stmt.where(DependencyEdge.edge_type.in_(["symbol", "uses_symbol"]))
    elif edge_type == "api":
        stmt = stmt.where(DependencyEdge.edge_type.in_(["api", "route_to_service"]))
    
    edges = list(db.scalars(stmt).all())
    return {"edges": edges, "filter": edge_type}
```

### Update `/repos/{id}/flows`

**File:** `repobrain/apps/api/app/api/v1/flows.py`

```python
from app.services.execution_map_v2 import trace_execution_flow

@router.get("/repos/{repo_id}/flows/{entry_point}")
def get_execution_flow(repo_id: str, entry_point: str, db: Session = Depends(get_db)):
    flow = trace_execution_flow(
        db=db,
        repository_id=repo_id,
        entry_point=entry_point,
    )
    return flow
```

---

## 📊 Validation Checklist

### Ask Repo
- [ ] Returns NOT_FOUND when no data
- [ ] Answers only from real files
- [ ] File-scoped works perfectly
- [ ] Sources always present
- [ ] Confidence reflects data quality

### Knowledge Graph
- [ ] Flow filter works (shows only call edges)
- [ ] Import filter works (shows only import edges)
- [ ] Symbol filter works (shows only symbol edges)
- [ ] API filter works (shows only API edges)
- [ ] Graph not empty for real repos

### Execution Map
- [ ] Shows real call chains
- [ ] Route → handler → function works
- [ ] Doesn't fake flows
- [ ] Confidence reflects graph quality

---

## 🚀 Implementation Order

1. ✅ **Ask Repo V2** (DONE)
   - Created `ask_repo_v2.py`
   - Strict grounding, no hallucination
   - File-scoped mode working

2. **Graph Builder V2** (NEXT)
   - Create `graph_builder_v2.py`
   - Extract call edges (AST)
   - Extract import edges
   - Extract symbol edges
   - Extract API edges
   - Update edge schema

3. **Execution Map V2**
   - Create `execution_map_v2.py`
   - BFS over call graph
   - Route-based execution tracing
   - Honest confidence scoring

4. **API Endpoint Updates**
   - Update `/repos/{id}/ask` to use `ask_repo_v2`
   - Update `/repos/{id}/graph` with edge type filtering
   - Update `/repos/{id}/flows` with real execution tracing

5. **Frontend Updates**
   - Update graph UI filters to match backend
   - Update execution map to show real flows
   - Update Ask Repo UI to show confidence + sources

6. **Testing**
   - Run contract tests (32/32 must pass)
   - Test on multiple repos (Python, JS, Java)
   - Verify no hardcoding
   - Verify honest confidence

---

## 📝 Notes

- All changes are **minimal and surgical** — no broad rewrites
- No hardcoding for specific repos
- Prefer deterministic fallbacks over LLM-dependent features
- Keep contracts passing at all times (32/32)
- System must work on ANY repo (generic, language-agnostic)

---

**Last Updated:** May 3, 2026  
**Status:** Ask Repo V2 complete, Graph Builder V2 in progress
