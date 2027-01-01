# RepoBrain

RepoBrain is a local-first, evidence-backed repository intelligence platform. It combines AST-based semantic parsing, inheritance-aware symbol graphs, PostgreSQL + `pgvector` retrieval, Neo4j relationship storage, and deterministic + LLM-assisted Q&A across five programming languages.

> **Deployment classification:** Local single-user or controlled single-tenant application. Do not expose unauthenticated to the public internet.

## Supported Languages & Parsers

| Language | Parser | Extensions | Backend |
|---|---|---|---|
| Python | `PythonParser` | `.py` | `python-ast` |
| JavaScript / TypeScript | `JavaScriptTreeSitterParser` | `.js`, `.jsx`, `.mjs`, `.cjs`, `.ts`, `.tsx` | `tree-sitter` |
| Java | `JavaParser` | `.java` | `tree-sitter` (with regex fallback) |
| Go | `GoTreeSitterParser` | `.go` | `tree-sitter-go` |

## Interfaces (10 Pages per Repository)

All ten pages share a single versioned, snapshot-scoped canonical intelligence layer (`canonical_intelligence.py`, schema `2026.12.v8`) and framework-aware route inventory (`route_inventory.py`), preventing cross-page contradictions and circular summary verification.

1. **Overview** — Canonical classification/architecture pattern, language breakdown (programming languages separated from non-code assets), recursive manifest dependency categorization (`direct`, `optional`, `dev`, `build`, `testing_frameworks`), active-only databases, and safe repository actions (reindex, delete).
2. **Graph** — Interactive file and symbol dependency graph sharing the canonical route inventory, with `STATIC_VERIFIED`, `STATIC_INFERRED`, and `DYNAMIC_POSSIBLE` provenance badges.
3. **Agents** — Background multi-agent analysis V2 with shared source-role filtering (`production`/`config`/`build`/`script` vs. `data`/`log`/`doc`/`test`), Python AST N+1 detection, context-aware MD5/SHA1 classification (benign content hashing vs. password hashing) with secret redaction, AST silent-exception analysis, cycle validation (`len >= 3`, no self-loops), and LangGraph `StateGraph` workflow extraction.
4. **Impact** — Inheritance-aware impact analysis distinguishing statically verified calls/overrides from possible dynamic dispatch.
5. **Flows** — Execution path tracing anchored to production entrypoints (excluding logs, run JSONs, and debug scripts) plus statically extracted LangGraph workflow graphs.
6. **Files** — Repository file browser with syntax highlighting, sticky header, and direct `?path=&line=` deep linking.
7. **Search** — Combined symbol, file-path, and content search scoped per repository.
8. **Ask Repo** — Deterministic canonical structured fast-path for API endpoint inventories, frontend/backend stack, database/ORM, and Redis questions (works even with the LLM offline), exact symbol-location resolution, claim-type-aware evidence verification (endpoint, database, technology, execution, security, performance — never 2-token overlap alone), zero circular pseudo-file verification, compact endpoint tables, escaped Markdown rendering, and clickable `file:line` citations.
9. **Blueprint** — PostgreSQL-persisted architectural reconstruction (`BLUEPRINT_ANALYSIS_VERSION = "8"`) scoped to repository ID, commit SHA, and analysis version, with stale invalidation on reindex and upgrades, zero fabricated databases/Docker/health checks, and transparent signal-ratio confidence capped at `90` (static evidence strength, never runtime certainty).
10. **Guided Demo** — Walkthrough generation grounded in verified classification (e.g., multi-agent AI orchestration vs. ML training), real production entrypoints, real route files, and honest test-discovery vs. coverage-not-measured reporting.

## Architecture & Tech Stack

- **Frontend:** Next.js 15 (App Router), React, TypeScript, Tailwind CSS (`apps/web/`)
- **Backend:** FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 (`apps/api/`)
- **Database:** PostgreSQL 16 + `pgvector` (39 tables managed exclusively via Alembic migrations)
- **Graph Store:** Neo4j 5.26
- **Async Queue:** Redis 7 + Celery worker & beat
- **Default LLM:** Local Ollama (`gemma3:4b`); optional Gemini (`google-genai`) or NVIDIA NIM

