# Agent System V2 — Architecture Reference

## Overview

Agent System V2 replaces the shallow metric-based analysis with **evidence-backed findings**.
Every finding references a real file, line number, and code snippet from the repository.
No finding is invented by an LLM or inferred from directory names alone.

**Core principle**: Deterministic analysis first. LLM second (optional synthesis only).

---

## Evidence Model

Every finding produced by a V2 agent follows this schema:

```json
{
  "id": "a3f8e2b1c4d9",
  "agent": "security",
  "finding": "Hardcoded API key in `config.py`",
  "severity": "critical",
  "confidence": 72,
  "source_label": "FACT",
  "verified": "verified",
  "verification_note": "Evidence file exists, line range valid, content confirmed",
  "evidence": [
    {
      "file": "backend/config.py",
      "start_line": 14,
      "end_line": 14,
      "symbol": null,
      "snippet": "api_key = \"sk-abc123...\"",
      "reason": "API key literal assigned to a variable"
    }
  ],
  "impact": "Full API access for any attacker who reads this file",
  "recommendation": "Move to environment variable: os.environ.get('API_KEY')",
  "tags": ["security", "hardcoded-secret", "api-key"]
}
```

### Confidence Calculation

Confidence is **derived from evidence, never assigned**:

| Condition | Confidence |
|---|---|
| 0 evidence items | 0 (finding not emitted) |
| 1 item, line + snippet | 50–72 |
| 2 items | 65–82 |
| 3+ items | 75–95 |
| Critic-VERIFIED | +5 (locked, max 97) |
| Critic-DOWNGRADED | −20 |

### Source Labels

| Label | Meaning |
|---|---|
| `FACT` | Evidence at exact file + line, snippet confirmed |
| `INFERENCE` | Line-level evidence, no snippet (pattern match only) |
| `UNVERIFIED` | File-level evidence or Critic could not confirm |
| `LLM_SUMMARY` | Came from Coordinator LLM synthesis |

---

## Agent Inventory

### Agent 1 — Repository Intelligence
**File**: `agents/v2/repository_intelligence_agent.py`

Detects from `File.content` (stored in DB):
- Languages (file extension counting, code files only)
- Frameworks (regex match in `requirements.txt`, `package.json`, `go.mod`, etc.)
- Package managers (lockfile presence)
- Entrypoints (known entry filenames + content patterns like `FastAPI()`)
- Databases (import pattern detection)
- External API calls (URL patterns + `httpx`/`requests`/`axios`)
- Environment variables (`os.environ`, `process.env`)
- Build/run/test commands (`package.json` scripts, `Makefile` targets)

**Every detection** includes `evidence_file`, `evidence_line`, `evidence_text`.

---

### Agent 2 — Architecture Analyzer
**File**: `agents/v2/architecture_agent.py`

Uses `DependencyEdge` table (real import graph) to detect:
- **Layer violations**: Lower layer importing from higher layer (e.g., data → presentation)
- **Circular dependencies**: DFS cycle detection on full import graph
- **High fan-out**: Files importing from >15 modules (coupling)
- **Hub files**: Files with >10 inbound imports (high blast radius)

Layer classification uses path keywords, but violations require actual edge evidence.

---

### Agent 3 — Dependency + Blast Radius
**File**: `agents/v2/dependency_agent.py`

Uses `DependencyEdge` exclusively:
- **Fan-in / fan-out**: Computed from actual edges
- **Transitive blast radius**: BFS up the reverse dependency graph (max 3 hops)
- **Hub files**: Files with transitive dependents > 15 get HIGH severity
- **Cycle detection**: DFS with path tracking

Also provides a `get_blast_radius(repo_id, db, file_path)` method for the API.

---

### Agent 4 — Workflow Tracer
**File**: `agents/v2/workflow_agent.py`

Traces HTTP routes and import chains. Labels every step:

| Label | Meaning |
|---|---|
| `STATIC_IMPORT` | Import statement in source code |
| `ROUTE_DEFINED` | HTTP route decorator/handler found in source |
| `FUNCTION_CALL` | Call edge in symbol/dependency graph |
| `UNVERIFIED` | Inferred from naming pattern, not code evidence |

Workflow confidence = fraction of steps that are `STATIC_IMPORT` or `ROUTE_DEFINED`.

---

### Agent 5 — Reliability Check
**File**: `agents/v2/reliability_agent.py`

Static verification only (no shell execution):

| Check | Method |
|---|---|
| Test files present | Count files matching `test_*`, `*.test.*`, `*.spec.*` |
| Dependency manifest | Check for `requirements.txt`, `package.json`, etc. |
| CI/CD config | Check for `.github/workflows/`, `.gitlab-ci.yml`, etc. |
| Docker config | Check for `Dockerfile`, `docker-compose.yml` |
| Silent exception handlers | Regex scan: `except: pass`, empty catch blocks |
| JSON config validity | `json.loads()` on config files |
| Runtime checks | Marked `SANDBOX_UNAVAILABLE` |

Overall: `HEALTHY` / `DEGRADED` / `BROKEN`

---

### Agent 6 — Security Scanner
**File**: `agents/v2/security_agent.py`

Regex pattern scan on `File.content`. Patterns:

| Pattern | Severity |
|---|---|
| Hardcoded passwords | CRITICAL |
| Hardcoded API keys | CRITICAL |
| Hardcoded JWT secrets | CRITICAL |
| `DEBUG=True` | HIGH |
| `CORS allow_origins=["*"]` | HIGH |
| SQL string interpolation | HIGH |
| `os.system()` / `subprocess(shell=True)` | HIGH |
| JWT without `exp` | MEDIUM |
| Password compared with `==` | MEDIUM |
| MD5/SHA1 for passwords | MEDIUM |
| Sensitive data in URLs | MEDIUM |
| Sensitive data in logs | LOW |

