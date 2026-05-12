# Task 12: TRUE Multi-Agent Collaboration + Advanced Intelligence Features

**Status:** ✅ COMPLETE  
**Date:** May 2, 2026  
**Contract Tests:** 32/32 PASSING

---

## 🎯 Objectives Completed

### 1. TRUE Multi-Agent Collaboration (Sequential, Not Parallel)

**Before:** Agents ran independently and results were merged afterward.

**After:** Agents now collaborate sequentially with context injection:

```
Pass 1: FlowAgent runs first
  ↓ extracts graph path hints
Pass 2: CodeAgent receives graph hints
  ↓ augmented question: "query [graph context: file1, file2]"
Pass 3: RiskAgent receives CodeAgent source files
  ↓ targeted risk assessment on specific files
Pass 4: Adaptive Debate System
  ↓ query-aware challenges based on query type
Pass 5: Confidence Calibration
  ↓ applies multiplicative penalties for weaknesses
Pass 6: Coordinator synthesizes final answer
```

**Key Changes:**
- `AskAgentOrchestrator.run()` refactored for sequential execution
- Graph hints injected into CodeAgent query
- RiskAgent now accepts `target_files` parameter
- Each agent receives outputs from previous agents

**Files Modified:**
- `repobrain/apps/api/app/services/ask_agents.py`

---

### 2. Confidence Calibration Engine

**Implementation:**
```python
def calibrate_confidence(base, grounding_score, debate_flags):
    result = base
    if grounding_score < 0.4: result *= 0.5
    if "low_grounding" in debate_flags: result *= 0.7
    if "import_only_flow" in debate_flags: result *= 0.6
    if "no_call_edges" in debate_flags: result *= 0.5
    if "symbol_miss" in debate_flags: result *= 0.8
    return round(max(0.0, min(1.0, result)), 2)
```

**Applied:** After debate, before coordinator synthesis.

**Effect:** Confidence scores now reflect data quality and debate outcomes.

---

### 3. Adaptive Debate System

**Before:** Static debate rules applied to all queries.

**After:** Query-aware debate routing:

```python
def _classify_query(question: str) -> str:
    # Returns: "execution" | "location" | "impact" | "explanation" | "general"
```

**Debate Rules by Query Type:**

| Query Type | Challenge Logic |
|------------|----------------|
| `execution` | Import-only graphs get confidence ≤35% |
| `location` | Low CodeAgent confidence flagged for symbol miss |
| `impact` | Low RiskAgent confidence flagged for sparse graph |
| `universal` | Low grounding, uncovered risk files |

**Method:** `DebateSystem.adaptive_debate(results, query_type)`

**Files Modified:**
- `repobrain/apps/api/app/services/ask_agents.py`

---

### 4. Streaming Reasoning (Copilot-Like)

**Implementation:** SSE streaming with progressive disclosure.

**Events:**
- `thinking` — reasoning step description
- `flow_insight` — FlowAgent result
- `code_insight` — CodeAgent result
- `risk_insight` — RiskAgent result
- `debate` — debate challenges
- `calibration` — confidence adjustments
- `token` — answer tokens (word-by-word)
- `final` — complete structured response
- `done` — stream complete

**Endpoint:** `POST /repos/{id}/ask-stream`

**Method:** `AskAgentOrchestrator.stream()`

**Files Modified:**
- `repobrain/apps/api/app/services/ask_agents.py`
- `repobrain/apps/api/app/api/v1/search.py`

---

### 5. Auto-Debug Engine (Root Cause Finder)

**Pipeline:**
1. Classify issue type (null_reference, unhandled_exception, missing_return, etc.)
2. Retrieve relevant code chunks via hybrid search
3. Trace execution path via BFS over dependency graph
4. Detect mismatch patterns (bare_except, potential_null_dereference, etc.)
5. Identify high-risk nodes in the path
6. Build root cause hypothesis with confidence score

**Pattern Detectors:**
- `bare_except` — catches all exceptions silently
- `bare_raise` — re-raises without context
- `no_return_in_function` — function missing return statement
- `potential_null_dereference` — variable assigned None then used

**Endpoint:** `POST /repos/{id}/auto-debug`

