# Quick Start — Testing Graph Builder V2

**Date:** May 3, 2026

---

## 🚀 QUICK START

### 1. Start the Stack

```bash
cd repobrain
make up
```

Wait for all services to start (API, Postgres, Redis, Celery, etc.)

### 2. Get a Repository ID

**Option A: Use existing repo**
```bash
# List all repos
curl http://localhost:8000/api/v1/repos | jq '.[] | {id, name}'
```

**Option B: Index a new repo**
```bash
# Index a Python repo (e.g., FastAPI project)
curl -X POST http://localhost:8000/api/v1/repos \
  -H "Content-Type: application/json" \
  -d '{
    "repo_url": "https://github.com/user/repo",
    "provider": "github"
  }'
```

### 3. Run Graph Builder V2 Test

```bash
# Replace <repo_id> with actual repo ID
python3 repobrain/scripts/test_graph_builder_v2.py <repo_id>
```

**Example:**
```bash
python3 repobrain/scripts/test_graph_builder_v2.py 760b1d2a-4414-42e1-ac7e-1167bc0687cd
```

---

## 📊 EXPECTED OUTPUT

### Test 1: Trigger Graph Sync
```
TEST 1: Trigger Graph Sync (V2)
--------------------------------------------------------------------------------
✅ Graph sync completed (synchronous)
   Total files: 42
   Call edges: 15
   Import edges: 27
   Symbol edges: 8
   API edges: 5
   Total edges: 55
```

### Test 2: Get Graph (filter=all)
```
TEST 2: Get Graph (filter=all)
--------------------------------------------------------------------------------
✅ Graph retrieved
   Nodes: 20
   Edges: 35
   Filter: all
   Filter legend: All edges (imports, calls, symbols, API)

   Edge type distribution:
     - import: 15
     - from_import: 12
     - call: 5
     - api: 2
     - uses_symbol: 1
```

### Test 3: Get Graph (filter=flow)
```
TEST 3: Get Graph (filter=flow)
--------------------------------------------------------------------------------
✅ Graph retrieved
   Nodes: 10
   Edges: 5
   Filter: flow
   Filter legend: Execution flow (function calls)

   Edge types present: {'call'}
   ✅ Correct: Only call edges present
```

### Test 4-6: Other Filters
Similar output for `imports`, `symbols`, and `api` filters.

---

## ✅ SUCCESS CRITERIA

### Graph Sync
- ✅ Returns edge counts by type
- ✅ Call edges > 0 (for Python repos with function calls)
- ✅ Import edges > 0 (for repos with imports)
- ✅ No errors in logs

### Filter: All
- ✅ Returns all edge types
- ✅ Edge type distribution shows multiple types
- ✅ No duplicate edges

### Filter: Flow
- ✅ Returns only `call` edges
- ✅ No other edge types present
- ✅ Nodes are connected by call relationships

### Filter: Imports
- ✅ Returns only `import`, `from_import`, `require` edges
- ✅ No other edge types present

### Filter: Symbols
- ✅ Returns only `symbol`, `uses_symbol` edges
- ✅ May be empty if no shared symbols

### Filter: API
- ✅ Returns only `api`, `route_to_service` edges
- ✅ May be empty if no API routes (FastAPI/Flask)

---

## 🔍 DEBUGGING

### No Call Edges?

**Possible Causes:**
1. Repo has no function calls (unlikely)
2. Python parser not extracting calls correctly
3. Calls are to external libraries (not resolved to files)

**Check:**
```bash
# Check if files have content
curl http://localhost:8000/api/v1/repos/<repo_id>/files | jq '.[] | {path, language, parse_status}'

# Check if symbols exist
curl http://localhost:8000/api/v1/repos/<repo_id>/symbols | jq 'length'
```

### No Import Edges?

**Possible Causes:**
1. Repo has no imports (unlikely)
2. Import resolution failing

**Check:**
```bash
# Check dependency edges in database
curl http://localhost:8000/api/v1/repos/<repo_id>/graph/data?edge_types=import,from_import | jq '.edges | length'
```

### No API Edges?

**Possible Causes:**
1. Repo is not a FastAPI/Flask project
2. API routes not detected (decorators not standard)

**Expected:**
- FastAPI repos: Should have API edges
- Flask repos: Should have API edges
- Django repos: TODO (not implemented yet)
- Non-web repos: No API edges (expected)

### Graph Sync Fails?

**Check Logs:**
```bash
# Check API logs
docker logs repobrain-api-1

# Check Celery logs
docker logs repobrain-celery-1
```

**Common Issues:**
- File content not loaded (check `file.content` is not None)
- Syntax errors in Python files (check `parse_status`)
- Database connection issues

---

## 🧪 MANUAL TESTING

### Test Call Edge Extraction

**Create a test file:**
```python
# test_calls.py
def helper():
    pass

def main():
    helper()  # Should create call edge: main → helper
```

**Expected:**
- 1 call edge: `main` → `helper`

### Test Import Edge Extraction

**Create test files:**
```python
# utils.py
def utility():
    pass

# main.py
from utils import utility  # Should create from_import edge
```

**Expected:**
- 1 from_import edge: `main.py` → `utils.py`

### Test API Edge Extraction

**Create test file:**
```python
# api.py
from fastapi import FastAPI

app = FastAPI()

@app.get("/users")  # Should create api edge
def get_users():
    pass
```

**Expected:**
- 1 api edge: `/users` → `get_users`
- 1 route_to_service edge: `/users` → `get_users`

---

## 📝 NEXT STEPS AFTER TESTING

### If Tests Pass ✅

1. **Frontend Integration**
   - Update graph UI to use `filter` parameter
   - Map filter buttons to backend values
   - Test on production repos

2. **Language Support**
   - Enhance JavaScript call extraction (use proper parser)
   - Add TypeScript support
   - Enhance Java call extraction

3. **Execution Map V2**
   - Implement BFS over call graph
   - Implement route-based execution tracing
   - Update flows endpoint

### If Tests Fail ❌

1. **Debug Edge Extraction**
   - Check parser output
   - Verify AST traversal
   - Check target file resolution

2. **Check Database**
   - Verify edges are saved
   - Check for duplicates
   - Validate edge types

3. **Review Logs**
   - Check for errors
   - Verify file content loaded
   - Check parse status

---

## 🆘 TROUBLESHOOTING

### "Repository not found"
```bash
# Verify repo exists
curl http://localhost:8000/api/v1/repos/<repo_id>
```

### "No files found"
```bash
# Trigger indexing
curl -X POST http://localhost:8000/api/v1/repos/<repo_id>/index
```

### "No edges found"
```bash
# Trigger graph sync
curl -X POST http://localhost:8000/api/v1/repos/<repo_id>/graph/sync
```

### "Celery not available"
- Graph sync will run synchronously (slower but works)
- Check Celery container is running: `docker ps | grep celery`

---

## 📚 DOCUMENTATION

- **Full Documentation:** `repobrain/GRAPH_BUILDER_V2_INTEGRATION.md`
- **System Rebuild Plan:** `repobrain/SYSTEM_REBUILD_PLAN.md`
- **Context Transfer:** `repobrain/CONTEXT_TRANSFER_SUMMARY.md`

---

**Last Updated:** May 3, 2026

