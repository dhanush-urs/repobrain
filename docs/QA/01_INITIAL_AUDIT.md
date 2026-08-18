# RepoBrain — Full Codebase Audit Report
**Date:** 2026-08-11  
**Auditor:** Antigravity (automated + executed verification)  
**Scope:** Full stack — backend, frontend, API routes, DB models, LLM providers, agents, retrieval, conversation state  

---

## Executive Summary

The codebase is architecturally ambitious but contains several critical weaknesses that prevent it from being production-reliable:

1. **Conversation context is client-side only** — the DB models for `ChatSession`/`ChatMessage` exist but are **never used** by any API route.
2. **ContextResolver has a logic gap** — "What kind of game is it?" **with history** now resolves pronouns correctly, but **without history** (first session load) it falls back to raw semantic_qa which works. The issue is the query rewrite produces `"What kind of game is the repository?"` which classifies as `semantic_qa` not `REPO_SUMMARY` — so the repository context pack is not loaded.
3. **3 duplicate blueprint service files** (`blueprint_service.py`, `blueprint_service_new.py`, `blueprint_service_original.py`) — 276KB of code, unclear which is active.
4. **`gemma3:12b` hardcoded in 5 places** after `.env` was changed to `gemma3:4b`.
5. **462 `except Exception` / bare except handlers** — most are catch-all swallowers.
6. **`rag_service.py` is 7,152 lines** — a single God file handling all retrieval, ranking, synthesis, graph expansion, fallbacks, and prompt building.
7. **`ORBITAL-FALL` repo correctly detected as JavaScript but `framework` field is empty** — framework detection not persisted back to the repository record.
8. **`repoType` = "Developer Tooling"** for a 2D game repo — domain detection is wrong.
9. **`ChatSession`/`ChatMessage` DB models imported but never used** in any API endpoint.
10. **No server-side conversation storage** — every page refresh loses context.

---

## Section 1: Architecture Overview

### Backend (FastAPI + Celery + PostgreSQL + pgvector + Neo4j + Redis)

| Layer | Files | Status |
|-------|-------|--------|
| API routes | 90 route handlers across 20 files | ✅ Functional |
| Services | 43 service files (several duplicates) | ⚠️ Duplicates present |
| Agents | v1 (8 files) + v2 (10 files) | ⚠️ v1 may be stale |
| LLM providers | `providers.py` | ⚠️ Hardcoded fallback model name |
| DB models | 27 models | ⚠️ ChatSession unused |
| Parsers | 16 files | ✅ Generally good |
| Workers | 8 Celery task files | ✅ Functional |
| RAG/Retrieval | `rag_service.py` (7152 lines!) | 🚨 God file |

### Frontend (Next.js + TypeScript)

| Component | Status |
|-----------|--------|
| AskRepoForm | ⚠️ History tracking added but no UI display of history |
| Overview | ⚠️ Framework field is empty even when detected |
| Graph | Unknown — not tested |
| Agents | Unknown — not tested |
| Ask Repo | ⚠️ History only lives in React state (lost on refresh) |

---

## Section 2: Critical Issues (MUST FIX)

### CRIT-1: Context Resolution Produces Correct Rewrite But Wrong Classification

**Severity:** CRITICAL  
**Impact:** Follow-up questions fail to retrieve repository-level context  

**Root Cause:**
```
User asks: "What kind of game is it?"  
ContextResolver rewrites to: "What kind of game is the repository?"  
QueryClassifier classifies as: semantic_qa  
Result: Vector search only — no repository summary context pack loaded  
```

The problem is `QueryClassifier._classify_body()` checks for REPO_SUMMARY phrases like:
- `"what does this repo do"`, `"explain this project"` etc.
- It also checks `_REPO_INTENT_WORDS` = `{"what does it do", "explain the", ...}`

But **"What kind of game is the repository?"** matches NONE of these exactly. It needs a broader catch:
- "What kind of X is the repository" should match REPO_SUMMARY  
- "What X does the repository use" should match REPO_SUMMARY  

**Fix needed:** Extend `_REPO_SUMMARY_PHRASES` and `_REPO_SCOPE_WORDS` detection to catch `"kind of"`, `"type of"` questions + any question ending in "...is the repository?".

---

### CRIT-2: `gemma3:12b` Hardcoded as Default (5 Locations)

**Severity:** CRITICAL  
**Impact:** If `OLLAMA_MODEL` is not set, falls back to gemma3:12b which is not installed  

**Locations:**
- `apps/api/app/llm/providers.py:206` → `self._model_name = settings.OLLAMA_MODEL or "gemma3:12b"`
- `apps/api/app/llm/providers.py:281` → `model = settings.OLLAMA_MODEL or "gemma3:12b"`
- `apps/api/app/llm/providers.py:295` → comment references `"gemma3:12b"`
- `apps/api/app/llm/providers.py:344` → `model = settings.OLLAMA_MODEL or "gemma3:12b"`
- `apps/api/app/api/v1/search.py:54` → `model_name = settings.OLLAMA_MODEL or "gemma3:12b"`

