# RepoBrain Advanced Features Guide

Quick reference for the new multi-agent collaboration, auto-debug, and copilot features.

---

## 🤖 Multi-Agent Ask Repo (Enhanced)

### Standard Ask Repo (Non-Streaming)

**Endpoint:** `POST /api/v1/repos/{repo_id}/ask`

**Request:**
```json
{
  "question": "How does the login flow work?",
  "file_id": "optional-file-id",
  "file_path": "optional/path/to/file.py",
  "top_k": 6,
  "strict_grounding": false
}
```

**Response:**
```json
{
  "question": "How does the login flow work?",
  "answer": "...",
  "confidence": "high",
  "mode": "multi_agent",
  "query_type": "execution",
  "agent_insights": [
    {
      "agent": "flow",
      "answer": "...",
      "confidence": 0.75,
      "confidence_basis": "call_graph",
      "evidence_count": 8,
      "limitations": [],
      "reasoning_steps": ["..."]
    },
    {
      "agent": "code",
      "answer": "...",
      "confidence": 0.82,
      "confidence_basis": "rag",
      "evidence_count": 5,
      "limitations": [],
      "reasoning_steps": ["..."]
    },
    {
      "agent": "risk",
      "answer": "...",
      "confidence": 0.68,
      "confidence_basis": "risk",
      "evidence_count": 3,
      "limitations": [],
      "reasoning_steps": ["..."]
    }
  ],
  "debate_summary": [
    {
      "challenger": "DebateSystem",
      "claim": "FlowAgent is using import-only graph...",
      "resolution": "Flow confidence downgraded to 0.35"
    }
  ],
  "limitations": ["Import-only graph — runtime behavior not verified"],
  "sources": [
    {"path": "auth.py", "agent": "code", "score": 0.85},
    {"path": "db.py", "agent": "flow", "score": 0.0}
  ],
  "collaboration_trace": {
    "graph_hints_used": 3,
    "code_sources_used": 2,
    "debate_flags": ["import_only_flow"],
    "query_type": "execution"
  },
  "citations": [...]
}
```

---

### Streaming Ask Repo (Copilot-Like)

**Endpoint:** `POST /api/v1/repos/{repo_id}/ask-stream`

**Request:** Same as standard Ask Repo

**Response:** Server-Sent Events (SSE)

**Event Types:**

```javascript
// 1. Start
{
  "event": "start",
  "data": {
    "question": "How does login work?",
    "query_type": "execution"
  }
}

// 2. Thinking steps
{
  "event": "thinking",
  "data": {
    "step": "flow",
    "message": "Analyzing execution graph for 'How does login work?'..."
  }
}

// 3. Agent insights
{
  "event": "flow_insight",
  "data": {
    "agent": "flow",
    "confidence": 0.75,
    "confidence_basis": "call_graph",
    "paths_found": 8,
    "summary": "Call graph paths (8 call edges found)...",
    "reasoning": ["Graph has 42 edges: 8 call, 12 semantic, 22 import"]
  }
}

{
  "event": "code_insight",
  "data": {
    "agent": "code",
    "confidence": 0.82,
    "confidence_basis": "rag",
    "chunks_found": 5,
    "summary": "Found in auth.py (score: 0.85)...",
    "sources": ["auth.py", "db.py"]
  }
}

{
  "event": "risk_insight",
  "data": {
    "agent": "risk",
    "confidence": 0.68,
    "confidence_basis": "risk",
    "summary": "Risk assessment for `auth.py`..."
  }
}

// 4. Debate
{
  "event": "debate",
  "data": {
    "challenges": [
      {
        "challenger": "DebateSystem",
        "claim": "FlowAgent is using import-only graph data..."
      }
    ],
    "flags": ["import_only_flow"]
  }
}

// 5. Calibration
{
  "event": "calibration",
  "data": {
    "flags_applied": ["import_only_flow", "low_grounding"],
    "flow_confidence_after": 0.35,
    "code_confidence_after": 0.57
  }
}

// 6. Answer tokens (word-by-word)
{
  "event": "token",
  "data": {
    "text": "The login flow starts "
  }
}

{
  "event": "token",
  "data": {
    "text": "in auth.py and calls "
  }
}

// 7. Final response
{
  "event": "final",
  "data": {
    "answer": "...",
    "confidence": 0.72,
    "confidence_label": "high",
    "agent_insights": [...],
    "debate_summary": [...],
    "limitations": [...],
    "sources": [...]
  }
}

// 8. Done
{
  "event": "done",
  "data": {}
}
```

