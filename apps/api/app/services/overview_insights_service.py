"""
overview_insights_service.py — Aggregated repository overview intelligence.

Computes four data points from direct indexed File_DB aggregation queries:
  1. totalFiles      — count of non-ignored, non-generated, non-vendor files
  2. primaryFramework — highest-confidence application framework only
  3. languages       — file counts per detected language (top 12 + "Other")
  4. stack           — deterministic tech stack grouped by category with confidence scoring

No filesystem scans. No cache layer. No ingestion modifications.
All data is derived from the existing `files` table via repository_id-indexed queries.
"""

from __future__ import annotations

import json as _json
import logging
import math
import re
from collections import defaultdict
from pathlib import Path

from sqlalchemy import func, not_, or_, select
from sqlalchemy.orm import Session

from app.db.models.file import File

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Ignored path segments — applied as SQL LIKE filters
# ---------------------------------------------------------------------------

IGNORED_PATH_SEGMENTS: list[str] = [
    "/node_modules/",
    "/.git/",
    "/dist/",
    "/build/",
    "/coverage/",
    "/cache/",
    "/generated/",
    "/temp/",
]

# Paths that START with these segments (no leading slash — top-level directories)
IGNORED_PATH_PREFIXES: list[str] = [
    "node_modules/",
    ".git/",
    "dist/",
    "build/",
    "coverage/",
    "cache/",
    "generated/",
    "temp/",
]

# ---------------------------------------------------------------------------
# Technology classification mapping
# key: lowercase token → value: Stack_Category
# Taxonomy: Frontend | Backend | Database | Infra | AI | DevOps | Queue
# ---------------------------------------------------------------------------

TECHNOLOGY_MAPPING: dict[str, str] = {
    # Frontend
    "react": "Frontend",
    "next": "Frontend",
    "next.js": "Frontend",
    "vue": "Frontend",
    "angular": "Frontend",
    "svelte": "Frontend",
    "astro": "Frontend",
    "tailwind": "Frontend",
    "tailwindcss": "Frontend",
    "tailwind css": "Frontend",
    "vite": "Frontend",
    "webpack": "Frontend",
    "parcel": "Frontend",
    "nuxt": "Frontend",
    "remix": "Frontend",
    "gatsby": "Frontend",
    "electron": "Frontend",
    "solid": "Frontend",
    "solidjs": "Frontend",
    "qwik": "Frontend",
    "htmx": "Frontend",
    # Backend — application frameworks only
    "fastapi": "Backend",
    "django": "Backend",
    "flask": "Backend",
    "express": "Backend",
    "nestjs": "Backend",
    "nest.js": "Backend",
    "koa": "Backend",
    "hapi": "Backend",
    "fastify": "Backend",
    "spring": "Backend",
    "spring boot": "Backend",
    "rails": "Backend",
    "laravel": "Backend",
    "gin": "Backend",
    "fiber": "Backend",
    "actix": "Backend",
    "axum": "Backend",
    "echo": "Backend",
    "chi": "Backend",
    "phoenix": "Backend",
    "sinatra": "Backend",
    "aiohttp": "Backend",
    "tornado": "Backend",
    "starlette": "Backend",
    "litestar": "Backend",
    "sanic": "Backend",
    # Backend — ORM / data layer (shown in Backend, not separate)
    "sqlalchemy": "Backend",
    "prisma": "Backend",
    "typeorm": "Backend",
    "sequelize": "Backend",
    "alembic": "Backend",
    "pydantic": "Backend",
    "hibernate": "Backend",
    "jpa": "Backend",
    "mybatis": "Backend",
    "drizzle": "Backend",
    "mongoose": "Backend",
    # Database
    "postgres": "Database",
    "postgresql": "Database",
    "mysql": "Database",
    "mariadb": "Database",
    "sqlite": "Database",
    "mongodb": "Database",
    "redis": "Database",
    "elasticsearch": "Database",
    "cassandra": "Database",
    "dynamodb": "Database",
    "neo4j": "Database",
    "supabase": "Database",
    "planetscale": "Database",
    "cockroachdb": "Database",
    "clickhouse": "Database",
    "influxdb": "Database",
    "meilisearch": "Database",
    "typesense": "Database",
    # Infra
    "docker": "Infra",
    "kubernetes": "Infra",
    "k8s": "Infra",
    "nginx": "Infra",
    "caddy": "Infra",
    "traefik": "Infra",
    "aws": "Infra",
    "gcp": "Infra",
    "azure": "Infra",
    "vercel": "Infra",
    "netlify": "Infra",
    "heroku": "Infra",
    "fly.io": "Infra",
    "cloudflare": "Infra",
    "pulumi": "Infra",
    "terraform": "Infra",
    "ansible": "Infra",
    "vault": "Infra",
    # AI / ML
    "langchain": "AI",
    "openai": "AI",
    "anthropic": "AI",
    "gemini": "AI",
    "transformers": "AI",
    "pytorch": "AI",
    "tensorflow": "AI",
    "keras": "AI",
    "scikit-learn": "AI",
    "sklearn": "AI",
    "huggingface": "AI",
    "llama": "AI",
    "ollama": "AI",
    "llamaindex": "AI",
    "llama-index": "AI",
    "chromadb": "AI",
    "pinecone": "AI",
    "weaviate": "AI",
    "qdrant": "AI",
    "faiss": "AI",
    "sentence-transformers": "AI",
    "spacy": "AI",
    "nltk": "AI",
    "xgboost": "AI",
    "lightgbm": "AI",
    "catboost": "AI",
    "numpy": "AI",
    "pandas": "AI",
    "scipy": "AI",
    "matplotlib": "AI",
    "seaborn": "AI",
    "plotly": "AI",
    # DevOps
    "github-actions": "DevOps",
    "github actions": "DevOps",   # canonical display name variant
    "gitlab-ci": "DevOps",
    "gitlab ci": "DevOps",
    "jenkins": "DevOps",
    "circleci": "DevOps",
    "travis": "DevOps",
    "travis ci": "DevOps",
    "drone": "DevOps",
    "argocd": "DevOps",
    "helm": "DevOps",
    "prometheus": "DevOps",
    "grafana": "DevOps",
    "datadog": "DevOps",
    "sentry": "DevOps",
    "sonarqube": "DevOps",
    "fluentd": "DevOps",
    "loki": "DevOps",
    "jaeger": "DevOps",
    "opentelemetry": "DevOps",
    # Queue / Workers
    "celery": "Queue",
    "dramatiq": "Queue",
    "rq": "Queue",
    "rabbitmq": "Queue",
    "kafka": "Queue",
    "nats": "Queue",
    "bull": "Queue",
    "bullmq": "Queue",
    "sidekiq": "Queue",
    "resque": "Queue",
    "faktory": "Queue",
    "temporal": "Queue",
    "prefect": "Queue",
    "airflow": "Queue",
    "dagster": "Queue",
    # Language runtimes / build tools (returned by framework_detector)
    "go modules": "Backend",
    "go module": "Backend",
    "rust cargo": "Backend",
    "rust": "Backend",
    "spring boot": "Backend",
    # Static/generic catch-all
    "static html/css/javascript": "Frontend",
    "static html": "Frontend",
}

