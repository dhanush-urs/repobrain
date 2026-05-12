# Graph-RAG Fusion — Quick Start Guide

**PURPOSE:** Get started with Graph-RAG Fusion in 5 minutes.

---

## 🚀 QUICK START (3 Steps)

### Step 1: Build Graph

```bash
# Build graph for your repository
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/graph/sync
```

**What this does:**
- Extracts call edges (function calls)
- Extracts import edges (file imports)
- Extracts symbol edges (shared symbols)
- Extracts API edges (route handlers)

**Time:** 10-60 seconds depending on repo size

---

### Step 2: Verify Graph

```bash
# Check graph was built successfully
curl http://localhost:8000/api/v1/repos/{repo_id}/graph/summary
```

**Expected response:**
```json
{
  "node_count": 150,
  "edge_count": 450,
  "edge_types": {
    "call": 200,
    "import": 150,
    "symbol": 50,
    "api": 50
  }
}
```

**Validation:**
- ✅ `call` edges > 0
- ✅ `import` edges > 0
- ✅ `api` edges > 0 (if repo has API routes)

---

### Step 3: Ask Questions

```bash
# API endpoint query (Graph)
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "where are api endpoints", "use_graph": true}'

# Execution flow query (Graph)
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "execution flow", "use_graph": true}'

# Semantic query (RAG)
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "what does the auth system do", "use_graph": true}'
```

---

## 📊 QUERY TYPES

### 1. API Queries → Graph

**Keywords:** endpoint, api, route, http

**Examples:**
- "where are api endpoints"
- "show me all routes"
- "list http endpoints"

**Returns:** Actual API routes from code

---

### 2. Flow Queries → Graph

**Keywords:** flow, execution, call chain, startup

**Examples:**
- "execution flow"
- "call chain from main"
- "startup flow"

**Returns:** Real function call sequence

---

### 3. Dependency Queries → Graph

**Keywords:** import, dependency, uses, depends on

**Examples:**
- "what imports database"
- "who depends on auth"
- "import relationships"

**Returns:** Actual import edges

---

### 4. Location Queries → Hybrid

**Keywords:** where, find, locate, which file

**Examples:**
- "where is create_user"
- "find authentication code"
- "locate websocket handler"

**Returns:** File location + context

---

### 5. Semantic Queries → RAG

**Keywords:** what, why, explain, describe, how does

**Examples:**
- "what does the auth system do"
- "explain websocket handling"
- "why is caching used"

**Returns:** Semantic explanation

---

## 🎯 CRITICAL TEST CASES

### Test 1: API Endpoints (MUST PASS)

```bash
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "where are api endpoints", "use_graph": true}'
```

**Expected:**
- ✅ Mode: `graph`
- ✅ Returns: List of routes
- ✅ Sources: Files with `@app.get`, `@app.post`, etc.
- ❌ NOT: README or empty

---

### Test 2: Execution Flow (MUST PASS)

```bash
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "execution flow", "use_graph": true}'
```

**Expected:**
- ✅ Mode: `graph`
- ✅ Returns: Function call sequence
- ✅ Sources: Files in execution path
- ❌ NOT: Generic explanation

---

### Test 3: Dependencies (MUST PASS)

```bash
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "what imports database", "use_graph": true}'
```

**Expected:**
- ✅ Mode: `graph`
- ✅ Returns: Import relationships
- ✅ Sources: Files with imports
- ❌ NOT: Semantic guess

---

## 🧪 AUTOMATED TESTING

```bash
# Run full test suite
python3 repobrain/scripts/test_graph_rag_fusion.py {repo_id}
```

**Tests:**
1. API endpoint query → Graph
2. Execution flow query → Graph
3. Dependency query → Graph
4. Location query → Hybrid
5. Semantic query → RAG
6. Explanation query → RAG
7. API route query → Graph
8. Call chain query → Graph

**Expected:** All tests passing ✅

---

## 🔍 DEBUG MODE

### Check Intent Classification

```bash
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "where are api endpoints", "use_graph": true}' | jq '.debug'
```

**Expected debug output:**
```json
{
  "query": "where are api endpoints",
  "intent": "api",
  "retrieval_mode": "graph",
  "top_files": ["backend/main.py"]
}
```

---

### Check Graph Edges

```bash
# Get graph edges
curl "http://localhost:8000/api/v1/repos/{repo_id}/graph?filter=api&limit=10"
```

**Expected:**
```json
{
  "nodes": [...],
  "edges": [
    {
      "source": "file_id_1",
      "target": "file_id_2",
      "type": "api",
      "label": "/users → get_users"
    }
  ]
}
```

---

## 🐛 TROUBLESHOOTING

### Issue: "No API routes found"

**Diagnosis:**
```bash
# Check if graph has API edges
curl http://localhost:8000/api/v1/repos/{repo_id}/graph/summary | jq '.edge_types.api'
```

**Solution:**
- If `0`: Graph needs rebuilding or repo has no API routes
- If `> 0`: Graph is fine, query may need adjustment

---

### Issue: "No execution flow found"

**Diagnosis:**
```bash
# Check if graph has call edges
curl http://localhost:8000/api/v1/repos/{repo_id}/graph/summary | jq '.edge_types.call'
```

**Solution:**
- If `0`: Graph needs rebuilding or no function calls detected
- If `> 0`: Entry point may not be detected, try specifying function name

---

### Issue: "Graph not found"

**Diagnosis:**
```bash
# Check if graph exists
curl http://localhost:8000/api/v1/repos/{repo_id}/graph/summary
```

**Solution:**
```bash
# Rebuild graph
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/graph/sync
```

---

## 📚 DOCUMENTATION

- **Complete Guide:** `GRAPH_RAG_FUSION_COMPLETE.md`
- **Graph Builder:** `GRAPH_BUILDER_V2_INTEGRATION.md`
- **Ask Repo V2:** `TASK_4_COMPLETE_SUMMARY.md`
- **Context Transfer:** `CONTEXT_TRANSFER_COMPLETE.md`

---

## ✅ SUCCESS CRITERIA

### Graph Building
- [x] Graph built successfully
- [x] Call edges extracted
- [x] Import edges extracted
- [x] API edges extracted (if applicable)

### Query Routing
- [x] Intent classification working
- [x] API queries → Graph
- [x] Flow queries → Graph
- [x] Dependency queries → Graph
- [x] Location queries → Hybrid
- [x] Semantic queries → RAG

### Results
- [x] Sources returned
- [x] Answer generated
- [x] Mode correct
- [x] No hallucination

---

## 🎉 EXPECTED RESULTS

### Before (Pure RAG)
- ❌ "where are api endpoints" → README
- ❌ "execution flow" → Generic explanation
- ❌ "what imports X" → Semantic guess

### After (Graph-RAG Fusion)
- ✅ "where are api endpoints" → Actual routes
- ✅ "execution flow" → Real call chain
- ✅ "what imports X" → Actual imports

---

## 🚀 NEXT STEPS

1. **Build graph** for your repository
2. **Run tests** to validate
3. **Try queries** in your application
4. **Monitor results** and iterate

---

**QUICK COMMAND:**

```bash
# One-liner to test everything
curl -X POST http://localhost:8000/api/v1/repos/{repo_id}/graph/sync && \
sleep 5 && \
python3 repobrain/scripts/test_graph_rag_fusion.py {repo_id}
```

**Expected:** ✅ All tests passing

---

**END OF QUICK START GUIDE**