**Frontend Example:**
```javascript
const eventSource = new EventSource('/api/v1/repos/123/ask-stream', {
  method: 'POST',
  body: JSON.stringify({ question: 'How does login work?' })
});

eventSource.onmessage = (event) => {
  const { event: type, data } = JSON.parse(event.data);
  
  switch (type) {
    case 'thinking':
      showThinkingStep(data.message);
      break;
    case 'flow_insight':
      showAgentInsight('Flow', data);
      break;
    case 'code_insight':
      showAgentInsight('Code', data);
      break;
    case 'risk_insight':
      showAgentInsight('Risk', data);
      break;
    case 'debate':
      showDebateChallenges(data.challenges);
      break;
    case 'token':
      appendAnswerToken(data.text);
      break;
    case 'final':
      showFinalResponse(data);
      break;
    case 'done':
      eventSource.close();
      break;
  }
};
```

---

## 🐛 Auto-Debug (Root Cause Finder)

**Endpoint:** `POST /api/v1/repos/{repo_id}/auto-debug`

**Request:**
```json
{
  "issue": "API returns 500 error when user logs in"
}
```

**Response:**
```json
{
  "issue_type": "unhandled_exception",
  "root_cause": "Bare `except:` clause in db.py (line 42) silently swallows exceptions.",
  "confidence": 0.82,
  "affected_path": [
    "main.py",
    "auth.py",
    "db.py",
    "models.py"
  ],
  "patterns_found": [
    "bare_except",
    "potential_null_dereference"
  ],
  "pattern_locations": [
    {
      "file": "db.py",
      "line": 42,
      "patterns": ["bare_except"],
      "snippet": "try:\n    query.execute()\nexcept:\n    pass"
    },
    {
      "file": "auth.py",
      "line": 18,
      "patterns": ["potential_null_dereference"],
      "snippet": "user = None\nif condition:\n    user = get_user()\nuser.login()"
    }
  ],
  "risk_files": [
    {
      "path": "db.py",
      "risk_score": 85.3,
      "risk_level": "high",
      "inbound": 12
    }
  ],
  "suggested_fix": "Replace `except:` with `except SpecificException as e:` and log or re-raise the error.",
  "debug_trace": {
    "steps": [
      "Issue classified as: unhandled_exception",
      "Retrieved 8 relevant chunks.",
      "Traced execution path: 4 files.",
      "Patterns detected: ['bare_except', 'potential_null_dereference']",
      "Risk files in path: 1",
      "Root cause: Bare `except:` clause in db.py..."
    ],
    "path_trace": [
      {"from": "main.py", "to": "auth.py", "edge_type": "call", "depth": 1},
      {"from": "auth.py", "to": "db.py", "edge_type": "call", "depth": 2}
    ]
  }
}
```

**Issue Types Detected:**
- `null_reference` — NullPointerException, AttributeError, undefined
- `unhandled_exception` — Uncaught exceptions, 500 errors
- `missing_return` — Function returns None unexpectedly
- `wrong_dependency` — Import errors, module not found
- `type_mismatch` — TypeError, wrong type passed
- `auth_failure` — 401, 403, permission denied
- `timeout` — Slow queries, deadline exceeded
- `general_error` — Catch-all for other issues

**Pattern Detection:**
- `bare_except` — `except:` without specific exception type
- `bare_raise` — `raise` without exception object
- `no_return_in_function` — Function missing return statement
- `potential_null_dereference` — Variable assigned None then used

**Confidence Scoring:**
- Pattern match + issue type match → 0.75–0.82
- Risk file in path → 0.55
- Retrieval only → 0.40
- Multiple signals → +0.05–0.08 boost

---

## 🧑‍💻 Live Repo Copilot

**Endpoint:** `POST /api/v1/repos/{repo_id}/copilot`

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