# ---------------------------------------------------------------------------
# APPLICATION FRAMEWORKS — only these are eligible for primaryFramework
# These are user-facing application frameworks, not infra/tooling/libraries.
# ---------------------------------------------------------------------------
APPLICATION_FRAMEWORKS: set[str] = {
    # Python
    "FastAPI", "Django", "Flask", "Starlette", "Litestar", "Sanic", "Tornado", "aiohttp",
    # JavaScript/TypeScript
    "Next.js", "React", "Vue", "Angular", "Svelte", "Nuxt.js", "Remix", "Gatsby",
    "Express", "NestJS", "Fastify", "Koa", "Hapi",
    # Java/Kotlin
    "Spring", "Spring Boot",
    # Ruby
    "Rails", "Sinatra",
    # PHP
    "Laravel",
    # Go
    "Gin", "Fiber", "Echo",
    # Rust
    "Actix", "Axum",
    # Elixir
    "Phoenix",
}

# ---------------------------------------------------------------------------
# Confidence tiers for signal sources
# HIGH = 1.0, MEDIUM = 0.6, LOW = 0.3
# Technologies below MIN_CONFIDENCE_THRESHOLD are suppressed.
# ---------------------------------------------------------------------------
MIN_CONFIDENCE_THRESHOLD = 0.50  # minimum confidence to surface a technology

# Minimum number of distinct files that must signal a technology for it to appear.
# Config-origin signals are exempt (single-file by nature and high-confidence).
MIN_FILE_COUNT_THRESHOLD = 2  # at least 2 files must reference the technology

# Path segments that indicate low-confidence context (docs, examples, tests)
LOW_CONFIDENCE_PATH_SEGMENTS: set[str] = {
    "docs", "doc", "documentation",
    "examples", "example",
    "benchmarks", "benchmark",
    "tests", "test", "spec", "specs",
    "tutorial", "tutorials",
    "fixtures", "fixture",
    "samples", "sample",
    "demo", "demos",
    "playground", "playgrounds",
    "notebooks", "notebook",
    "contrib", "third_party",
    "vendor",
}

