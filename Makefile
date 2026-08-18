DOCKER_COMPOSE := $(shell command -v docker-compose 2> /dev/null || echo "docker compose")

.PHONY: up down logs restart api-shell api-worker-shell postgres-shell neo4j-shell web-shell ollama-shell dev-clean doctor

doctor:
	@./scripts/doctor.sh

up:
	@echo "Checking Mac host Ollama..."
	@if curl -s -f http://localhost:11434/api/tags > /dev/null; then \
		echo "✓ Ollama reachable"; \
		if curl -s http://localhost:11434/api/tags | grep -q "gemma3:4b"; then \
			echo "✓ gemma3:4b available"; \
			echo "Running generation test..."; \
			if curl -s http://localhost:11434/api/generate -H "Content-Type: application/json" -d '{"model": "gemma3:4b", "prompt": "Return exactly: OLLAMA_WORKS", "stream": false}' | grep -q "OLLAMA_WORKS"; then \
				echo "✓ LLM generation test passed"; \
			else \
				echo "⚠ LLM generation test failed"; \
			fi; \
		else \
			echo "⚠ gemma3:4b unavailable. Run: ollama pull gemma3:4b"; \
		fi; \
	else \
		echo "⚠ Ollama unavailable. RepoBrain started, but Ask Repo LLM generation is unavailable."; \
	fi
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml up -d --build
	@echo ""
	@echo "RepoBrain startup"
	@echo "✓ PostgreSQL"
	@echo "✓ Redis"
	@echo "✓ Neo4j"
	@echo "✓ API"
	@echo "✓ Worker"
	@echo "✓ Frontend"
	@echo "RepoBrain is ready."
	@echo "OPEN NOW: http://localhost:3000"

up-classic:
	DOCKER_BUILDKIT=0 COMPOSE_DOCKER_CLI_BUILD=0 $(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml up -d --build

clean-builder:
	docker builder prune -af
	docker system prune -af --volumes

up-api:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml up -d --build api postgres redis neo4j

up-web:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml up -d --build web api postgres redis neo4j

up-worker:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml up -d --build worker api postgres redis neo4j

test-build:
	@echo "Testing compose build..."
	time $(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml build api
	@echo "Testing raw docker build..."
	time docker build -f infra/docker/api.Dockerfile apps/api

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

ollama-shell:
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec ollama bash
# ---------------------------------------------------------------------------
# clean-analysis — purge analysis data but keep infrastructure running
# ---------------------------------------------------------------------------
clean-analysis:
	@echo "Stopping containers..."
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml stop api worker
	@echo "Purging Neo4j data..."
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec neo4j cypher-shell -u neo4j -p repobrainneo4j "MATCH (n) DETACH DELETE n"
	@echo "Purging Redis data..."
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec redis redis-cli FLUSHALL
	@echo "Purging Postgres data (deleting Repositories and cascading)..."
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml exec postgres psql -U repobrain -d repobrain -c "DELETE FROM repositories;"
	@echo "Restarting services..."
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml up -d
	@echo "Analysis state cleanly wiped."

# ---------------------------------------------------------------------------
# fresh-start — completely destroy all containers and volumes, rebuild fresh
# ---------------------------------------------------------------------------
fresh-start:
	@echo "Destroying all containers and volumes..."
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml down -v --remove-orphans
	@echo "Pruning Docker caches..."
	docker system prune -af --volumes
	@echo "Rebuilding and starting services without cache..."
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml build --no-cache
	$(DOCKER_COMPOSE) -f infra/compose/docker-compose.dev.yml up -d
	@echo "System is fresh and running."

# Alias for compatibility
reset-dev: fresh-start