**Fix needed:** Replace all hardcoded `"gemma3:12b"` defaults with `"gemma3:4b"` since that is the installed model.

---

### CRIT-3: Conversation State is Client-Side Only

**Severity:** CRITICAL  
**Impact:** Page refresh loses all conversation context. Multi-tab loses context. No server-side persistence.

**Evidence:**
- `ChatSession` and `ChatMessage` DB models exist (imported in `db/__init__.py`) but **no API endpoint creates or reads them**.
- `AskRepoForm.tsx` uses `useState` for history — **destroyed on page reload**.
- History is passed in the request body — client is the source of truth.

**Fix needed:** Either:
- (A) Use `ChatSession`/`ChatMessage` models properly with a session ID in the API
- (B) Keep client-side history but use sessionStorage/localStorage for persistence
- Option B is simpler and keeps the UI unchanged

---

### CRIT-4: `rag_service.py` God File (7,152 Lines)

**Severity:** HIGH  
**Impact:** Unmaintainable, untestable, impossible to audit, 462 broad exception handlers  

**Contents of the single file:**
- Query classification (QueryClassifier)  
- Query intent definitions (QueryIntent, QueryMode)
- Symbol extraction
- Retrieval probes
- Hybrid search
- Graph expansion
- Evidence reranking
- LLM synthesis
- Fallback logic
- Repo summary synthesis
- Flow context synthesis
- Context compression
- Confidence scoring
- Citation building

This should be at minimum 10 separate files.

---

### CRIT-5: 3 Duplicate Blueprint Service Files

**Severity:** HIGH  
**Impact:** Unclear which is canonical. Dead code consuming 276KB. Risk of using wrong one.

| File | Lines | Size |
|------|-------|------|
| `blueprint_service.py` | 2,470 | 128KB |
| `blueprint_service_new.py` | 3,114 | 147KB |
| `blueprint_service_original.py` | 2,034 | 93KB |

**Which is active?** API route imports `blueprint_service.py` (need to verify).

---

## Section 3: High Issues

### HIGH-1: `framework` Field Empty in Repository Record

**Evidence:** `ORBITAL-FALL` repo has `"framework": ""` in the API response despite overview-insights detecting JavaScript + CSS frameworks.

**Root Cause:** `overview_insights_service.py` computes stack data but does NOT persist `framework` back to the `Repository` table. The `framework` field in `repositories` is only set during initial ingestion parsing.

---

### HIGH-2: `repoType` Incorrect for Game Repository

**Evidence:** `ORBITAL-FALL` (a 2D game) classified as `"repoType": "Developer Tooling"`. This is wrong.

**Root Cause:** Domain detection does not have a "game" category that matches vanilla JS + HTML Canvas patterns.

---

### HIGH-3: No History Display in Frontend

**Evidence:** The history is tracked in React state and sent to the API, but the UI only shows the LATEST question/answer. The user has no visibility into the conversation history, and no way to know context is being maintained.

---

### HIGH-4: Resolved Query "What kind of game is the repository?" Routes to `semantic_qa`

**Evidence:** Both `"What kind of game is the repository?"` and `"explain what the repository does"` classify as `{'mode': 'general', 'intent': 'semantic_qa'}`.

The second one especially should route to REPO_SUMMARY intent since "explain what the repository does" clearly matches the pattern `"explain the"` in `_REPO_INTENT_WORDS`.

Wait — checking: `"_REPO_INTENT_WORDS"` includes `"explain the"`, but the query is `"explain what the repository does"` — "explain the" IS present as a substring... let me re-examine.

Actually: the check is `any(phrase in q for phrase in _REPO_INTENT_WORDS)` where `q = question.lower()`. The phrase `"explain the"` SHOULD match `"explain what the repository does"` since `"explain the"` is NOT a substring of `"explain what the repository does"` — "explain" is followed by "what", not "the".

This is the classification gap.

---

### HIGH-5: 462 Bare `except Exception` Handlers

Many exceptions are silently swallowed with only a `logger.debug`. This means:
- Failures in retrieval go unnoticed
- LLM generation failures cause silent fallbacks
- Graph expansion failures are hidden
- Result: incorrect "Not found" responses with no diagnosis

---

### HIGH-6: Concurrent Ollama Request Protection is Lock-Based

**Evidence:** `_ollama_concurrency_lock.acquire(timeout=30.0)` — if more than one request comes in, it blocks for 30 seconds then raises `TimeoutError`.

**Problem:** The worker process may have multiple threads. The lock is process-local (not distributed). Multiple Docker workers could simultaneously hit Ollama.

---

## Section 4: Medium Issues

### MED-1: `rag_service.py` `_build_repo_understanding_context` May be Slow