# Monorepo workspace directory names — files in these get a workspace-context boost
MONOREPO_WORKSPACE_DIRS: set[str] = {
    "apps", "packages", "services", "backend", "frontend",
    "workers", "api", "web", "server", "client",
    "libs", "lib", "modules", "src",
}

# Java-specific detection patterns for Spring ecosystem
JAVA_SPRING_PATTERNS = [
    "@SpringBootApplication",
    "@RestController",
    "@Controller",
    "@Service",
    "@Repository",
    "@Component",
    "@Autowired",
    "@RequestMapping",
    "@GetMapping",
    "@PostMapping",
    "import org.springframework",
    "import javax.servlet",
    "import jakarta.servlet",
]

JAVA_SPRING_CONFIG_FILES = {
    "application.properties",
    "application.yml",
    "application.yaml",
    "application-dev.properties",
    "application-prod.properties",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
}

# ---------------------------------------------------------------------------
# Canonical name map — applied BEFORE category lookup
# key: lowercase token → value: display name
# ---------------------------------------------------------------------------

CANONICAL_NAME_MAP: dict[str, str] = {
    "next": "Next.js",
    "next.js": "Next.js",
    "nuxt": "Nuxt.js",
    "nestjs": "NestJS",
    "nest.js": "NestJS",
    "tailwindcss": "Tailwind CSS",
    "tailwind": "Tailwind CSS",
    "tailwind css": "Tailwind CSS",
    "postgresql": "Postgres",
    "postgres": "Postgres",
    "mongodb": "MongoDB",
    "elasticsearch": "Elasticsearch",
    "dynamodb": "DynamoDB",
    "neo4j": "Neo4j",
    "supabase": "Supabase",
    "planetscale": "PlanetScale",
    "cockroachdb": "CockroachDB",
    "github-actions": "GitHub Actions",
    "github actions": "GitHub Actions",
    "gitlab-ci": "GitLab CI",
    "gitlab ci": "GitLab CI",
    "circleci": "CircleCI",
    "travis": "Travis CI",
    "travis ci": "Travis CI",
    "argocd": "ArgoCD",
    "kubernetes": "Kubernetes",
    "k8s": "Kubernetes",
    "docker": "Docker",
    # Language runtimes (returned by framework_detector as display strings)
    "go modules": "Go Modules",
    "go module": "Go Modules",
    "rust cargo": "Rust / Cargo",
    "spring boot": "Spring Boot",
    "static html/css/javascript": "HTML/CSS/JS",
    "nginx": "Nginx",
    "redis": "Redis",
    "celery": "Celery",
    "vite": "Vite",
    "webpack": "Webpack",
    "parcel": "Parcel",
    "remix": "Remix",
    "gatsby": "Gatsby",
    "electron": "Electron",
    "astro": "Astro",
    "angular": "Angular",
    "svelte": "Svelte",
    "vue": "Vue",
    "react": "React",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "express": "Express",
    "fastify": "Fastify",
    "koa": "Koa",
    "hapi": "Hapi",
    "gin": "Gin",
    "fiber": "Fiber",
    "actix": "Actix",
    "axum": "Axum",
    "echo": "Echo",
    "chi": "Chi",
    "phoenix": "Phoenix",
    "sinatra": "Sinatra",
    "aiohttp": "aiohttp",
    "tornado": "Tornado",
    "starlette": "Starlette",
    "litestar": "Litestar",
    "sanic": "Sanic",
    "alembic": "Alembic",
    "pydantic": "Pydantic",
    "dramatiq": "Dramatiq",
    "mysql": "MySQL",
    "mariadb": "MariaDB",
    "sqlite": "SQLite",
    "cassandra": "Cassandra",
    "clickhouse": "ClickHouse",
    "influxdb": "InfluxDB",
    "meilisearch": "Meilisearch",
    "typesense": "Typesense",
    "gcp": "GCP",
    "azure": "Azure",
    "fly.io": "Fly.io",
    "cloudflare": "Cloudflare",
    "pulumi": "Pulumi",
    "terraform": "Terraform",
    "ansible": "Ansible",
    "vault": "Vault",
    "scikit-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "huggingface": "HuggingFace",
    "llamaindex": "LlamaIndex",
    "llama-index": "LlamaIndex",
    "chromadb": "ChromaDB",
    "pinecone": "Pinecone",
    "weaviate": "Weaviate",
    "qdrant": "Qdrant",
    "faiss": "FAISS",
    "sentence-transformers": "Sentence Transformers",
    "spacy": "spaCy",
    "nltk": "NLTK",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "keras": "Keras",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "catboost": "CatBoost",
    "numpy": "NumPy",
    "pandas": "Pandas",
    "scipy": "SciPy",
    "matplotlib": "Matplotlib",
    "seaborn": "Seaborn",
    "plotly": "Plotly",
    "spring boot": "Spring Boot",
    "spring": "Spring",
    "hibernate": "Hibernate",
    "jpa": "JPA",
    "mybatis": "MyBatis",
    "sqlalchemy": "SQLAlchemy",
    "typeorm": "TypeORM",
    "prisma": "Prisma",
    "sequelize": "Sequelize",
    "drizzle": "Drizzle",
    "mongoose": "Mongoose",
    "sonarqube": "SonarQube",
    "prometheus": "Prometheus",
    "grafana": "Grafana",
    "datadog": "Datadog",
    "sentry": "Sentry",
    "opentelemetry": "OpenTelemetry",
    "jaeger": "Jaeger",
    "loki": "Loki",
    "fluentd": "Fluentd",
    "rabbitmq": "RabbitMQ",
    "kafka": "Kafka",
    "nats": "NATS",
    "bull": "Bull",
    "bullmq": "BullMQ",
    "sidekiq": "Sidekiq",
    "resque": "Resque",
    "faktory": "Faktory",
    "temporal": "Temporal",
    "prefect": "Prefect",
    "airflow": "Airflow",
    "dagster": "Dagster",
    "solid": "Solid.js",
    "solidjs": "Solid.js",
    "qwik": "Qwik",
    "htmx": "HTMX",
    "rails": "Rails",
    "laravel": "Laravel",
    "vercel": "Vercel",
    "netlify": "Netlify",
    "heroku": "Heroku",
    "aws": "AWS",
    "rq": "RQ",
    "helm": "Helm",
    "argocd": "ArgoCD",
    "drone": "Drone",
}

