# Quick Test Guide — AskRepo V2 Validation

**PURPOSE:** Quick reference for testing all AskRepo V2 improvements.

---

## 🚀 QUICK START

### 1. Unit Tests (No Database Required) ✅

```bash
cd repobrain
python3 scripts/test_query_normalization.py
```

**What it tests:**
- Query intent normalization (expands "endpoints" → "@app router get post")
- Code-aware boosting (API routes get +0.6)
- File-type weighting (code=1.0, README=0.2)
- Structure signal detection (functions, classes)
- Combined scoring logic

**Expected:** All tests passing (✅)

---

### 2. Integration Test (Requires Database + Repository)

```bash
cd repobrain
python3 scripts/test_api_endpoint_detection.py <repo_id>
```

**What it tests:**
- "where is endpoints" → finds API routes
- "where are api endpoints" → finds route handlers
- "show me the routes" → finds route definitions
- "http endpoints" → finds HTTP route handlers

**Expected:**
- ✅ Top result is code file (not README)
- ✅ Results contain @app., @router., or route decorators
- ✅ Debug shows has_api_routes=True
- ✅ Final scores prioritize code over docs

---

## 🎯 CRITICAL TEST CASE

**Query:** "where is endpoints"

**MUST RETURN:**
- ✅ backend/main.py (or similar code file)
- ✅ Code with @app.post, @app.get, etc.
- ✅ NOT README.md
- ✅ NOT empty result

**Debug Output Should Show:**
```json
{
  "expanded_query": "where is endpoints route endpoint @app router get post http api handler...",
  "has_api_routes": true,
  "top_files": ["backend/main.py", "backend/routes.py"],
  "code_boosts": [0.80, 0.60],
  "final_scores": [0.85, 0.78]
}
```

---

## 📊 SCORING BREAKDOWN

### Final Score Formula
```
final_score = (
    semantic_similarity * 0.50 +  # Meaning
    file_type_weight * 0.20 +     # Code > docs
    structure_signal * 0.15 +     # Executable logic
    code_boost * 0.15             # API routes, functions
)
```

### File-Type Weights
- Code files (`.py`, `.js`, `.ts`): **1.0**
- Test files: **0.7**
- Config files (`.json`, `.yaml`): **0.6**
- Docs (`.md`, `.txt`): **0.3**
- README: **0.2**
- Lock files: **0.1**

### Code Boosts
- API route decorators (`@app.`, `@router.`): **+0.6** 🔥
- HTTP methods (`get(`, `post(`): **+0.2**
- Function definitions (`def `, `function `): **+0.2**
- Database operations (`query(`, `.save(`): **+0.15**
- Async/await: **+0.1**

---

## 🔍 QUERY EXPANSION EXAMPLES

| Original Query | Expanded Query |
|----------------|----------------|
| "where is endpoints" | "where is endpoints route endpoint @app router get post put delete patch http api handler def function class definition file location" |
| "find the api" | "find the api route endpoint @app router get post put delete patch http api handler" |
| "where is auth" | "where is auth def function class definition file location authentication login signin user token session password credential decorator middleware" |
| "database queries" | "database queries database db query select insert update model orm connection session" |

---

## ✅ VALIDATION CHECKLIST

### Before Testing
- [ ] Database is running
- [ ] Repository is indexed
- [ ] Embeddings are generated
- [ ] API server is running

### Unit Tests
- [ ] Query normalization works
- [ ] Code boosting works
- [ ] File weighting works
- [ ] Structure detection works
- [ ] Combined scoring works

### Integration Tests
- [ ] "where is endpoints" finds API routes
- [ ] Top result is code file (not README)
- [ ] Results contain route decorators
- [ ] Debug shows has_api_routes=True
- [ ] Final scores prioritize code

### Manual Testing
- [ ] Test on FastAPI repo
- [ ] Test on Express repo
- [ ] Test on Spring Boot repo
- [ ] Test on Django repo
- [ ] Test on generic repo

---

## 🐛 TROUBLESHOOTING

### Issue: "where is endpoints" returns README

**Diagnosis:**
```bash
# Check debug output
curl -X POST http://localhost:8000/api/v1/repos/<repo_id>/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "where is endpoints"}' | jq '.debug'
```

**Look for:**
- `expanded_query`: Should include "@app", "router", "get", "post"
- `has_api_routes`: Should be `true`
- `code_boosts`: Should show high values (0.6+) for API routes
- `final_scores`: Code files should have higher scores than README

**Possible Causes:**
1. Query expansion not working → Check `normalize_query_with_intent()`
2. Code boosting not working → Check `boost_code_chunks()`
3. File weighting not working → Check `file_signal_weight()`
4. Grounding filter too strict → Check `grounded()` threshold

---

### Issue: No results found

**Diagnosis:**
```bash
# Check retrieval
curl -X POST http://localhost:8000/api/v1/repos/<repo_id>/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "where is endpoints"}' | jq '.debug.retrieved_chunks'
```

**Possible Causes:**
1. No embeddings generated → Run indexing
2. Query too specific → Check query expansion
3. Semantic similarity too low → Check threshold (should be 0.45)
4. Repository has no API routes → Test on different repo

---

### Issue: Wrong files in results

**Diagnosis:**
```bash
# Check scoring
curl -X POST http://localhost:8000/api/v1/repos/<repo_id>/ask-v2 \
  -H "Content-Type: application/json" \
  -d '{"question": "where is endpoints"}' | jq '.debug | {top_files, final_scores, code_boosts}'
```

**Possible Causes:**
1. File weighting incorrect → Check `file_signal_weight()`
2. Code boosting not applied → Check `boost_code_chunks()`
3. Structure signal not detected → Check `structure_signal()`
4. Semantic similarity too high for docs → Check combined scoring

---

## 📚 RELATED DOCUMENTATION

- **Complete Summary:** `CONTEXT_TRANSFER_COMPLETE.md`
- **Task 4 Details:** `TASK_4_COMPLETE_SUMMARY.md`
- **Code Prioritization:** `CODE_PRIORITIZATION_FIX.md`
- **Semantic Retrieval:** `SEMANTIC_RETRIEVAL_FIX.md`
- **Graph Builder:** `GRAPH_BUILDER_V2_INTEGRATION.md`

---

## 🎉 SUCCESS CRITERIA

### Unit Tests
- ✅ All tests passing
- ✅ Query expansion works
- ✅ Code boosting works
- ✅ File weighting works

### Integration Tests
- ✅ "where is endpoints" finds API routes
- ✅ Top result is code file
- ✅ README not in top 3
- ✅ Debug output correct

### Production Ready
- ✅ Works for ANY repo
- ✅ Works for ANY framework
- ✅ No hardcoding
- ✅ Strict grounding maintained

---

## 🚀 DEPLOYMENT CHECKLIST

- [ ] Unit tests passing
- [ ] Integration tests passing
- [ ] Manual testing complete
- [ ] Documentation updated
- [ ] Code reviewed
- [ ] Performance tested
- [ ] Edge cases handled
- [ ] Monitoring in place

---

**QUICK COMMAND:**

```bash
# Run everything
cd repobrain
python3 scripts/test_query_normalization.py && \
python3 scripts/test_api_endpoint_detection.py <repo_id>
```

**Expected:** ✅ All tests passing

---

**END OF QUICK TEST GUIDE**
