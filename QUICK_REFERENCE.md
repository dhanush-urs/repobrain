# Quick Reference — RepoBrain Fixes

**Date:** May 3, 2026

---

## 🚀 QUICK START

```bash
# Start stack
cd repobrain && make up

# Test everything
python3 scripts/test_graph_builder_v2.py <repo_id>
python3 scripts/test_semantic_retrieval.py <repo_id>
python3 scripts/test_code_prioritization.py <repo_id>
```

---

## 🔧 WHAT WAS FIXED

### 1. Graph Builder V2
**Problem:** No call/symbol/API edges  
**Solution:** AST-based extraction  
**Result:** Real typed edges

### 2. Semantic Retrieval
**Problem:** Token overlap failed on natural language  
**Solution:** Cosine similarity of embeddings  
**Result:** "api endpoints" matches "@app.post"

### 3. Code Prioritization
**Problem:** README.md ranked higher than code  
**Solution:** File weight + structure signal  
**Result:** Code files rank first

---

## 📊 SCORING FORMULAS

### Graph Builder V2
```
UI Filter → Backend Edge Types
all       → * (no filter)
flow      → call
imports   → import, from_import, require
symbols   → symbol, uses_symbol
api       → api, route_to_service
```

### Semantic Retrieval
```
similarity = cosine_similarity(query_embedding, code_embedding)
grounded = similarity > 0.45 OR retrieval_score > 0.65
```

### Code Prioritization
```
final_score = semantic*0.60 + file_weight*0.25 + structure*0.15

File weights:
  Code (.py, .js, .ts):  1.0
  Tests:                 0.7
  Config:                0.6
  Docs (.md, .txt):      0.3
  README:                0.2
```

---

## ✅ VALIDATION

### Query: "where are api endpoints"

**Expected:**
- ✅ Top 3 results are code files (.py, .js, .ts)
- ✅ Shows actual route handlers (@app.post, @router.get)
- ❌ README.md NOT in top 3

**Test:**
```bash
python3 scripts/test_code_prioritization.py <repo_id>
```

---

## 📁 KEY FILES

### Services
- `ask_repo_v2.py` — Semantic + prioritization
- `graph_builder_v2.py` — Graph extraction

### Tests
- `test_graph_builder_v2.py`
- `test_semantic_retrieval.py`
- `test_code_prioritization.py`

### Docs
- `GRAPH_BUILDER_V2_INTEGRATION.md`
- `SEMANTIC_RETRIEVAL_FIX.md`
- `CODE_PRIORITIZATION_FIX.md`

---

## 🎯 SUCCESS CRITERIA

- ✅ NO HARDCODING (works for ANY repo)
- ✅ Natural language queries work
- ✅ Code files rank higher than docs
- ✅ Grounded results (no hallucination)
- ✅ File-scoped mode strict

---

**Full docs:** `FINAL_SESSION_SUMMARY.md`

