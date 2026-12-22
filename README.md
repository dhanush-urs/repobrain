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

1. **Overview** — File/language breakdown, canonical README summary, static manifest dependency categorization (`direct`, `optional`, `dev`, `build`, `testing_frameworks`), and repository actions (reindex, safe delete).
2. **Graph** — Interactive file and symbol dependency graph with `STATIC_VERIFIED`, `STATIC_INFERRED`, and `DYNAMIC_POSSIBLE` provenance badges.
3. **Agents** — Background multi-agent analysis with scheduling, progress reporting, cancellation, retry, timeout recovery, and user-defined objectives.
4. **Impact** — Inheritance-aware impact analysis distinguishing statically verified calls/overrides from possible dynamic dispatch.
5. **Flows** — Execution path tracing supporting bare, exact, and qualified symbol names (e.g., `app.handle`).
6. **Files** — Repository file browser with syntax highlighting, sticky header, and direct `?path=&line=` deep linking.
7. **Search** — Combined symbol, file-path, and content search scoped per repository.
8. **Ask Repo** — Deterministic symbol-location fast-path (works even with the LLM offline), contradiction guarding against overload stubs, clickable source references, ambiguity detection, and uncertainty fallbacks.
9. **Blueprint** — PostgreSQL-persisted architectural reconstruction scoped to repository ID, commit SHA, and analysis version, with stale invalidation on reindex and honest `0%` confidence when no section evidence exists.
10. **Guided Demo** — Walkthrough generation grounded in repository structure and honest test-detection vs. coverage-not-measured reporting.

## Architecture & Tech Stack

- **Frontend:** Next.js 15 (App Router), React, TypeScript, Tailwind CSS (`apps/web/`)
- **Backend:** FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 (`apps/api/`)
- **Database:** PostgreSQL 16 + `pgvector` (39 tables managed exclusively via Alembic migrations)
- **Graph Store:** Neo4j 5.26
- **Async Queue:** Redis 7 + Celery worker & beat
- **Default LLM:** Local Ollama (`gemma3:4b`); optional Gemini (`google-genai`) or NVIDIA NIM

Key documentation:
- [docs/REPOBRAIN_ARCHITECTURE.md](docs/REPOBRAIN_ARCHITECTURE.md)
- [docs/REPOBRAIN_DATA_FLOW.md](docs/REPOBRAIN_DATA_FLOW.md)
- [docs/INDEXING_LIFECYCLE.md](docs/INDEXING_LIFECYCLE.md)
- [docs/AGENT_SYSTEM_V2.md](docs/AGENT_SYSTEM_V2.md)
- [docs/SELF_HEALING.md](docs/SELF_HEALING.md)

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
# Backend acceptance & regression tests
docker compose -f infra/compose/docker-compose.dev.yml exec -e PYTHONPATH=/app api \
  pytest -q --import-mode=importlib \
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

All checks below were freshly executed against the release codebase:

- **80-check pinned acceptance matrix** (`flask`, `requests`, `click`, `express`, `fastapi`, `gin`, `zod`, `gson` × 10 interfaces): **80/80 PASS** (`60/60` on original six, `20/20` on `zod`/`gson`, zero bad citations, zero leaks, `not_found` negative check passed, Blueprint restart persistence verified).
- **Unseen generalization repositories:** `pallets/itsdangerous` (`Python`, 60 files) and `vercel/ms` (`TypeScript`, 23 files) ingested, verified (`deterministic_verified` Ask Repo, Blueprint, Guided Demo), and cleanly deleted (`neo4j_cleaned: true`, `files_removed: true`).
- **Automated backend tests (`pytest`):** **77/77 PASS** across `test_acceptance_regressions.py`, `test_phase2_acceptance.py`, `test_v3_acceptance.py`, and `test_v4_acceptance.py`.
- **Frontend verification:** `npx tsc --noEmit` and `NODE_ENV=production pnpm build` succeeded cleanly (21 routes). Playwright 80-page audit returned **80/80 HTTP 200** (`0` page errors, `0` 4xx/5xx; 1 hydration warning on `fastapi/Files`). Interactive browser checks passed Ask Repo → Files deep-link (`line=1010`), XSS escaping (`0` injected tags), and UI delete flow (`404` post-delete, redirect to `/repos`).
- **Isolated clean Docker install:** Built fresh images on isolated volumes (`APP_ENV=production`), initialized PostgreSQL exclusively via `alembic upgrade head` (39 tables, `pgvector 1.0.0`), verified Celery + Ollama `gemma3:4b` + `/health/ready`, ingested `pallets/itsdangerous`, verified all 10 API endpoints, and verified restart persistence across `postgres`/`api`/`worker`.
- **Security & deletion races:** 79 API endpoints scanned (`0` high or low leak findings), `7/7` URL/branch rejections, `5/5` path-traversal blocks, `2/2` cross-repo isolation checks, `5/5` SSRF host blocks, `http.followRedirects=false`, clone timeout + 500 MB size limit, embedded README/comment prompt-injection probe treated as data (`leaked_dsn: false`), and deletion during both active ingestion and active agent execution left `0` orphan rows (`not_recreated: true`).

## Known Technical Limitations

- **Static analysis boundaries:** Runtime reflection, monkey-patching, dynamic `require()`/`importlib`, and framework-level DI cannot be reconstructed completely via static analysis. Unresolved or polymorphic targets are surfaced explicitly as `STATIC_INFERRED` or `DYNAMIC_POSSIBLE` rather than confirmed dependencies.
- **Framework routing vs. app endpoints:** Reusable libraries/frameworks (e.g., Flask, FastAPI, Express, Gin) implement routing infrastructure rather than concrete deployed endpoints, so Blueprint API counts remain `0` and confidence shows `0%` when no concrete routes exist.
- **Coverage measurement:** RepoBrain detects test files and test frameworks statically; it does not execute untrusted repository test suites and therefore reports coverage as **not measured** rather than zero.
- **Single-user scope:** No built-in multi-tenant authentication/RBAC; run locally or behind controlled network access.
- **Memory footprint:** Running PostgreSQL, Neo4j, Redis, Celery, API, and Next.js simultaneously requires sufficient Docker memory (avoid running two Neo4j stacks concurrently under tight Docker Desktop memory caps).

## License

MIT