**Response (Non-Streaming):**
```json
{
  "answer": "**Function `login` in `auth.py`**\nInputs: username, password\nReturns: User\nDependencies: bcrypt, jwt\n\n```python\ndef login(username: str, password: str) -> User:\n    user = User.query.filter_by(username=username).first()\n    if not user or not bcrypt.check_password_hash(user.password, password):\n        raise AuthenticationError('Invalid credentials')\n    token = jwt.encode({'user_id': user.id}, SECRET_KEY)\n    return user\n```",
  "intent": "explain",
  "explanations": [
    {
      "purpose": "Function `login` in `auth.py`",
      "inputs": ["username", "password"],
      "outputs": ["User"],
      "dependencies": ["bcrypt", "jwt"],
      "file": "auth.py",
      "line": 15,
      "chunk_type": "function_def",
      "symbol": "login",
      "snippet": "def login(username: str, password: str) -> User:\n    ..."
    }
  ],
  "sources": [
    {"path": "auth.py", "line": 15, "score": 0.92}
  ],
  "confidence": 0.92,
  "session_context": {
    "session_id": "user-123",
    "intent": "explain",
    "memory_used": false,
    "file_scoped": false
  }
}
```

**Intent Types:**

### 1. Explain
**Query:** "Explain the login function"

**Response:**
- Purpose of the function/class
- Inputs (parameters)
- Outputs (return values)
- Dependencies (imports used)
- Code snippet

### 2. Find
**Query:** "Where is the User model defined?"

**Response:**
```json
{
  "answer": "`User` found in `models.py` at line 42.",
  "intent": "find",
  "locations": [
    {
      "file": "models.py",
      "symbol": "User",
      "line": 42,
      "score": 0.95
    },
    {
      "file": "auth.py",
      "symbol": "User",
      "line": 8,
      "score": 0.65
    }
  ],
  "sources": [...],
  "confidence": 0.95
}
```

### 3. Impact
**Query:** "What would break if I change the User model?"

**Response:**
```json
{
  "answer": "Risk assessment for `models.py`:\n  Risk score: 85.3 (high)\n  12 files depend on this file (blast radius).\n  Complexity: 42.1, Dependencies: 18.5\n\nOther relevant risk files: auth.py, db.py",
  "intent": "impact",
  "risk_evidence": [
    {
      "path": "models.py",
      "risk_score": 85.3,
      "risk_level": "high",
      "inbound": 12
    }
  ],
  "sources": [...],
  "confidence": 0.78,
  "limitations": []
}
```

### 4. Follow-Up
**Query:** "What about the logout function?"

**Context:** Previous query was "Explain the login function"

**Behavior:**
- Copilot remembers the previous query
- Augments new query: "What about the logout function? [follow-up to: Explain the login function]"
- Reuses file context from previous response

### 5. General
**Query:** "How does authentication work in this repo?"

**Behavior:**
- Routes to full multi-agent orchestrator
- Returns comprehensive answer with all agent insights

---

### Streaming Mode

**Request:**
```json
{
  "query": "Explain the login function",
  "session_id": "user-123",
  "stream": true
}
```

**Response:** SSE stream (same events as ask-stream)

---

### Session Memory

**Per-Session Context:**
- `last_query` — previous question
- `last_intent` — previous intent type
- `files_used` — files from previous response
- `last_answer` — previous answer (truncated)

**Memory Lifetime:**
- In-process memory (per-session)
- Cleared on server restart
- For production: replace with Redis/DB

**Clear Session:**
```python
from app.services.copilot_service import _memory
_memory.clear("user-123")
```

---

## 🎯 Query Type Classification

The system automatically classifies queries to route them appropriately:

| Query Type | Keywords | Routing |
|------------|----------|---------|
| `execution` | "how does", "flow", "path", "call", "run" | FlowAgent prioritized |
| `location` | "where is", "find", "locate", "which file" | CodeAgent prioritized |
| `impact` | "risk", "impact", "change", "break", "affect" | RiskAgent prioritized |
| `explanation` | "what does", "explain", "describe", "purpose" | Balanced multi-agent |
| `general` | (default) | Full multi-agent orchestration |

---

## 🔍 Confidence Calibration

Confidence scores are calibrated based on data quality and debate outcomes:

**Base Confidence:**
- FlowAgent: 0.80 (call graph) → 0.60 (semantic) → 0.35 (import) → 0.20 (inferred)
- CodeAgent: 0.85 (high score + grounded) → 0.65 (medium) → 0.40 (low)
- RiskAgent: 0.85 (high risk + many dependents) → 0.55 (medium)

**Calibration Penalties:**
- `grounding_score < 0.4` → confidence × 0.5
- `low_grounding` flag → confidence × 0.7
- `import_only_flow` flag → confidence × 0.6
- `no_call_edges` flag → confidence × 0.5
- `symbol_miss` flag → confidence × 0.8