# Config file basenames → (technology_token, confidence)
# HIGH confidence = framework-specific config files
# MEDIUM confidence = lockfiles, build files
CONFIG_FILE_SIGNALS: dict[str, tuple[str | None, float]] = {
    # JavaScript ecosystem
    "package.json": (None, 0.0),           # no single tech — refined by other signals
    "package-lock.json": (None, 0.0),
    "yarn.lock": (None, 0.0),
    "pnpm-lock.yaml": (None, 0.0),
    # Python ecosystem
    "requirements.txt": (None, 0.0),
    "pyproject.toml": (None, 0.0),
    "Pipfile": (None, 0.0),
    "poetry.lock": (None, 0.0),
    "setup.py": (None, 0.0),
    "setup.cfg": (None, 0.0),
    # Framework-specific configs — HIGH confidence
    "next.config.js": ("next", 1.0),
    "next.config.ts": ("next", 1.0),
    "next.config.mjs": ("next", 1.0),
    "tailwind.config.js": ("tailwindcss", 1.0),
    "tailwind.config.ts": ("tailwindcss", 1.0),
    "tailwind.config.cjs": ("tailwindcss", 1.0),
    "vite.config.ts": ("vite", 1.0),
    "vite.config.js": ("vite", 1.0),
    "vite.config.mjs": ("vite", 1.0),
    "astro.config.mjs": ("astro", 1.0),
    "astro.config.ts": ("astro", 1.0),
    "nuxt.config.ts": ("nuxt", 1.0),
    "nuxt.config.js": ("nuxt", 1.0),
    "angular.json": ("angular", 1.0),
    "svelte.config.js": ("svelte", 1.0),
    "svelte.config.ts": ("svelte", 1.0),
    "remix.config.js": ("remix", 1.0),
    "gatsby-config.js": ("gatsby", 1.0),
    "gatsby-config.ts": ("gatsby", 1.0),
    "nest-cli.json": ("nestjs", 1.0),
    "manage.py": ("django", 1.0),
    # Infrastructure — HIGH confidence
    "Dockerfile": ("docker", 1.0),
    "docker-compose.yml": ("docker", 1.0),
    "docker-compose.yaml": ("docker", 1.0),
    "compose.yml": ("docker", 1.0),
    "compose.yaml": ("docker", 1.0),
    # Java/JVM — MEDIUM confidence (pom.xml alone doesn't confirm Spring)
    "pom.xml": ("spring", 0.6),
    "build.gradle": ("spring", 0.6),
    "build.gradle.kts": ("spring", 0.6),
    "application.properties": ("spring", 0.7),
    "application.yml": ("spring", 0.7),
    "application.yaml": ("spring", 0.7),
    # Infrastructure as code — HIGH confidence
    "terraform.tf": ("terraform", 1.0),
    "main.tf": ("terraform", 1.0),
    "variables.tf": ("terraform", 1.0),
    "Pulumi.yaml": ("pulumi", 1.0),
    "helmfile.yaml": ("helm", 1.0),
    "Chart.yaml": ("helm", 1.0),
    # Observability
    "prometheus.yml": ("prometheus", 1.0),
    "prometheus.yaml": ("prometheus", 1.0),
    # CI/CD
    "Jenkinsfile": ("jenkins", 1.0),
    ".travis.yml": ("travis", 1.0),
    "sonar-project.properties": ("sonarqube", 1.0),
    # Go / Rust
    "go.mod": (None, 0.0),
    "Cargo.toml": (None, 0.0),
}