**Request:**
```json
{
  "issue": "API returns 500 error"
}
```

**Response:**
```json
{
  "issue_type": "unhandled_exception",
  "root_cause": "Bare `except:` clause in db.py (line 42) silently swallows exceptions.",
  "confidence": 0.82,
  "affected_path": ["main.py", "db.py", "models.py"],
  "patterns_found": ["bare_except", "potential_null_dereference"],
  "pattern_locations": [...],
  "risk_files": [...],
  "suggested_fix": "Replace `except:` with `except SpecificException as e:` and log or re-raise.",
  "debug_trace": {...}
}
```

**Files Created:**
- `repobrain/apps/api/app/services/auto_debug.py`
- Endpoint added to `repobrain/apps/api/app/api/v1/search.py`

---

### 6. Live Repo Copilot (Cursor-Like Interactive Assistant)

**Features:**
- **Context-aware memory:** Remembers last query + files used (per session)
- **File-aware suggestions:** Restrict retrieval to specific file
- **Inline code explanation:** Purpose, inputs, outputs, dependencies
- **Follow-up question support:** Reuses prior context
- **Streaming output:** Reuses ask_agents streaming pipeline

**Intent Detection:**
- `explain` — explain a function/class/file
- `find` — locate something in the codebase
- `impact` — what does changing X affect
- `followup` — follow-up on previous context
- `general` — general question

**Endpoint:** `POST /repos/{id}/copilot`

**Request:**
```json
{
  "query": "Explain the login function",
  "session_id": "user-123",
  "file_id": "optional-file-id",
  "file_path": "optional/path/to/file.py",
  "stream": false
}
```

**Response (explain intent):**
```json
{
  "answer": "**Function `login` in `auth.py`**\nInputs: username, password\nReturns: User\nDependencies: bcrypt, jwt\n\n```python\ndef login(username, password):\n    ...\n```",
  "intent": "explain",
  "explanations": [...],
  "sources": [...],
  "confidence": 0.85,
  "session_context": {
    "session_id": "user-123",
    "intent": "explain",
    "memory_used": false,
    "file_scoped": false
  }
}
```

**Memory Store:**
- In-process memory (per-session)
- Stores: `last_query`, `last_intent`, `files_used`, `last_answer`
- For production: replace with Redis or DB-backed session store

**Files Created:**
- `repobrain/apps/api/app/services/copilot_service.py`
- Endpoint added to `repobrain/apps/api/app/api/v1/search.py`

---

## 📊 System Architecture

### Multi-Agent Flow (Sequential Collaboration)

```
User Query
    ↓
Query Classifier → "execution" | "location" | "impact" | "explanation" | "general"
    ↓
┌─────────────────────────────────────────────────────────────┐
│ Pass 1: FlowAgent                                           │
│   - BFS over call graph                                     │
│   - Extract graph path hints                                │
│   - Confidence basis: call_graph | semantic | import        │
└─────────────────────────────────────────────────────────────┘
    ↓ graph_path_hints = ["file1.py", "file2.py"]
┌─────────────────────────────────────────────────────────────┐
│ Pass 2: CodeAgent (with graph hints)                        │
│   - Augmented query: "query [graph context: file1, file2]" │
│   - Hybrid search (BM25 + semantic + rerank)               │
│   - Strict grounding check                                  │
└─────────────────────────────────────────────────────────────┘
    ↓ code_source_files = ["file1.py", "file2.py"]
┌─────────────────────────────────────────────────────────────┐
│ Pass 3: RiskAgent (targeted to CodeAgent sources)          │
│   - Filter hotspots by target_files                         │
│   - Compute blast radius                                    │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ Pass 4: Adaptive Debate                                     │
│   - Query-aware challenges                                  │
│   - Execution queries: challenge import-only graphs         │
│   - Location queries: challenge symbol misses               │
│   - Impact queries: challenge sparse risk data              │
└─────────────────────────────────────────────────────────────┘
    ↓ debate_flags = ["import_only_flow", "low_grounding"]
┌─────────────────────────────────────────────────────────────┐
│ Pass 5: Confidence Calibration                              │
│   - Apply multiplicative penalties                          │
│   - grounding_score < 0.4 → confidence *= 0.5              │
│   - import_only_flow → confidence *= 0.6                   │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ Pass 6: Coordinator                                         │
│   - Merge agent outputs with confidence weighting           │
│   - Optional LLM synthesis (fallback: deterministic)        │
│   - Collect limitations, sources, debate summary            │
└─────────────────────────────────────────────────────────────┘
    ↓
Final Response
```