**Example:**
```
Base confidence: 0.75
Grounding score: 0.35 (< 0.4) → × 0.5 = 0.375
Debate flag: import_only_flow → × 0.6 = 0.225
Final confidence: 0.23 (low)
```

---

## 🎭 Adaptive Debate Rules

Debate challenges are query-aware:

### Execution Queries
- **Challenge:** Import-only graphs
- **Rule:** If `confidence_basis == "import"` and `confidence > 0.35`, downgrade to 0.35
- **Reason:** Import chains show compile-time dependencies, not runtime execution

### Location Queries
- **Challenge:** Symbol misses
- **Rule:** If CodeAgent has low confidence and FlowAgent found files, flag as incomplete
- **Reason:** File may be indexed but not embedded

### Impact Queries
- **Challenge:** Sparse risk data
- **Rule:** If RiskAgent has low confidence, flag as potentially incomplete
- **Reason:** Dependency graph may be sparse

### Universal Challenges
- **Low grounding:** Retrieved chunks don't contain question tokens
- **Uncovered risk files:** High-risk files not covered by CodeAgent

---

## 📊 Response Structure

All responses include:

```json
{
  "answer": "...",
  "confidence": 0.72,
  "confidence_label": "high" | "medium" | "low",
  "mode": "multi_agent" | "not_found" | "error",
  "query_type": "execution" | "location" | "impact" | "explanation" | "general",
  "agent_insights": [
    {
      "agent": "flow" | "code" | "risk",
      "answer": "...",
      "confidence": 0.75,
      "confidence_basis": "call_graph" | "semantic" | "import" | "rag" | "risk",
      "evidence_count": 8,
      "limitations": ["..."],
      "reasoning_steps": ["..."]
    }
  ],
  "debate_summary": [
    {
      "challenger": "...",
      "claim": "...",
      "resolution": "..."
    }
  ],
  "limitations": ["..."],
  "sources": [
    {
      "path": "...",
      "agent": "...",
      "score": 0.85
    }
  ],
  "collaboration_trace": {
    "graph_hints_used": 3,
    "code_sources_used": 2,
    "debate_flags": ["import_only_flow"],
    "query_type": "execution"
  }
}
```

---

## 🚀 Best Practices

### 1. Use Streaming for Interactive UX
- Streaming shows reasoning steps in real-time
- Users see progress, not just a loading spinner
- Better perceived performance

### 2. Use File-Scoped Queries for Precision
- When asking about a specific file, provide `file_id` or `file_path`
- Reduces noise from unrelated files
- Higher confidence scores

### 3. Use Copilot for Follow-Ups
- Copilot remembers context across queries
- Better for interactive exploration
- Use `session_id` to maintain conversation state

### 4. Use Auto-Debug for Error Investigation
- Provide detailed error messages or stack traces
- Auto-debug finds root causes, not just symptoms
- Check `pattern_locations` for specific line numbers

### 5. Trust Confidence Scores
- `high` (≥0.75) — Answer is well-grounded
- `medium` (0.45–0.74) — Answer is reasonable but may be incomplete
- `low` (<0.45) — Answer is uncertain or speculative

### 6. Read Limitations
- Every response includes `limitations` array
- Explains what data is missing or uncertain
- Helps users understand answer quality

---

## 🔧 Troubleshooting

### "Not found in repository context"
- Repository may not be indexed or embedded
- Check repository status: `GET /api/v1/repos/{id}`
- Trigger indexing: `POST /api/v1/repos/{id}/index`
- Trigger embedding: `POST /api/v1/repos/{id}/embed`

### Low Confidence Scores
- Check `limitations` array for explanation
- May indicate sparse graph or missing embeddings
- Try re-indexing with latest code

### Auto-Debug Returns No Patterns
- Issue description may be too vague
- Try providing more specific error messages
- Check if relevant files are indexed

### Copilot Doesn't Remember Context
- Ensure `session_id` is consistent across requests
- Memory is in-process (cleared on server restart)
- For production, implement persistent session store

---

## 📚 Related Documentation

- [TASK_12_COMPLETION_SUMMARY.md](./TASK_12_COMPLETION_SUMMARY.md) — Full implementation details
- [SELF_HEALING_IMPLEMENTATION.md](./SELF_HEALING_IMPLEMENTATION.md) — Self-healing indexing system
- [README.md](./README.md) — General RepoBrain documentation

---

**Last Updated:** May 2, 2026