def _build_ignored_paths_filter():
    """
    Build a single SQLAlchemy OR filter that excludes all Ignored_Paths segments.
    Matches both:
      - paths containing '/node_modules/' (nested: src/node_modules/pkg)
      - paths starting with 'node_modules/' (top-level: node_modules/pkg)
    Used by all three aggregation methods — defined once, reused everywhere.
    """
    conditions = []
    for seg in IGNORED_PATH_SEGMENTS:
        conditions.append(File.path.contains(seg))
    for prefix in IGNORED_PATH_PREFIXES:
        conditions.append(File.path.startswith(prefix))
    return or_(*conditions)


class OverviewInsightsService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_overview_insights(self, repo_id: str) -> dict:
        """
        Aggregate overview insights for a repository via direct File_DB queries.

        Always returns a complete response with all keys, even on partial failure.
        Returns:
            {
                "totalFiles": <int>,
                "primaryFramework": <str | None>,
                "languages": [{"name": <str>, "count": <int>}, ...],
                "stack": {"Frontend": [...], "Backend": [...], ...}
            }
        """
        from app.db.models.repository import Repository as RepositoryModel

        total_files = 0
        languages: list[dict] = []
        stack: dict[str, list[str]] = {}
        primary_framework: str | None = None

        try:
            total_files = self._count_files(repo_id)
        except Exception as e:
            logger.warning("[OverviewInsights] _count_files error for %s: %s", repo_id, e)

        try:
            languages = self._get_language_distribution(repo_id)
        except Exception as e:
            logger.warning("[OverviewInsights] _get_language_distribution error for %s: %s", repo_id, e)

        try:
            stack, primary_framework = self._detect_stack_with_primary(repo_id)
        except Exception as e:
            logger.warning("[OverviewInsights] _detect_stack error for %s: %s", repo_id, e)

        # ── Guarantee: seed stack from Repository-level detection ─────────────
        # Repository.detected_frameworks is written by framework_detector.py
        # during the CLASSIFY stage. It is always available for any indexed repo
        # regardless of whether File.framework_hints/imports_list were populated.
        # If file-level signal detection already found the framework, this is a
        # no-op (deduplicated by set). If it didn't, this guarantees it appears.
        try:
            repo_row = self.db.scalar(
                select(RepositoryModel).where(RepositoryModel.id == repo_id)
            )
            if repo_row:
                stack = self._merge_repo_level_signals(stack, repo_row, primary_framework)
                # Also update primary_framework if not set yet
                if not primary_framework and repo_row.detected_frameworks:
                    tokens = [t.strip() for t in repo_row.detected_frameworks.split(",") if t.strip()]
                    for tok in tokens:
                        display = CANONICAL_NAME_MAP.get(tok.lower(), tok)
                        if display in APPLICATION_FRAMEWORKS:
                            primary_framework = display
                            break
        except Exception as e:
            logger.warning("[OverviewInsights] repo-level seed failed for %s: %s", repo_id, e)

        return {
            "totalFiles": total_files,
            "primaryFramework": primary_framework,
            "languages": languages,
            "stack": stack,
        }

    def _merge_repo_level_signals(
        self,
        existing_stack: dict[str, list[str]],
        repo_row,
        primary_framework: str | None,
    ) -> dict[str, list[str]]:
        """
        Merge Repository.detected_frameworks and primary_language into the stack
        as guaranteed signals. Frameworks from the repository-level detector are
        treated as conf=1.0 (the detector already confirmed their presence).
        """
        from collections import defaultdict

        category_sets: dict[str, set[str]] = defaultdict(set)
        # Seed from existing file-level stack
        for cat, techs in existing_stack.items():
            category_sets[cat].update(techs)

        def _inject(token: str) -> None:
            tok_lower = token.strip().lower()
            if not tok_lower:
                return
            display = CANONICAL_NAME_MAP.get(tok_lower, token.strip())
            category = TECHNOLOGY_MAPPING.get(tok_lower) or TECHNOLOGY_MAPPING.get(display.lower())
            if category:
                category_sets[category].add(display)

        # Inject from detected_frameworks (comma-separated string)
        if getattr(repo_row, "detected_frameworks", None):
            for tok in repo_row.detected_frameworks.split(","):
                _inject(tok.strip())

        # Inject primary_language as a loose signal (not into stack categories,
        # but ensures the primary_framework lookup has data)
        # Primary language → well-known single-language framework defaults
        _LANG_FRAMEWORK_DEFAULTS: dict[str, tuple[str, str]] = {
            "Go": ("Go Modules", "Backend"),
            "Rust": ("Rust Cargo", "Backend"),
        }
        primary_lang = getattr(repo_row, "primary_language", None) or ""
        if primary_lang in _LANG_FRAMEWORK_DEFAULTS:
            fw, cat = _LANG_FRAMEWORK_DEFAULTS[primary_lang]
            # Only inject if no backend detected yet
            if not category_sets.get("Backend"):
                category_sets[cat].add(fw)

        return {cat: sorted(techs) for cat, techs in sorted(category_sets.items()) if techs}



    # ------------------------------------------------------------------
    # File count
    # ------------------------------------------------------------------

    def _count_files(self, repo_id: str) -> int:
        """
        Count non-ignored, non-generated, non-vendor files for a repository.
        Uses a single indexed COUNT query — no filesystem scan.
        """
        ignored_filter = _build_ignored_paths_filter()
        try:
            result = self.db.scalar(
                select(func.count(File.id)).where(
                    File.repository_id == repo_id,
                    File.is_generated.is_(False),
                    File.is_vendor.is_(False),
                    not_(ignored_filter),
                )
            )
            return result or 0
        except Exception as e:
            logger.warning("[OverviewInsights] _count_files failed for %s: %s", repo_id, e)
            return 0

    # ------------------------------------------------------------------
    # Language distribution
    # ------------------------------------------------------------------

    def _get_language_distribution(self, repo_id: str) -> list[dict]:
        """
        Return file counts per detected language, sorted descending by count
        with alphabetical tiebreak. Caps at 12 languages; aggregates the
        remainder into a single "Other" entry.

        Uses sqrt scaling so minor languages remain visible in large repos
        while dominant languages still appear proportionally larger.
        """
        ignored_filter = _build_ignored_paths_filter()
        try:
            rows = self.db.execute(
                select(File.language, func.count(File.id).label("cnt"))
                .where(
                    File.repository_id == repo_id,
                    File.language.isnot(None),
                    File.language != "",
                    File.is_generated.is_(False),
                    File.is_vendor.is_(False),
                    not_(ignored_filter),
                )
                .group_by(File.language)
                .order_by(func.count(File.id).desc(), File.language.asc())
            ).all()
        except Exception as e:
            logger.warning("[OverviewInsights] _get_language_distribution failed for %s: %s", repo_id, e)
            return []

        if not rows:
            return []

        # Cap at 12; aggregate remainder into "Other"
        MAX_LANGUAGES = 12
        if len(rows) <= MAX_LANGUAGES:
            result = [{"name": lang, "count": cnt} for lang, cnt in rows]
        else:
            top = rows[:MAX_LANGUAGES]
            other_count = sum(cnt for _, cnt in rows[MAX_LANGUAGES:])
            result = [{"name": lang, "count": cnt} for lang, cnt in top]
            result.append({"name": "Other", "count": other_count})

        # Apply sqrt scaling to the count values for chart rendering.
        # The raw counts are preserved; a separate "scaledCount" field is added
        # so the frontend can use it for bar heights while tooltips show raw counts.
        max_raw = max(e["count"] for e in result) if result else 1
        for entry in result:
            raw = entry["count"]
            # sqrt scaling: sqrt(raw) / sqrt(max_raw) * max_raw
            # This compresses large values while keeping small ones visible
            scaled = int(round(math.sqrt(raw / max_raw) * max_raw)) if max_raw > 0 else raw
            entry["scaledCount"] = max(scaled, 1)

        return result

    # ------------------------------------------------------------------
    # Stack detection with confidence scoring
    # ------------------------------------------------------------------

    def _is_low_confidence_path(self, path_str: str) -> bool:
        """Return True if the file path is in a docs/examples/tests context."""
        parts = {p.lower() for p in Path(path_str).parts}
        return bool(parts & LOW_CONFIDENCE_PATH_SEGMENTS)

    def _is_workspace_path(self, path_str: str) -> bool:
        """Return True if the file is inside a known monorepo workspace directory."""
        parts = {p.lower() for p in Path(path_str).parts}
        return bool(parts & MONOREPO_WORKSPACE_DIRS)

    def _parse_signal_tokens(self, raw_value: str) -> list[str]:
        """
        Parse a signal string (framework_hints or imports_list) into tokens.
        Handles: JSON arrays, newline-separated, comma-separated.
        """
        tokens: list[str] = []
        raw = raw_value.strip()
        if raw.startswith("["):
            try:
                parsed = _json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            except Exception:
                pass
        for token in re.split(r"[,\n]", raw):
            t = token.strip().strip('"').strip("'").strip()
            if t:
                tokens.append(t)
        return tokens

    def _resolve_token(self, raw: str) -> tuple[str | None, str | None]:
        """
        Resolve a raw token to (display_name, category).
        Returns (None, None) if the token is not a known technology.
        Skips relative imports and internal module paths.
        """
        raw_clean = raw.strip()
        if not raw_clean or raw_clean.startswith("."):
            return None, None

        top_level = raw_clean.split(".")[0].lower().strip()
        lower = raw_clean.lower().strip()

        for candidate in [lower, top_level]:
            if not candidate:
                continue
            display_name = CANONICAL_NAME_MAP.get(candidate, candidate)
            category = TECHNOLOGY_MAPPING.get(candidate)
            if category is None:
                category = TECHNOLOGY_MAPPING.get(display_name.lower())
            if category is not None:
                final_display = CANONICAL_NAME_MAP.get(lower, CANONICAL_NAME_MAP.get(top_level, raw_clean.strip()))
                return final_display, category

        return None, None

    def _detect_stack_with_primary(self, repo_id: str) -> tuple[dict[str, list[str]], str | None]:
        """
        Detect technology stack with confidence scoring and file-frequency filtering.
        Returns (stack_dict, primary_framework).

        Confidence tiers:
          1.0 — framework-specific config files / framework_hints from runtime source files
          0.9 — Java Spring annotation patterns in source files
          0.8 — imports_list from runtime source files (non-test/docs)
          0.7 — framework_hints from test/docs files (still meaningful)
          0.6 — medium-confidence config files (pom.xml, build.gradle)
          0.5 — imports_list from test/docs files
          0.4 — .github directory detection

        Suppression rules:
          - Technologies below MIN_CONFIDENCE_THRESHOLD (0.55) are dropped
          - Technologies seen in fewer than MIN_FILE_COUNT_THRESHOLD (2) distinct files
            are dropped UNLESS they come from a config file signal (config files are
            single-file by nature and still high-confidence)

        primaryFramework = highest-confidence APPLICATION_FRAMEWORK only.
        """
        ignored_filter = _build_ignored_paths_filter()
        try:
            rows = self.db.execute(
                select(File.path, File.framework_hints, File.imports_list, File.language,
                       File.is_test, File.is_doc)
                .where(
                    File.repository_id == repo_id,
                    not_(ignored_filter),
                )
            ).all()
        except Exception as e:
            logger.warning("[OverviewInsights] _detect_stack query failed for %s: %s", repo_id, e)
            return {}, None

        # tech_display_name → max confidence seen
        tech_confidence: dict[str, float] = {}
        # tech_display_name → category
        tech_category: dict[str, str] = {}
        # tech_display_name → count of distinct files that referenced it (for frequency filter)
        tech_file_count: dict[str, int] = defaultdict(int)
        # tech_display_name → True if it came from a config file (exempt from file-count filter)
        tech_from_config: dict[str, bool] = {}

        def _record(display: str, category: str, confidence: float, from_config: bool = False) -> None:
            if display and category:
                prev = tech_confidence.get(display, 0.0)
                if confidence > prev:
                    tech_confidence[display] = confidence
                    tech_category[display] = category
                if from_config:
                    tech_from_config[display] = True

        for path_str, framework_hints, imports_list, language, is_test, is_doc in rows:
            is_low_conf_path = self._is_low_confidence_path(path_str)
            is_test_file = bool(is_test) or is_low_conf_path
            is_workspace = self._is_workspace_path(path_str)

            # Signal 1: framework_hints — HIGH confidence (set by parser/LLM)
            if framework_hints:
                for token in self._parse_signal_tokens(framework_hints):
                    display, category = self._resolve_token(token)
                    if display and category:
                        # Workspace files get a slight boost; low-conf paths get penalty
                        if is_low_conf_path:
                            conf = 0.7
                        elif is_workspace:
                            conf = 1.0
                        else:
                            conf = 1.0
                        _record(display, category, conf)
                        tech_file_count[display] += 1

            # Signal 2: imports_list — HIGH for source files, MEDIUM for test/docs
            if imports_list:
                for token in self._parse_signal_tokens(imports_list):
                    display, category = self._resolve_token(token)
                    if display and category:
                        conf = 0.5 if is_test_file else (0.85 if is_workspace else 0.8)
                        _record(display, category, conf)
                        tech_file_count[display] += 1

            # Signal 3: config file basename — confidence from CONFIG_FILE_SIGNALS
            basename = Path(path_str).name
            if basename in CONFIG_FILE_SIGNALS:
                signal_token, signal_conf = CONFIG_FILE_SIGNALS[basename]
                if signal_token and signal_conf > 0:
                    display, category = self._resolve_token(signal_token)
                    if display and category:
                        _record(display, category, signal_conf, from_config=True)
                        tech_file_count[display] += 1

            # Signal 4: Java Spring annotation detection via imports_list content
            if language == "Java" and imports_list:
                imports_text = imports_list
                for pattern in JAVA_SPRING_PATTERNS:
                    if pattern.lower() in imports_text.lower():
                        _record("Spring", "Backend", 0.9)
                        tech_file_count["Spring"] += 1
                        break

            # Signal 5: .github/workflows → GitHub Actions (high-confidence)
            path_parts = Path(path_str).parts
            if ".github" in path_parts:
                conf_gh = 0.9 if "workflows" in path_parts else 0.65
                _record("GitHub Actions", "DevOps", conf_gh, from_config=True)
                tech_file_count["GitHub Actions"] += 1

            # Signal 6: Terraform .tf files anywhere in tree
            if path_str.endswith(".tf") or path_str.endswith(".hcl"):
                _record("Terraform", "Infra", 0.9, from_config=True)
                tech_file_count["Terraform"] += 1

            # Signal 7: Kubernetes manifests (yaml with apiVersion key)
            if basename.endswith((".yaml", ".yml")) and (
                "k8s" in path_str.lower() or "kubernetes" in path_str.lower()
                or "manifests" in path_str.lower() or "deploy" in path_str.lower()
            ):
                _record("Kubernetes", "Infra", 0.75, from_config=True)
                tech_file_count["Kubernetes"] += 1

            # Signal 8: Nginx config files
            if basename in ("nginx.conf", "default.conf", "nginx.conf.template") or "/nginx/" in path_str:
                _record("Nginx", "Infra", 0.9, from_config=True)
                tech_file_count["Nginx"] += 1

        # Apply suppression rules:
        # 1. Below confidence threshold
        # 2. Seen in too few files (unless from config — config files are single-file by nature)
        filtered = {}
        for display, conf in tech_confidence.items():
            if conf < MIN_CONFIDENCE_THRESHOLD:
                continue
            file_count = tech_file_count.get(display, 0)
            is_config_signal = tech_from_config.get(display, False)
            if not is_config_signal and file_count < MIN_FILE_COUNT_THRESHOLD:
                # Single-file technology reference — suppress unless it's a config file signal
                logger.debug(
                    "[OverviewInsights] Suppressing %s (file_count=%d, conf=%.2f)",
                    display, file_count, conf
                )
                continue
            filtered[display] = (tech_category[display], conf)

        # Build category → sorted tech list
        category_sets: dict[str, set[str]] = defaultdict(set)
        for display, (category, _conf) in filtered.items():
            category_sets[category].add(display)

        stack = {
            category: sorted(techs)
            for category, techs in sorted(category_sets.items())
            if techs
        }

        # Determine primary framework: highest-confidence APPLICATION_FRAMEWORK
        # Prefer backend frameworks for backend-heavy repos, frontend for frontend-heavy
        primary_framework: str | None = None
        best_conf = 0.0
        for display, (category, conf) in filtered.items():
            if display in APPLICATION_FRAMEWORKS and conf > best_conf:
                best_conf = conf
                primary_framework = display

        return stack, primary_framework

    # Keep the old method name as an alias for backward compatibility with tests
    def _detect_stack(self, repo_id: str) -> dict[str, list[str]]:
        stack, _ = self._detect_stack_with_primary(repo_id)
        return stack