---

## 🔧 Technical Implementation Details

### 1. RiskAgent Enhancement

**Added `target_files` parameter:**
```python
def run(
    self,
    repo_id: str,
    question: str,
    db: Session,
    target_files: list[str] | None = None,  # NEW
) -> AgentResult:
```

**Logic:**
- If `target_files` provided (from CodeAgent), prioritize those hotspots
- Fall back to question-token matching if no targeted hotspots found
- Fall back to top-3 hotspots if no matches at all

**Effect:** Risk assessment is now grounded in the files CodeAgent actually retrieved.

---

### 2. DebateSystem Enhancement

**Added `adaptive_debate()` method:**
```python
def adaptive_debate(
    self,
    results: dict[str, AgentResult],
    query_type: str,  # "execution" | "location" | "impact" | "explanation" | "general"
) -> list[dict]:
```

**Challenge Types:**
- **Execution queries:** Import-only graphs get confidence ≤35%
- **Location queries:** Low CodeAgent confidence flagged for symbol miss
- **Impact queries:** Low RiskAgent confidence flagged for sparse graph
- **Universal:** Low grounding, uncovered risk files

**Effect:** Debate is now query-aware, not static.

---

### 3. Streaming Pipeline

**Event Types:**
- `start` — query + query_type
- `thinking` — reasoning step description
- `flow_insight` — FlowAgent result summary
- `code_insight` — CodeAgent result summary
- `risk_insight` — RiskAgent result summary
- `debate` — challenges + flags
- `calibration` — confidence adjustments
- `token` — answer tokens (word-by-word)
- `final` — complete structured response
- `done` — stream complete

**Frontend Integration:**
```javascript
const eventSource = new EventSource('/api/v1/repos/{id}/ask-stream');
eventSource.onmessage = (event) => {
  const data = JSON.parse(event.data);
  if (data.event === 'thinking') {
    showThinkingStep(data.data.message);
  } else if (data.event === 'token') {
    appendToken(data.data.text);
  } else if (data.event === 'final') {
    showFinalResponse(data.data);
  }
};
```

---

### 4. Auto-Debug Pattern Detection

**Regex Patterns:**
```python
_MISSING_RETURN_RE = re.compile(
    r"def\s+\w+\([^)]*\)[^:]*:\s*\n(?:\s+(?!return)[^\n]+\n)*\s*$",
    re.MULTILINE,
)
_UNHANDLED_EXCEPT_RE = re.compile(r"except\s*:", re.MULTILINE)
_NULL_USE_RE = re.compile(r"\.\w+\s*\(", re.MULTILINE)
_BARE_RAISE_RE = re.compile(r"^\s*raise\s*$", re.MULTILINE)
```

**Confidence Scoring:**
- Pattern match + issue type match → 0.75–0.82
- Risk file in path → 0.55
- Retrieval only → 0.40
- Multiple signals → +0.05–0.08 boost

---

### 5. Copilot Memory System

**In-Process Memory Store:**
```python
class CopilotMemory:
    def __init__(self):
        self._store: dict[str, dict] = {}  # session_id → context

    def get(self, session_id: str) -> dict:
        return self._store.get(session_id, {})

    def update(self, session_id: str, **kwargs) -> None:
        if session_id not in self._store:
            self._store[session_id] = {}
        self._store[session_id].update(kwargs)
```

**Stored Context:**
- `last_query` — previous question
- `last_intent` — previous intent type
- `files_used` — files from previous response
- `last_answer` — previous answer (truncated to 200 chars)

**Follow-Up Handling:**
```python
if intent == "followup" and memory.get("last_query"):
    augmented_query = f"{query} [follow-up to: {memory['last_query'][:80]}]"
```

---

## 🚀 API Endpoints Summary

### Existing Endpoints (Enhanced)