## Repository guide

| Directory | What to explore |
| --- | --- |
| [apps/api](apps/api) | FastAPI endpoints, parsers, indexing workers and retrieval |
| [apps/web](apps/web) | Next.js dashboard and repository views |
| [infra](infra) | Docker Compose and service configuration |
| [tests](tests) | Integration tests, browser checks and fixtures |
| [scripts](scripts) | Development tools, QA and validation scripts |
| [benchmarks](benchmarks) and [evaluation](evaluation) | Benchmark cases, evaluation runners and results |

Start with the [architecture](docs/REPOBRAIN_ARCHITECTURE.md) and [data flow](docs/REPOBRAIN_DATA_FLOW.md).
For a closer look, follow the [indexing lifecycle](docs/INDEXING_LIFECYCLE.md), [symbol graph](docs/SYMBOL_GRAPH_ARCHITECTURE.md), [agent system](docs/AGENT_SYSTEM_V2.md) and [recovery process](docs/SELF_HEALING.md).
Earlier [validation reports](docs/archive/reports) describe specific development milestones.

## Getting Started

> Run all `make` commands from the repository root (`repobrain/`).

### 1. Prerequisites

- Docker & Docker Compose
- Local [Ollama](https://ollama.com/) running on the host (recommended default) with:
  ```bash
  ollama pull gemma3:4b
  ```
- Optional: Gemini or NVIDIA NIM API key if using a cloud LLM provider.

### 2. Configure Environment

```bash
cp .env.example .env
# Review OLLAMA_BASE_URL (default http://host.docker.internal:11434 for host Ollama on macOS/Windows)
# and OLLAMA_MODEL (default gemma3:4b). Never commit .env or real API keys.
```

### 3. Start the Stack

```bash
# Build and start PostgreSQL (pgvector), Redis, Neo4j, API, Celery worker, and Next.js frontend
make up
```

Open **[http://localhost:3000](http://localhost:3000)** once all services report healthy.

Verify service and parser health:
```bash
curl http://localhost:8000/api/v1/health/ready
curl http://localhost:8000/api/v1/health/parsers
```

### 4. Database Migrations (Alembic)

Schema management is handled exclusively by Alembic (no `Base.metadata.create_all()` fallback):

```bash
docker compose -f infra/compose/docker-compose.dev.yml exec api alembic upgrade head
```

### 5. Stop & Maintenance

| Command | Purpose |
|---|---|
| `make down` | Stop all containers (preserves volumes) |
| `make logs` | Tail live logs from all containers |
| `make dev-clean` | Clear `apps/web/.next` and restart cleanly |
| `make api-shell` | Open a shell in the API container |
| `make api-worker-shell` | Open a shell in the Celery worker container |
| `make postgres-shell` | Open a `psql` session |
| `make neo4j-shell` | Open a Cypher shell |

> Do not run `uvicorn` directly against system Python without installing `apps/api/requirements.txt`; Docker Compose (`make up`) is the supported runtime path.

## Running Tests & Builds

```bash
# Backend acceptance & semantic regression tests
docker compose -f infra/compose/docker-compose.dev.yml exec -e PYTHONPATH=/app api \
  pytest -q --import-mode=importlib \
  tests/test_semantic_remediation.py \
  tests/test_acceptance_regressions.py \
  tests/test_phase2_acceptance.py \
  tests/test_v3_acceptance.py \
  tests/test_v4_acceptance.py

# Frontend typecheck and production build
docker compose -f infra/compose/docker-compose.dev.yml exec web \
  sh -c "npx tsc --noEmit && NODE_ENV=production pnpm build"
```

## Security Controls

- **Safe cloning:** Public `http`/`https` URLs only; `GIT_ALLOW_PROTOCOL="https:http"`, non-interactive prompts disabled, branch flag/traversal validation, SSRF private/loopback/link-local host blocking (`REPOBRAIN_ALLOW_PRIVATE_GIT=false`), and clone size limit (`REPOBRAIN_MAX_CLONE_MB=500`).
- **No untrusted execution:** `setup.py`, `setup.cfg`, Gradle scripts, and repository code are parsed statically via AST/regex only and never executed.
- **Prompt-injection resilience:** Indexed repository content (READMEs, comments, code) is treated as untrusted data.
- **Output sanitization:** `local_path`, container filesystem paths, DSNs, credentials, and raw tracebacks are excluded from public API responses.
- **Safe deletion:** `DELETE /api/v1/repos/{repo_id}` removes repository rows, indexed files/symbols, graph nodes/edges, embeddings, blueprints, cached analysis, and local cloned files inside a locked transaction so stale jobs cannot recreate deleted repositories.

## Final Validation Summary

All checks below were freshly executed against the release-ready remediation branch (`remediation/semantic-accuracy`, schema `2026.12.v8`, Ask cache `v8`, Blueprint version `8`, Agent analysis version `2026.12.v8`):

- **Automated backend tests (`pytest`, 6 suites, `148` collected):**
  - `test_acceptance_regressions.py`: `8` passed
  - `test_phase2_acceptance.py`: `14` passed
  - `test_v3_acceptance.py`: `26` passed (including empty-branch rejection `""` preserved while omitted `branch=None` auto-detects default branch)
  - `test_v4_acceptance.py`: `29` passed
  - `test_semantic_remediation.py`: `49` passed inside `repobrain-api` + `1` skipped (`test_37_frontend_markdown_and_xss_guard`, **4/4 assertions verified PASS** on host)
  - `test_release_completion.py`: `21` passed
  - **Result:** **`147` passed, `0` failed, `1` container-only skip** inside `repobrain-api` (**`148/148` verified** across container + host).
- **Expanded 14-repository semantic benchmark** (`Research_Assistant`, `flask`, `requests`, `click`, `express`, `fastapi`, `gin`, `zod`, `gson`, plus 5 unseen repos: `pallets/itsdangerous`, `vercel/ms`, `postmanlabs/httpbin`, `charmbracelet/gum`, `encode/httpx`): **14/14 PASS**, `1.0000` precision/recall/F1 across classification (`14/14`), active DB detection (`1/1`), ORM detection (`1/1`), testing frameworks (`21/21` incl. Go stdlib `testing`, `testify`, `Mocha`, `Supertest`), entrypoints (`11/11` with `None` for reusable libraries), route extraction (`94/94`), and LangGraph workflow extraction (`3/3`), plus **14/14** cross-page consistency and `0` failures. *(Benchmark scope does not imply universal repository accuracy.)*
- **Expanded database & ORM evaluation (`validation/run_db_orm_eval.py`):** **11/11** independent fixtures passed (`1.0000` precision/recall/F1 across PostgreSQL, SQLite, MySQL incl. `mysql2/promise`, MongoDB, Redis as cache, SQLAlchemy, Prisma, optional DB extras, multi-DB configs, doc/JSON-only mentions, configured-but-unused URL defaults, and commented-out imports) plus live checks on `Research_Assistant` (`SQLite` + `SQLAlchemy`) and `NeuroRoute` (`PostgreSQL` + `SQLAlchemy`).
- **Final Agent severity audit & `include_llm=False` fix:**
  - `Hello-World` deterministic Agents check (`include_llm=False`) previously stayed `running` past 60s because `ask_llm_for_json()` and `CoordinatorAgent._coordinate()` ignored `include_llm=False`. Both now honor `include_llm`, `cancel_event`, and `deadline`: `Hello-World` now completes in **`1.03s`** (`status: completed`, `analysis_version: 2026.12.v8`, `3` findings, `llm_used: False`).
  - `Research_Assistant` live `v8` run `23b58df9e1f34153aaf7c89bb83866a3` completed in **`69.5s`** with **`37` findings** (`0` high, `23` medium, `4` low, `10` info; `37/37` critic-verified): `backend/llm.py` reclassified as `info` (`Shared hub dependency: llm.py (high fan-in observation)`), `Security baseline verified` reclassified as `info` (status observation, not a vulnerability), and baseline checks in Quality/Dependency set to `info`. Ask Repo reconciles exact counts (`Showing 7 finding(s) across security, performance (37 total across all agents)`).
- **Cache & upgrade version consistency (`v7 → v8`):** Verified against existing `Research_Assistant` data without deletion — pre-refresh `GET /agents` surfaced `is_stale: true` (`analysis_version: null` vs `2026.12.v8`), pre-refresh `GET /blueprint?allow_empty=true` surfaced `stale: true` (`version: "7"`), `POST /blueprint/generate` refreshed to `"8"`, Ask Repo uses `_ASK_CACHE_VERSION = "v8"`, and Overview consumes `SCHEMA_VERSION = "2026.12.v8"`.
- **Presentation Q&A (`Research_Assistant`, 9/9 grounded):** All 9 demo questions (`purpose`, `frontend/backend`, `database`, `API endpoints`, `LangGraph workflow`, `research request lifecycle`, `workflow/workflow_plugin impact`, `security/performance issues`, `rebuild guide`) returned `mode=grounded` via deterministic canonical handlers with verifiable `file:line` citations.
- **Frontend verification & production build:** `infra/compose/docker-compose.dev.yml` bind mount fixed (`/app`, `/app/node_modules`, `/app/.next`); Overview SSR hydrates `initialInsights`; `CreateRepoForm` omits `branch` when blank for auto-detection; `npx tsc --noEmit` and `eslint` passed (`0` errors, `8` warnings); isolated production `NODE_ENV=production pnpm build` succeeded cleanly (`21` routes, `5.6s`).
- **Cross-repository browser audit (`Chromium` + `Playwright WebKit`):** **140/140 HTTP 200** across 14 repos × 10 pages, `0` page errors, `0` `[None]` placeholders, `0` bad `${BACKEND_URL}` or HTTP-method links, `0` raw `**`, and `0` horizontal overflow in Playwright WebKit. *(Real macOS Safari Desktop `safaridriver` returned HTTP 500 because `Develop → Allow Remote Automation` is disabled; not bypassed. Manual checklist is documented in the pre-merge release report.)*
- **Isolated fresh Docker Compose install (`-p repobrain-clean`):** Built fresh images on isolated network/volumes/ports (`APP_ENV=production`, production `next build && next start`), ran `alembic upgrade head` (`39` tables, `pgvector` available & enabled, head `20261222_add_intel_orm_tables`), ingested `octocat/Hello-World` without specifying branch (auto-detected `master`, reached `ready`), passed `10/10` production pages HTTP 200, grounded Ask Repo 200, Blueprint generation + `postgres`/`api` restart persistence (`repo_survived: true`, `blueprint_survived: true`), and `DELETE` (`200` → `404`). *(The prior 60s `Hello-World` Agents cutoff was subsequently fixed via `include_llm=False` gating and verified at `1.03s`.)*
- **Security & resilience:** `79` endpoints scanned (`0` high or low leak findings, `7/7` URL/branch, `5/5` traversal, `2/2` cross-repo isolation, `prompt_injection_passed: true`, `overall_security_pass: true`); `run_v3_fresh_install.py`: **6/6 PASS** including fast-failed nonexistent-URL `failed_ingestion` (`"Repository not found"`), `delete_during_reindex`, concurrent create/delete, `agent_cancel_and_retry`, and `postgres`/`worker`/`api` restart recovery.

## Known Technical Limitations

- **Static analysis boundaries:** Runtime reflection, monkey-patching, dynamic `require()`/`importlib`, and framework-level DI cannot be reconstructed completely via static analysis. Unresolved or polymorphic targets are surfaced explicitly as `STATIC_INFERRED` or `DYNAMIC_POSSIBLE` rather than confirmed dependencies.
- **Framework routing vs. app endpoints:** Reusable libraries/frameworks (e.g., Flask, FastAPI, Express, Gin) implement routing infrastructure rather than concrete deployed endpoints, so Blueprint API counts remain `0` and confidence shows `0%` when no concrete routes exist.
- **Coverage measurement:** RepoBrain detects test files and test frameworks statically; it does not execute untrusted repository test suites and therefore reports coverage as **not measured** rather than zero.
- **Single-user scope:** No built-in multi-tenant authentication/RBAC; run locally or behind controlled network access.
- **Memory footprint:** Running PostgreSQL, Neo4j, Redis, Celery, API, and Next.js simultaneously requires sufficient Docker memory (avoid running two Neo4j stacks concurrently under tight Docker Desktop memory caps).

## License

MIT