Allowlist patterns prevent obvious false positives (e.g., `os.environ` next to `password=`).

---

### Agent 7 — Performance Analyzer
**File**: `agents/v2/performance_agent.py`

Pattern scan with loop-context detection:

| Pattern | Severity |
|---|---|
| ORM query inside a loop | HIGH |
| `requests.get()` in async handler | HIGH |
| `time.sleep()` in async context | HIGH |
| `.all()` without `.limit()` | MEDIUM |
| `open()` (sync file I/O) | MEDIUM |
| List endpoint without pagination | MEDIUM |
| `SELECT *` | LOW |

Loop-context patterns only fire when the pattern is found **within 8 lines of a `for`/`while` loop**.

---

### Agent 8 — Quality Analyzer
**File**: `agents/v2/quality_agent.py`

- **Untested service/route files**: Source files with no adjacent test file
- **Large files**: Files > 500 lines
- **Long functions**: Functions > 80 lines (estimated via function header detection)
- **Dead code candidates**: Files with 0 inbound edges, not an entrypoint
- **Duplicate basenames**: 3+ files with the same name in different dirs
- **Missing validation**: POST/PUT routes without visible Pydantic/Zod/Joi schema

Does **not** emit a global score. Every issue is a `Finding` object.

---

### Critic Agent
**File**: `agents/v2/critic_agent.py`

Runs after all 8 agents. For each finding:

1. **Duplicate check**: Exact ID and near-duplicate (file+line+type) deduplication
2. **File existence**: Evidence file must exist in `File` table
3. **Line range check**: `start_line` ≤ `file.line_count`
4. **Severity validation**: `critical` requires ≥2 evidence items
5. **Content verification**: If file has `content` in DB, verify snippet appears near stated line

Results: `verified` / `downgraded` / `rejected` / `unverified`

---

## Orchestration Flow

```
Pass 1: 7 legacy agents (Architecture, Flow, Risk, Test, Doc, Refactor, Onboarding)
Pass 2: Cross-agent refinement (deterministic)
Pass 3: Debate log + Coordinator (LLM optional)
Pass V2: 8 V2 agents in parallel (deterministic, no LLM)
Critic: Verify all V2 findings
```

The V2 pass runs **after** the legacy coordinator to avoid slowing down the existing flow.

---

## API Response Schema (V2 Fields)

```json
{
  "status": "completed",
  "agents_v2": {
    "repository": { "status": "completed", "languages": [...], "frameworks": [...] },
    "architecture": { "status": "completed", "findings": [...], "layers": [...] },
    "dependency": { "status": "completed", "findings": [...], "blast_radius_top": [...] },
    "workflow": { "status": "completed", "workflows": [...], "findings": [...] },
    "reliability": { "status": "completed", "checks": [...], "overall": "HEALTHY" },
    "security": { "status": "completed", "findings": [...] },
    "performance": { "status": "completed", "findings": [...] },
    "quality": { "status": "completed", "findings": [...] }
  },
  "critic": {
    "status": "completed",
    "verified_count": 12,
    "downgraded_count": 3,
    "rejected_count": 1,
    "unverified_count": 8,
    "verification_rate": 57.1
  },
  "analysis_status": {
    "repository_scan": "completed",
    "dependency_graph": "completed",
    "workflow_analysis": "completed",
    "security_scan": "completed",
    "performance_scan": "completed",
    "reliability_check": "completed",
    "quality_analysis": "completed",
    "critic_verification": "completed",
    "llm_synthesis": "completed",
    "llm_model": "gemma3:4b"
  }
}
```

---

## Failure Handling

| Failure | Behavior |
|---|---|
| Single V2 agent errors | Result contains `"status": "error"`, other agents continue |
| V2 agent timeout (>40s) | `"status": "timeout"`, findings = [] |
| Critic fails | `"status": "error"`, findings retain `"verified": "unverified"` |
| Ollama unavailable | Coordinator falls back to deterministic summary; `llm_synthesis: "degraded"` |
| LLM unavailable | All V2 agents (deterministic) continue normally — no impact |

---

## UI Display

The `AgentsCommandCenterV2` component shows:
- **Analysis Status panel**: tick/warn/error per agent with LLM model name
- **Critic Summary**: verified/downgraded/rejected/unverified counts
- **Per-agent panels**: collapsible, showing severity bar (critical/high/medium/low counts)
- **Finding cards**: severity badge + verified badge + source label + evidence block (file link, line, snippet)
- **Repository panel**: languages, frameworks with file+line evidence, databases, entrypoints
- **Reliability panel**: checks list with PASS/FAIL/WARN/SANDBOX_UNAVAILABLE status
- **Workflow panel**: each route with steps labeled STATIC_IMPORT/ROUTE_DEFINED/UNVERIFIED

---

## What Is NOT Changed

- Ask Repo V2 pipeline (`ask_repo_v2.py`) — unchanged
- Ingestion pipeline, embeddings, symbol graph — unchanged
- Existing API endpoints (`/blueprint`, `/flows`, `/graph`, `/risk`) — unchanged
- `AgentResult` DB model — backward-compatible (V2 data added to existing JSON blob)
- `AgentsCommandCenter.tsx` — kept, not deleted (legacy fallback)