Contains multiple DB queries inside a function called on every REPO_SUMMARY query. No caching.

### MED-2: No Retrieval Metrics / Observability

There is no way to know:
- What queries are being made to vector search
- What the top-k scores were
- Why a particular fallback was triggered
- What the retrieval recall is

### MED-3: `ask_repo_v2.py` and `rag_service.py` Both Have `ask_repo` Methods

Two separate implementations exist. `ask_repo_v2_service` is used for the `/ask/v2` endpoint. `rag_service` is used for the `/ask` endpoint. This creates divergent behavior.

### MED-4: Frontend Does Not Show Which Retrieval Source Was Used

The `debug_trace` field is returned but not displayed. Users cannot understand why an answer was generated or what evidence supports it.

### MED-5: Graph Search (Neo4j) Partially Integrated

Neo4j is running but its integration into Ask Repo retrieval is conditional and wrapped in try/except blocks that silently fail.

---

## Section 5: Low Issues

### LOW-1: `scripts/doctor.sh` — Unknown State

Not reviewed. Should verify this actually checks all required dependencies.

### LOW-2: Missing Content-Type Validation on Webhook Endpoint

### LOW-3: Ollama Health Cache TTL (30s) May Cause False Negatives

If Ollama restarts, the 30s cache will continue returning the stale health status.

### LOW-4: `tests/ground_truth/` Directory Does Not Exist

No automated regression corpus for multiple repositories.

---

## Section 6: What Is Actually Working Well

- ✅ Ollama + Gemma 3 4B integration **works** for first questions
- ✅ QueryClassifier correctly routes REPO_SUMMARY for direct phrasing
- ✅ ContextResolver correctly rewrites pronouns (produces right resolved string)  
- ✅ Previous evidence is re-injected for follow-up queries
- ✅ Confidence scoring is evidence-based (`_compute_answer_confidence`)  
- ✅ Hallucination guard (token overlap check) is in place
- ✅ Ingestion pipeline (5 stages) appears to work
- ✅ pgvector embedding + hybrid search functional
- ✅ Docker stack (postgres, redis, neo4j, api, worker, web) all running healthy
- ✅ API returns 200 and structured responses
- ✅ Citation format includes file_path, start_line, end_line
- ✅ Evidence-breakdown in confidence data is calculated, not random
- ✅ All 4 context_resolver tests pass
- ✅ Ollama health check properly returns `ready` / `model_missing` / `unavailable`

---

## Section 7: Immediate Fix Priorities

Priority 1 (Before ground-truth testing):
1. Fix QueryClassifier to catch resolved follow-up queries → REPO_SUMMARY
2. Fix all hardcoded `gemma3:12b` → `gemma3:4b`
3. Persist conversation history in sessionStorage (localStorage fallback)

Priority 2 (For ground-truth test corpus):
4. Add 10 test repositories + ground truth JSON files
5. Create test runner script

Priority 3 (After corpus tests):
6. Fix `framework` field persistence to repository record
7. Fix domain detection for game repositories
8. Display conversation history in UI

---

## Appendix: Files Inspected

- `apps/api/app/services/rag_service.py` (7152 lines)
- `apps/api/app/services/context_resolver.py` (54 lines)
- `apps/api/app/llm/providers.py` (408 lines)
- `apps/api/app/llm/prompt_builder.py` (357 lines)
- `apps/api/app/api/v1/search.py` (989 lines)
- `apps/api/app/schemas/search.py` (103 lines)
- `apps/api/app/db/models/chat_session.py`
- `apps/api/app/db/models/chat_message.py`
- `apps/api/app/services/context_resolver.py`
- `apps/api/app/agents/v2/` (10 files)
- `apps/api/app/agents/` (8 v1 files)
- `apps/web/components/forms/AskRepoForm.tsx`
- All test files in `apps/api/tests/`
- `.env` configuration

---

## Appendix: Live API Tests Run

| Test | Result |
|------|--------|
| `GET /api/v1/health` | ✅ 200 ok |
| `GET /api/v1/llm/health` | ✅ gemma3:4b ready, 4572ms |
| `GET /api/v1/repos` | ✅ 2 repos returned |
| Ask Turn 1 — "What is this repo about?" | ✅ gemini_synthesized, 5 citations |
| Ask Turn 2 WITH history — "What kind of game is it?" | ✅ gemini_synthesized (works!) |
| Ask Turn 2 WITHOUT history — "What kind of game is it?" | ✅ Works (semantic search finds game context) |
| ContextResolver("What kind of game is it?", history) | ✅ Resolved to "What kind of game is the repository?" |
| QueryClassifier("What kind of game is the repository?") | ⚠️ Routes to `semantic_qa` NOT `repo_summary` |
| QueryClassifier("explain what the repository does") | ⚠️ Routes to `semantic_qa` NOT `repo_summary` |
| ChatSession/ChatMessage usage in API routes | ❌ NOT USED anywhere |
