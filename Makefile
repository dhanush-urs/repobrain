DOCKER_COMPOSE := $(shell command -v docker-compose 2> /dev/null || echo "docker compose")

.PHONY: up down logs restart api-shell api-worker-shell postgres-shell neo4j-shell web-shell dev-clean

up:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml up -d --build && \
	(echo "" && echo "BUILD STATUS: SUCCESS" && echo "OPEN NOW:" && echo "http://localhost:3000")

down:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml down

logs:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml logs -f

restart:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml down -v
	$(MAKE) up

# ---------------------------------------------------------------------------
# dev-clean — recover from Next.js ChunkLoadError / stale HMR state
#
# Use when you see:
#   "ChunkLoadError: Loading chunk app/repos/[repoId]/page failed"
#   "Application Error — unexpected runtime error" after repeated hot reloads
#
# Steps:
#   1. make down          — stop all containers
#   2. Deletes .next      — clears compiled chunks and webpack/turbopack cache
#   3. make up            — rebuild and restart with a clean Next.js state
#   4. Hard refresh       — Cmd+Shift+R (macOS) or Ctrl+Shift+R (Linux/Windows)
#                           to clear browser chunk cache for localhost
# ---------------------------------------------------------------------------
dev-clean:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml down
	rm -rf apps/web/.next
	@echo ""
	@echo "✓ Next.js cache cleared (.next deleted)"
	@echo "→ Running: make up"
	$(MAKE) up
	@echo ""
	@echo "✓ Dev environment restarted cleanly"
	@echo "→ Hard refresh your browser: Cmd+Shift+R (macOS) or Ctrl+Shift+R"

api-shell:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec api bash

api-worker-shell:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec worker bash

postgres-shell:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec postgres psql -U repobrain -d repobrain

neo4j-shell:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec neo4j cypher-shell -u neo4j -p repobrainneo4j

web-shell:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec web sh