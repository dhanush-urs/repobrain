# Second-pass repair and acceptance status

Basis: bundled README, docs/REPOBRAIN_SOURCE_OF_TRUTH.md, lifecycle and architecture documentation, RELEASE_READINESS_REPORT.md, existing source and tests. Project search returned no additional indexed requirements. Historical reports are not evidence of a successful current run.

## Changes
- Correct development web bind mount and node_modules volume to match Dockerfile WORKDIR.
- Wait for Redis, Neo4j and API readiness; readiness now returns HTTP 503 when dependencies are unavailable. API startup fails rather than silently accepting a failed database migration.
- Make startup wait for Compose health checks; ordinary restart preserves database volumes. Use Compose v2 and explicit root environment file.
- Production Compose uses pgvector PostgreSQL, shares the actual application data directory and maps the host Ollama gateway.
- Align default LLM and storage environment variable with application configuration; update README.
- Fix pytest import path, duplicate import, standalone Next.js tracing root and root package lock importer mismatch. Exclude runtime data from API Docker build context.
- Add scripts/smoke_e2e.py for a fresh or existing repository via frontend proxy. It checks service readiness, worker, LLM, ingestion, file listing, intelligence, graph summary, hotspots, search, grounded answer and blueprint generation. This is a smoke test, not a complete semantic correctness or browser test.

## Actual validation
- Python compileall on app, alembic and backend tests: passed.
- Alembic heads: one head, 20260918_add_missing.
- Both Compose files parse as YAML: passed (not Docker Compose runtime validation).
- Isolated mixed-language symbol graph regression: 1 passed.
- Smoke script --help: passed; live execution not performed.
- Backend suite collection blocked by missing redis package; installation attempt failed (no package available in this environment).
- Docker, Ollama and pnpm unavailable; frontend dependency installation/build, actual migrations, worker execution, real model generation and browser tests not verified.

## Local acceptance
From repobrain root, copy .env.example to .env if missing. Start host Ollama and pull gemma3:4b. Run make up. Then run:

    python3 scripts/smoke_e2e.py https://github.com/pallets/markupsafe.git --branch main --query def
    docker compose --env-file .env -f infra/compose/docker-compose.dev.yml exec api python -m pytest

For frontend typecheck and browser suite, use pnpm install from repository root, pnpm typecheck, then from apps/web run pnpm exec playwright install chromium and pnpm test:e2e. Existing browser tests may assume particular repository fixtures. Do not treat smoke success alone as full acceptance: inspect actual citations against files, graph edge correctness, cross-repository isolation, refresh/reindex, PR impact, onboarding, recovery and browser interactions. No claim of complete end-to-end verification is made.