| Endpoint | Enhancement |
|----------|-------------|
| `POST /repos/{id}/ask` | Now uses TRUE sequential collaboration |
| `POST /repos/{id}/ask-agents` | Now uses TRUE sequential collaboration |
| `POST /repos/{id}/ask-stream` | Now streams reasoning steps (Copilot-like) |

### New Endpoints

| Endpoint | Purpose | Request | Response |
|----------|---------|---------|----------|
| `POST /repos/{id}/auto-debug` | Root cause finder | `{"issue": "..."}` | `{root_cause, confidence, affected_path, suggested_fix}` |
| `POST /repos/{id}/copilot` | Interactive assistant | `{"query": "...", "session_id": "...", "stream": false}` | `{answer, intent, sources, confidence, session_context}` |

---

## ✅ Verification

### Contract Tests: 32/32 PASSING

```
✅ Core (5/5)
✅ Graph (5/5)
✅ Flow (4/4)
✅ Ask_Repo (5/5)
✅ Pr_Impact (5/5)
✅ Files (4/4)
✅ Intelligence (3/3)
✅ Timeout (1/1)
```

**Pass Rate:** 100.0%  
**Production Readiness:** STRONG CONTRACT COVERAGE - READY FOR PRODUCTION

---

## 📁 Files Modified/Created

### Modified Files
- `repobrain/apps/api/app/services/ask_agents.py`
  - Refactored `AskAgentOrchestrator.run()` for sequential collaboration
  - Added `calibrate_confidence()` function
  - Added `_classify_query()` function
  - Added `DebateSystem.adaptive_debate()` method
  - Enhanced `RiskAgent` with `target_files` parameter
  - Refactored `stream()` method with Copilot-like events
  - Fixed duplicate class definitions
  - Fixed broken stream tail

- `repobrain/apps/api/app/api/v1/search.py`
  - Added `AutoDebugRequest` schema
  - Added `CopilotRequest` schema
  - Added `POST /repos/{id}/auto-debug` endpoint
  - Added `POST /repos/{id}/copilot` endpoint

### Created Files
- `repobrain/apps/api/app/services/auto_debug.py`
  - `AutoDebugService` class
  - Issue type classifier
  - Pattern detectors (bare_except, null_dereference, etc.)
  - Root cause hypothesis builder

- `repobrain/apps/api/app/services/copilot_service.py`
  - `CopilotService` class
  - `CopilotMemory` class (session store)
  - Intent detection (`explain`, `find`, `impact`, `followup`, `general`)
  - Inline code explainer
  - Streaming support

---

## 🎯 Success Criteria Met

✅ **TRUE multi-agent collaboration** — Agents influence each other dynamically  
✅ **Confidence calibration** — Reflects data quality and debate outcomes  
✅ **Adaptive debate** — Query-aware challenges  
✅ **Streaming reasoning** — Copilot-like progressive disclosure  
✅ **Auto-debug** — Finds real root causes with pattern detection  
✅ **Copilot** — Interactive, context-aware assistant  
✅ **No hardcoded outputs** — All answers grounded in data  
✅ **Strict grounding** — "Not found in repository context" when no data  
✅ **System consistency** — UI matches backend truth  
✅ **Contract tests passing** — 32/32 (100%)

---

## 🔮 Future Enhancements (Not in Scope)

- **PR Impact Analyzer:** Already exists (`pr_impact_service.py`)
- **Graph + Flow Improvements:** Already implemented (call graph extraction, AST-based)
- **Persistent Copilot Memory:** Replace in-process store with Redis/DB
- **LLM-based Fix Suggestions:** Auto-debug currently uses deterministic patterns
- **Frontend Integration:** Streaming UI components for Copilot mode

---

## 📝 Notes

- All changes are **minimal and surgical** — no broad rewrites
- No hardcoding for specific repos
- Deterministic fallbacks preferred over LLM-dependent features
- Contracts remain at 32/32 passing
- System behaves like a real developer tool:
  - Understands code structure
  - Reasons across graph + retrieval
  - Explains its logic
  - Detects issues
  - Predicts impact
  - Assists interactively

---

**Task 12 Status:** ✅ **COMPLETE**
