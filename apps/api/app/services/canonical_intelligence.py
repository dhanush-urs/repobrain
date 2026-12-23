"""
canonical_intelligence.py — Authoritative, versioned, snapshot-scoped repository intelligence.

Single source of truth consumed by Overview, Blueprint, Guided Demo, Ask Repo,
Flows, and Agents so pages never contradict one another on:
  - Repository classification & architecture pattern
  - Technology stack & evidence-backed usage status
  - Active vs. configured-default databases & caches
  - Production entrypoints (excluding debug scripts, logs, data artifacts)
  - API routes & frontend proxy correlation
  - LangGraph workflow orchestration
  - File/symbol/graph/test metrics with documented denominators
"""
from __future__ import annotations

import ast as _ast
import configparser
import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.file import File
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.models.repository import Repository
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.parsers.file_classifier import classify_source_role, is_debug_script
from app.services.route_inventory import build_route_inventory, extract_langgraph_workflows

SCHEMA_VERSION = "2026.12.v7"

_CACHE: dict[tuple[str, str, str, str], tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_S = 300.0


def invalidate_canonical_intelligence(repository_id: str) -> None:
    stale = [k for k in _CACHE if k[0] == repository_id]
    for k in stale:
        _CACHE.pop(k, None)


# ── Semantic technology catalog (category definitions, zero repo hardcoding) ──

_TECH_CATALOG: dict[str, dict[str, Any]] = {
    # Frontend frameworks & UI libraries
    "next": {"name": "Next.js", "category": "frontend_framework", "imports": (r"from\s+['\"]next(?:/|['\"])", r"require\(['\"]next")},
    "react": {"name": "React", "category": "frontend_framework", "imports": (r"from\s+['\"]react['\"]", r"require\(['\"]react['\"]")},
    "vue": {"name": "Vue", "category": "frontend_framework", "imports": (r"from\s+['\"]vue['\"]",)},
    "angular": {"name": "Angular", "category": "frontend_framework", "imports": (r"@angular/core",)},
    "svelte": {"name": "Svelte", "category": "frontend_framework", "imports": (r"from\s+['\"]svelte",)},
    "tailwindcss": {"name": "Tailwind CSS", "category": "ui_library", "imports": (r"@import\s+['\"]tailwindcss|@tailwind",)},
    "shadcn": {"name": "shadcn/ui", "category": "ui_library", "imports": (r"shadcn",)},
    "framer-motion": {"name": "Framer Motion", "category": "ui_library", "imports": (r"from\s+['\"]framer-motion['\"]",)},
    "lucide-react": {"name": "Lucide React", "category": "ui_library", "imports": (r"from\s+['\"]lucide-react['\"]",)},
    "react-markdown": {"name": "react-markdown", "category": "ui_library", "imports": (r"from\s+['\"]react-markdown['\"]",)},
    # Backend frameworks
    "fastapi": {"name": "FastAPI", "category": "backend_framework", "imports": (r"(?:^|\n)\s*(?:from|import)\s+fastapi\b",)},
    "flask": {"name": "Flask", "category": "backend_framework", "imports": (r"(?:^|\n)\s*(?:from|import)\s+flask\b",)},
    "django": {"name": "Django", "category": "backend_framework", "imports": (r"(?:^|\n)\s*(?:from|import)\s+django\b",)},
    "starlette": {"name": "Starlette", "category": "backend_framework", "imports": (r"(?:^|\n)\s*(?:from|import)\s+starlette\b",)},
    "express": {"name": "Express", "category": "backend_framework", "imports": (r"require\(['\"]express['\"]\)|from\s+['\"]express['\"]",)},
    "uvicorn": {"name": "Uvicorn", "category": "backend_framework", "imports": (r"(?:^|\n)\s*(?:from|import)\s+uvicorn\b",)},
    "sse-starlette": {"name": "sse-starlette (SSE)", "category": "backend_framework", "imports": (r"(?:^|\n)\s*(?:from|import)\s+sse_starlette\b",)},
    "gin": {"name": "Gin", "category": "backend_framework", "imports": (r"github\.com/gin-gonic/gin",)},
    # Validation / serialization
    "pydantic": {"name": "Pydantic", "category": "validation_library", "imports": (r"(?:^|\n)\s*(?:from|import)\s+pydantic\b",)},
    "zod": {"name": "Zod", "category": "validation_library", "imports": (r"from\s+['\"]zod['\"]|require\(['\"]zod['\"]\)",)},
    "gson": {"name": "Gson", "category": "validation_library", "imports": (r"import\s+com\.google\.gson",)},
    # Workflow orchestration
    "langgraph": {"name": "LangGraph", "category": "workflow_orchestration", "imports": (r"(?:^|\n)\s*(?:from|import)\s+langgraph\b",)},
    "celery": {"name": "Celery", "category": "workflow_orchestration", "imports": (r"(?:^|\n)\s*(?:from|import)\s+celery\b",)},
    "temporal": {"name": "Temporal", "category": "workflow_orchestration", "imports": (r"(?:^|\n)\s*(?:from|import)\s+temporalio\b",)},
    # ORMs (NOT database engines!)
    "sqlalchemy": {"name": "SQLAlchemy", "category": "orm", "imports": (r"(?:^|\n)\s*(?:from|import)\s+sqlalchemy\b",)},
    "prisma": {"name": "Prisma", "category": "orm", "imports": (r"from\s+['\"]@prisma/client['\"]|datasource\s+\w+\s*\{",)},
    "mongoose": {"name": "Mongoose", "category": "orm", "imports": (r"require\(['\"]mongoose['\"]\)|from\s+['\"]mongoose['\"]",)},
    "typeorm": {"name": "TypeORM", "category": "orm", "imports": (r"from\s+['\"]typeorm['\"]",)},
    "drizzle-orm": {"name": "Drizzle ORM", "category": "orm", "imports": (r"from\s+['\"]drizzle-orm",)},
    # Database engines (require actual driver/dialect/init, never URL default strings alone!)
    "sqlite": {"name": "SQLite", "category": "database_engine", "packages": ("aiosqlite",), "imports": (r"(?:^|\n)\s*(?:from|import)\s+(?:sqlite3|aiosqlite)\b", r"sqlalchemy\.dialects\.sqlite", r"sqlite_insert")},
    "aiosqlite": {"name": "SQLite", "category": "database_engine", "packages": ("aiosqlite",), "imports": (r"(?:^|\n)\s*(?:from|import)\s+aiosqlite\b",)},
    "postgresql": {"name": "PostgreSQL", "category": "database_engine", "packages": ("psycopg", "psycopg-binary", "psycopg2", "psycopg2-binary", "asyncpg", "pg", "github.com/lib/pq", "github.com/jackc/pgx"), "imports": (r"(?:^|\n)\s*(?:from|import)\s+(?:psycopg|psycopg2|asyncpg)\b", r"github\.com/(?:lib/pq|jackc/pgx)", r"from\s+['\"]pg['\"]", r"require\(['\"]pg['\"]\)")},
    "mysql": {"name": "MySQL", "category": "database_engine", "packages": ("pymysql", "aiomysql", "mysqlclient", "mysql", "mysql2", "github.com/go-sql-driver/mysql"), "imports": (r"(?:^|\n)\s*(?:from|import)\s+(?:pymysql|aiomysql|MySQLdb|mysqlclient)\b", r"from\s+['\"]mysql2?(?:/[\w-]+)*['\"]", r"require\(['\"]mysql2?(?:/[\w-]+)*['\"]\)", r"github\.com/go-sql-driver/mysql")},
    "mongodb": {"name": "MongoDB", "category": "database_engine", "packages": ("pymongo", "motor", "mongodb"), "imports": (r"(?:^|\n)\s*(?:from|import)\s+(?:pymongo|motor)\b", r"from\s+['\"]mongodb(?:/[\w-]+)*['\"]", r"require\(['\"]mongodb(?:/[\w-]+)*['\"]\)")},
    "dynamodb": {"name": "DynamoDB", "category": "database_engine", "imports": (r"boto3.*dynamodb|@aws-sdk/client-dynamodb",)},
    "supabase": {"name": "Supabase", "category": "database_engine", "imports": (r"(?:^|\n)\s*(?:from|import)\s+supabase\b", r"from\s+['\"]@supabase/supabase-js['\"]")},
    "elasticsearch": {"name": "Elasticsearch", "category": "database_engine", "imports": (r"(?:^|\n)\s*(?:from|import)\s+elasticsearch\b", r"@elastic/elasticsearch")},
    # Cache / message broker
    "redis": {"name": "Redis", "category": "cache", "imports": (r"(?:^|\n)\s*(?:from|import)\s+(?:redis|aioredis)\b", r"from\s+['\"]ioredis['\"]|from\s+['\"]redis['\"]", r"github\.com/redis/go-redis")},
    "rabbitmq": {"name": "RabbitMQ", "category": "message_broker", "imports": (r"(?:^|\n)\s*(?:from|import)\s+pika\b|amqplib",)},
    "kafka": {"name": "Kafka", "category": "message_broker", "imports": (r"(?:^|\n)\s*(?:from|import)\s+(?:kafka|confluent_kafka)\b|kafkajs",)},
    # AI / LLM providers
    "langchain-openai": {"name": "OpenAI / OpenAI-compatible LLM", "category": "ai_provider", "imports": (r"(?:^|\n)\s*(?:from|import)\s+langchain_openai\b",)},
    "langchain-ollama": {"name": "Ollama", "category": "ai_provider", "imports": (r"(?:^|\n)\s*(?:from|import)\s+langchain_ollama\b",)},
    "openai": {"name": "OpenAI", "category": "ai_provider", "imports": (r"(?:^|\n)\s*(?:from|import)\s+openai\b|from\s+['\"]openai['\"]",)},
    "google-genai": {"name": "Google Gemini", "category": "ai_provider", "imports": (r"(?:^|\n)\s*(?:from|import)\s+google\.genai\b|google\.generativeai",)},
    "sentence-transformers": {"name": "sentence-transformers", "category": "ai_provider", "imports": (r"(?:^|\n)\s*(?:from|import)\s+sentence_transformers\b",)},
    "tavily-python": {"name": "Tavily Search API", "category": "external_service", "imports": (r"(?:^|\n)\s*(?:from|import)\s+tavily\b",)},
    # Testing frameworks
    "pytest": {"name": "pytest", "category": "testing_framework", "imports": (r"(?:^|\n)\s*(?:from|import)\s+pytest\b",)},
    "unittest": {"name": "unittest", "category": "testing_framework", "imports": (r"(?:^|\n)\s*(?:from|import)\s+unittest\b",)},
    "vitest": {"name": "Vitest", "category": "testing_framework", "imports": (r"from\s+['\"]vitest['\"]",)},
    "jest": {"name": "Jest", "category": "testing_framework", "imports": (r"from\s+['\"]@jest/|jest\.mock\(",)},
    "@playwright/test": {"name": "Playwright", "category": "testing_framework", "imports": (r"from\s+['\"]@playwright/test['\"]",)},
    "mocha": {"name": "Mocha", "category": "testing_framework", "imports": (r"require\(['\"]mocha['\"]\)|from\s+['\"]mocha['\"]",)},
    "supertest": {"name": "Supertest", "category": "testing_framework", "imports": (r"require\(['\"]supertest['\"]\)|from\s+['\"]supertest['\"]",)},
    "github.com/stretchr/testify": {"name": "testify", "category": "testing_framework", "imports": (r"github\.com/stretchr/testify",)},
    "junit": {"name": "JUnit", "category": "testing_framework", "imports": (r"import\s+org\.junit\.",)},
    # Build / dev tools
    "typescript": {"name": "TypeScript", "category": "build_tool", "imports": ()},
    "eslint": {"name": "ESLint", "category": "dev_tool", "imports": ()},
    "vite": {"name": "Vite", "category": "build_tool", "imports": ()},
}

_TEST_PKG_NAMES = {"pytest", "unittest", "vitest", "jest", "mocha", "chai", "supertest", "sinon", "junit", "playwright", "@playwright/test", "@testing-library/react", "@testing-library/jest-dom", "@testing-library/dom", "jsdom", "coverage", "pytest-asyncio", "pytest-cov", "truth"}
_DEV_PKG_NAMES = {"pre-commit", "ruff", "black", "flake8", "mypy", "isort", "eslint", "prettier", "husky", "lint-staged", "tox", "nox"}
_BUILD_PKG_NAMES = {"flit_core", "flit-core", "setuptools", "wheel", "hatchling", "poetry-core", "typescript", "vite", "esbuild", "rollup", "webpack", "tsup", "swc", "@tailwindcss/postcss", "tailwindcss"}
_NON_CODE_LANGS = {"markdown", "restructuredtext", "text", "plain text", "svg", "json", "yaml", "toml", "ini", "xml", "csv", "log", "unknown", "css", "scss", "html"}


def _norm_pkg(raw: str) -> str:
    s = (raw or "").strip()
    if not s or s.startswith(("#", "-")):
        return ""
    s = s.split(";")[0].strip()
    m = re.match(r"^(@?[\w./-]+)", s)
    return m.group(1) if m else ""


def _is_manifest_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/")
    parts = norm.split("/")
    name = parts[-1]
    if name not in {
        "package.json", "requirements.txt", "pyproject.toml",
        "setup.py", "setup.cfg", "go.mod", "pom.xml",
        "build.gradle", "build.gradle.kts",
    }:
        return False
    # Allow root (depth 0) and component subdirs up to depth 2, excluding tests/examples/docs/vendor/data
    if len(parts) > 3:
        return False
    blocked = {"tests", "test", "__tests__", "examples", "example", "docs", "docs_src", "fixtures", "fixture", "node_modules", "vendor", "data", "storage", "metrics", "benchmarks", "benchmark"}
    parent_lowers = [p.lower() for p in parts[:-1]]
    if set(parent_lowers) & blocked:
        return False
    return not any(p.endswith(("-test", "-tests", "-benchmark", "-benchmarks")) for p in parent_lowers)


def extract_recursive_dependencies(files: list[tuple[str, str]]) -> dict[str, Any]:
    """Safely parse manifests at root and component dirs (never executes setup.py/build scripts)."""
    buckets: dict[str, set[str]] = {
        "direct": set(),
        "optional": set(),
        "dev": set(),
        "build": set(),
        "testing_frameworks": set(),
    }
    sources: dict[str, list[str]] = defaultdict(list)  # pkg_lower -> [manifest paths]
    scripts: list[dict[str, str]] = []

    def _add(raw: str, default_bucket: str, manifest_path: str) -> None:
        pkg = _norm_pkg(raw)
        if not pkg:
            return
        pl = pkg.lower()
        sources[pl].append(manifest_path)
        if pl in _TEST_PKG_NAMES or any(pl.startswith(t) for t in ("pytest-", "junit:", "@testing-library/")):
            buckets["testing_frameworks"].add(pkg)
        elif pl in _DEV_PKG_NAMES:
            buckets["dev"].add(pkg)
        elif pl in _BUILD_PKG_NAMES and default_bucket != "direct":
            buckets["build"].add(pkg)
        elif default_bucket == "build":
            buckets["build"].add(pkg)
        elif default_bucket == "dev":
            buckets["dev"].add(pkg)
        elif default_bucket == "optional":
            buckets["optional"].add(pkg)
        else:
            buckets["direct"].add(pkg)

    def _ast_str_list(node) -> list[str]:
        if isinstance(node, (_ast.List, _ast.Tuple, _ast.Set)):
            return [el.value for el in node.elts if isinstance(el, _ast.Constant) and isinstance(el.value, str)]
        return []

    for fpath, content in files:
        if not content or not _is_manifest_path(fpath):
            continue
        name = fpath.rsplit("/", 1)[-1]
        if name == "package.json":
            try:
                data = json.loads(content)
                for k in (data.get("dependencies") or {}).keys():
                    _add(k, "direct", fpath)
                for k in (data.get("optionalDependencies") or {}).keys():
                    _add(k, "optional", fpath)
                for k in (data.get("peerDependencies") or {}).keys():
                    _add(k, "optional", fpath)
                for k in (data.get("devDependencies") or {}).keys():
                    _add(k, "dev", fpath)
                for sk, sv in (data.get("scripts") or {}).items():
                    if isinstance(sv, str) and sk in ("dev", "start", "build", "test", "lint"):
                        scripts.append({"file": fpath, "name": sk, "command": sv})
            except Exception:
                pass
        elif name == "requirements.txt":
            for line in content.splitlines():
                raw = line.strip()
                if raw and not raw.startswith(("#", "-")):
                    _add(raw, "direct", fpath)
        elif name == "pyproject.toml":
            try:
                import tomllib
                data = tomllib.loads(content)
                for dep in ((data.get("build-system") or {}).get("requires") or []):
                    _add(dep, "build", fpath)
                for dep in ((data.get("project") or {}).get("dependencies") or []):
                    _add(dep, "direct", fpath)
                for grp, items in ((data.get("project") or {}).get("optional-dependencies") or {}).items():
                    bkt = "dev" if str(grp).lower() in ("dev", "test", "tests", "testing", "lint", "typing", "docs") else "optional"
                    for dep in (items or []):
                        _add(dep, bkt, fpath)
            except Exception:
                pass
        elif name == "setup.py":
            try:
                tree = _ast.parse(content)
                env_lists: dict[str, list[str]] = {}
                env_dicts: dict[str, dict[str, list[str]]] = {}
                for stmt in tree.body:
                    if isinstance(stmt, _ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], _ast.Name):
                        vn = stmt.targets[0].id
                        if isinstance(stmt.value, (_ast.List, _ast.Tuple, _ast.Set)):
                            env_lists[vn] = _ast_str_list(stmt.value)
                        elif isinstance(stmt.value, _ast.Dict):
                            env_dicts[vn] = {
                                k.value: _ast_str_list(v)
                                for k, v in zip(stmt.value.keys, stmt.value.values)
                                if isinstance(k, _ast.Constant) and isinstance(k.value, str)
                            }
                for node in _ast.walk(tree):
                    if isinstance(node, _ast.Call):
                        fn = node.func.id if isinstance(node.func, _ast.Name) else (node.func.attr if isinstance(node.func, _ast.Attribute) else "")
                        if fn != "setup":
                            continue
                        for kw in node.keywords:
                            if kw.arg == "install_requires":
                                for d in (_ast_str_list(kw.value) or (env_lists.get(kw.value.id, []) if isinstance(kw.value, _ast.Name) else [])):
                                    _add(d, "direct", fpath)
                            elif kw.arg == "setup_requires":
                                for d in (_ast_str_list(kw.value) or (env_lists.get(kw.value.id, []) if isinstance(kw.value, _ast.Name) else [])):
                                    _add(d, "build", fpath)
                            elif kw.arg == "extras_require":
                                dmap = env_dicts.get(kw.value.id, {}) if isinstance(kw.value, _ast.Name) else {}
                                if isinstance(kw.value, _ast.Dict):
                                    dmap = {
                                        k.value: _ast_str_list(v)
                                        for k, v in zip(kw.value.keys, kw.value.values)
                                        if isinstance(k, _ast.Constant) and isinstance(k.value, str)
                                    }
                                for grp, items in dmap.items():
                                    bkt = "dev" if grp.lower() in ("dev", "test", "tests", "testing", "lint") else "optional"
                                    for d in items:
                                        _add(d, bkt, fpath)
            except Exception:
                pass
        elif name == "setup.cfg":
            try:
                cp = configparser.ConfigParser()
                cp.read_string(content)
                if cp.has_option("options", "install_requires"):
                    for line in cp.get("options", "install_requires").splitlines():
                        _add(line, "direct", fpath)
                if cp.has_option("options", "setup_requires"):
                    for line in cp.get("options", "setup_requires").splitlines():
                        _add(line, "build", fpath)
                if cp.has_section("options.extras_require"):
                    for grp, val in cp.items("options.extras_require"):
                        bkt = "dev" if grp.lower() in ("dev", "test", "tests", "testing", "lint") else "optional"
                        for line in val.splitlines():
                            _add(line, bkt, fpath)
            except Exception:
                pass
        elif name == "go.mod":
            in_req = False
            for line in content.splitlines():
                s = line.strip()
                if s.startswith("require ("):
                    in_req = True
                    continue
                if in_req and s == ")":
                    in_req = False
                    continue
                if in_req or s.startswith("require "):
                    parts = s.replace("require ", "").split()
                    if parts:
                        bkt = "testing_frameworks" if "testify" in parts[0].lower() else ("optional" if "// indirect" in s else "direct")
                        if bkt == "testing_frameworks":
                            buckets["testing_frameworks"].add(parts[0])
                            sources[parts[0].lower()].append(fpath)
                        else:
                            _add(parts[0], bkt, fpath)
        elif name in ("build.gradle", "build.gradle.kts"):
            cleaned = re.sub(r"/\*.*?\*/", " ", content, flags=re.DOTALL)
            cleaned = re.sub(r"//[^\n]*", " ", cleaned)
            for cfg, coord in re.findall(
                r"\b(implementation|api|compileOnly|runtimeOnly|testImplementation|testRuntimeOnly|annotationProcessor)\s*\(?\s*['\"]([^'\":]+:[^'\"]+)['\"]",
                cleaned,
            ):
                if cfg in ("testImplementation", "testRuntimeOnly"):
                    buckets["testing_frameworks"].add(coord)
                    sources[coord.lower()].append(fpath)
                elif cfg in ("compileOnly", "annotationProcessor"):
                    _add(coord, "build", fpath)
                else:
                    _add(coord, "direct", fpath)
        elif name == "pom.xml":
            for blk in re.findall(r"<dependency>(.*?)</dependency>", content, re.DOTALL):
                g = re.search(r"<groupId>([^<]+)</groupId>", blk)
                a = re.search(r"<artifactId>([^<]+)</artifactId>", blk)
                sc = re.search(r"<scope>([^<]+)</scope>", blk)
                if not a:
                    continue
                art = a.group(1).strip()
                if "${" in art:
                    continue
                scope = (sc.group(1).strip().lower() if sc else "compile")
                if scope == "test" or art.lower() in ("junit", "truth", "mockito-core", "assertj-core"):
                    buckets["testing_frameworks"].add(art)
                    sources[art.lower()].append(fpath)
                elif scope == "provided":
                    _add(art, "build", fpath)
                else:
                    _add(f"{g.group(1).strip()}:{art}" if g and "${" not in g.group(1) else art, "direct", fpath)

    return {
        "dependencies": {k: sorted(v) for k, v in buckets.items()},
        "manifest_sources": {k: sorted(set(v)) for k, v in sources.items()},
        "scripts": scripts,
    }


def _detect_tech_inventory(
    prod_files: list[tuple[str, str]],
    test_files: list[tuple[str, str]],
    dep_info: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Build evidence-backed technology stack entries with strict category & usage status.
    Returns (technologies, databases_with_evidence).
    """
    deps = dep_info["dependencies"]
    manifest_sources = dep_info["manifest_sources"]
    declared_map: dict[str, str] = {}
    for bkt, status in (
        ("direct", "DECLARED_MANIFEST"),
        ("optional", "OPTIONAL"),
        ("dev", "DEV_ONLY"),
        ("build", "BUILD_TOOL"),
        ("testing_frameworks", "TEST_ONLY"),
    ):
        for pkg in deps.get(bkt, []):
            declared_map[pkg.lower()] = status

    # Track exact usage sites in production source (never docs/logs/data!)
    active_hits: dict[str, list[dict[str, Any]]] = defaultdict(list)
    config_only_hits: dict[str, list[dict[str, Any]]] = defaultdict(list)
    test_hits: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for fpath, content in prod_files:
        if not content:
            continue
        lines = content.splitlines()
        for key, spec in _TECH_CATALOG.items():
            for pat in spec["imports"]:
                m = re.search(pat, content)
                if m:
                    ln = content.count("\n", 0, m.start()) + (2 if m.group(0).startswith("\n") else 1)
                    excerpt = lines[ln - 1].strip()[:140] if 1 <= ln <= len(lines) else ""
                    active_hits[key].append({"file": fpath, "line": ln, "excerpt": excerpt})
                    break
        # Check URL-only DB/cache default strings in config files without any driver import (redacted!)
        for _cfg_key, _cfg_label, _cfg_pat in (
            ("redis", "Redis", r"redis://[^\s\"']*"),
            ("postgresql", "PostgreSQL", r"postgres(?:ql)?(?:\+\w+)?://[^\s\"']*"),
            ("mysql", "MySQL", r"mysql(?:\+\w+)?://[^\s\"']*"),
            ("mongodb", "MongoDB", r"mongodb(?:\+srv)?://[^\s\"']*"),
            ("sqlite", "SQLite", r"sqlite(?:\+\w+)?:///[^\s\"']*"),
        ):
            if not active_hits.get(_cfg_key):
                _cm = re.search(_cfg_pat, content, re.IGNORECASE)
                if _cm:
                    _cln = content.count("\n", 0, _cm.start()) + 1
                    config_only_hits[_cfg_key].append({
                        "file": fpath,
                        "line": _cln,
                        "excerpt": f"{_cfg_label} URL default configuration found (credentials/value redacted)",
                    })

    for fpath, content in test_files:
        if not content:
            continue
        for key in ("pytest", "unittest", "vitest", "jest", "@playwright/test", "junit"):
            for pat in _TECH_CATALOG[key]["imports"]:
                m = re.search(pat, content)
                if m:
                    ln = content.count("\n", 0, m.start()) + 1
                    test_hits[key].append({"file": fpath, "line": ln, "excerpt": content.splitlines()[ln - 1].strip()[:120]})
                    break

    # Deduplicate by canonical display name (e.g. aiosqlite + sqlite -> SQLite)
    tech_by_name: dict[str, dict[str, Any]] = {}

    def _upsert(name: str, category: str, usage_status: str, verification: str, evidence: list[dict[str, Any]]) -> None:
        existing = tech_by_name.get(name)
        rank = {"ACTIVE_SOURCE": 5, "TEST_ONLY": 4, "DECLARED_MANIFEST": 3, "BUILD_TOOL": 3, "DEV_ONLY": 2, "OPTIONAL": 2, "CONFIGURED_DEFAULT": 1, "DOC_ONLY": 0}
        if existing is None or rank.get(usage_status, 0) > rank.get(existing["usage_status"], 0):
            tech_by_name[name] = {
                "name": name,
                "category": category,
                "usage_status": usage_status,
                "verification_status": verification,
                "evidence": evidence[:5],
            }
        elif existing and usage_status == existing["usage_status"]:
            seen = {(e["file"], e.get("line")) for e in existing["evidence"]}
            for e in evidence:
                if (e["file"], e.get("line")) not in seen and len(existing["evidence"]) < 5:
                    existing["evidence"].append(e)
                    seen.add((e["file"], e.get("line")))

    for key, spec in _TECH_CATALOG.items():
        name, cat = spec["name"], spec["category"]
        ev_active = active_hits.get(key, [])
        ev_test = test_hits.get(key, [])
        ev_cfg = config_only_hits.get(key, [])
        pkg_aliases = [key.lower()] + [p.lower() for p in spec.get("packages", ())]
        decl_status = next((declared_map[pa] for pa in pkg_aliases if pa in declared_map), None)
        decl_files = [
            {"file": mf, "line": 1, "excerpt": f"Declared in {mf}"}
            for pa in pkg_aliases
            for mf in manifest_sources.get(pa, [])
        ]
        # Deduplicate decl_files
        seen_df: set[str] = set()
        decl_files = [d for d in decl_files if not (d["file"] in seen_df or seen_df.add(d["file"]))]

        # ORM-mediated DB driver: SQLAlchemy loads drivers (e.g., asyncpg, psycopg2-binary)
        # via URL scheme without a direct `import asyncpg` in application Python code.
        orm_active_in_src = bool(active_hits.get("sqlalchemy") or active_hits.get("prisma") or active_hits.get("typeorm") or active_hits.get("drizzle-orm"))
        if cat == "database_engine" and not ev_active and ev_cfg and decl_status == "DECLARED_MANIFEST" and orm_active_in_src:
            _upsert(name, cat, "ACTIVE_SOURCE", "STATIC_VERIFIED", ev_cfg + decl_files)
        elif cat == "testing_framework" and (ev_test or ev_active or decl_status == "TEST_ONLY"):
            _upsert(name, cat, "TEST_ONLY", "STATIC_VERIFIED", ev_test + ev_active + decl_files)
        elif ev_active:
            _upsert(name, cat, "ACTIVE_SOURCE", "STATIC_VERIFIED", ev_active + decl_files)
        elif decl_status:
            # Declared in manifest — NOT promoted to ACTIVE_SOURCE without source import
            if cat == "database_engine" and not ev_active:
                _upsert(name, cat, decl_status, "STATIC_INFERRED", decl_files)
            else:
                _upsert(name, cat, decl_status, "STATIC_VERIFIED", decl_files)
        elif ev_cfg:
            _upsert(name, cat, "CONFIGURED_DEFAULT", "STATIC_INFERRED", ev_cfg)

    # Go standard library testing package (detected strictly inside *_test.go files)
    go_test_hits: list[dict[str, Any]] = []
    for tfpath, tcontent in test_files:
        if not tfpath.endswith("_test.go") or not tcontent:
            continue
        m = re.search(r'(?:^|\n)\s*(?:import\s+)?"testing"\s*(?:\n|$)', tcontent)
        if m:
            ln = tcontent.count("\n", 0, m.start()) + 1
            go_test_hits.append({"file": tfpath, "line": ln, "excerpt": '"testing"'})
            if len(go_test_hits) >= 3:
                break
    if go_test_hits:
        _upsert("Go testing", "testing_framework", "TEST_ONLY", "STATIC_VERIFIED", go_test_hits)

    # Check exact SQLAlchemy usage details (models/tables/async engine) for DB summary
    sa_active = any(t["name"] == "SQLAlchemy" and t["usage_status"] == "ACTIVE_SOURCE" for t in tech_by_name.values())
    sa_tables: set[str] = set()
    sa_models: set[str] = set()
    if sa_active:
        for fpath, content in prod_files:
            if not fpath.endswith(".py") or not content:
                continue
            if "sqlalchemy" not in content:
                continue
            tmatches = re.findall(r'__tablename__\s*=\s*["\']([^"\']+)["\']', content)
            sa_tables.update(tmatches)
            if tmatches:
                try:
                    ptree = _ast.parse(content)
                    for pnode in _ast.walk(ptree):
                        if isinstance(pnode, _ast.ClassDef):
                            has_tbl = any(
                                isinstance(s, _ast.Assign)
                                and any(isinstance(t, _ast.Name) and t.id == "__tablename__" for t in s.targets)
                                for s in pnode.body
                            )
                            if has_tbl:
                                sa_models.add(pnode.name)
                except SyntaxError:
                    pass

    databases: list[dict[str, Any]] = []
    for t in tech_by_name.values():
        if t["category"] == "database_engine" and t["usage_status"] == "ACTIVE_SOURCE":
            databases.append({
                "name": t["name"],
                "type": t["name"],
                "orm": "SQLAlchemy" if sa_active else None,
                "tables": sorted(sa_tables) if sa_active else [],
                "models": sorted(sa_models) if sa_active else [],
                "usage_status": "ACTIVE_SOURCE",
                "verification_status": "STATIC_VERIFIED",
                "evidence": t["evidence"],
            })

    return sorted(tech_by_name.values(), key=lambda x: (x["category"], x["name"])), databases


def _detect_entrypoints(
    files: list[tuple[str, str, str]],
    dep_info: dict[str, Any],
    route_inv: dict[str, Any],
) -> dict[str, Any]:
    """
    Detect real production entrypoints (never logs, JSON data, tests, or debug scripts).
    files: [(path, language, content)]
    """
    candidates: list[dict[str, Any]] = []
    route_files = {r["file_path"] for r in route_inv.get("backend_routes", [])}
    script_refs = " ".join(s["command"] for s in dep_info.get("scripts", []))

    for fpath, lang, content in files:
        role = classify_source_role(fpath)
        if role not in ("production", "script"):
            continue
        if is_debug_script(Path(fpath)):
            continue
        if not content:
            continue
        norm = fpath.replace("\\", "/")
        base = norm.rsplit("/", 1)[-1].lower()
        score = 0.0
        reasons: list[str] = []
        ep_role = "application_entrypoint"

        if re.search(r"=\s*FastAPI\s*\(", content) or re.search(r"=\s*Flask\s*\(", content) or re.search(r"express\s*\(\s*\)", content) or re.search(r"gin\.(?:Default|New)\s*\(", content):
            score += 10.0
            reasons.append("Web framework application initialization")
            ep_role = "backend_entrypoint"
        if re.search(r"uvicorn\.run\s*\(", content):
            score += 8.0
            reasons.append("ASGI server startup (uvicorn.run)")
            ep_role = "backend_entrypoint"
        if re.search(r"if\s+__name__\s*==\s*['\"]__main__['\"]\s*:", content):
            score += 5.0
            reasons.append("Python __main__ guard")
        if re.search(r"public\s+static\s+void\s+main\s*\(", content) or re.search(r"\bfunc\s+main\s*\(\s*\)", content):
            score += 8.0
            reasons.append("Language main() entrypoint")
        if base in ("main.py", "app.py", "server.py", "wsgi.py", "asgi.py"):
            score += 4.0
            reasons.append(f"Standard backend entrypoint filename ({base})")
            ep_role = "backend_entrypoint"
        if norm.endswith(("app/layout.tsx", "app/page.tsx", "pages/index.tsx", "src/main.tsx", "src/index.tsx")):
            score += 6.0
            reasons.append("Frontend application entrypoint")
            ep_role = "frontend_entrypoint"
        if fpath in route_files and "include_router" in content:
            score += 4.0
            reasons.append("Registers API routes")
        if "include_router(" in content and re.search(r"=\s*FastAPI\s*\(", content):
            score += 5.0
            reasons.append("Mounts API routers onto FastAPI app")
        if role == "script" and (base in ("strt", "start", "start.sh", "run.sh", "entrypoint.sh") or "uvicorn" in content or "next dev" in content):
            score += 5.0
            reasons.append("Launch script invoking server")
            ep_role = "launch_script"
        if base in ("main.py", "app.py") and base.split(".")[0] in script_refs:
            score += 2.0
            reasons.append("Referenced in manifest scripts")
        # Penalize deeply nested helper modules
        if norm.count("/") > 3 and ep_role != "frontend_entrypoint":
            score -= 2.0

        if score >= 5.0:
            candidates.append({
                "path": fpath,
                "filename": norm.rsplit("/", 1)[-1],
                "role": ep_role,
                "language": lang,
                "score": round(score, 1),
                "confidence": "high" if score >= 10 else ("medium" if score >= 7 else "low"),
                "reasons": reasons,
            })

    candidates.sort(key=lambda c: (-c["score"], c["path"].count("/"), c["path"]))
    return {
        "primary_entrypoint": candidates[0] if candidates else None,
        "backend_entrypoints": [c for c in candidates if c["role"] == "backend_entrypoint"][:5],
        "frontend_entrypoints": [c for c in candidates if c["role"] == "frontend_entrypoint"][:5],
        "candidates": candidates[:8],
    }


def _classify_repo(
    repo: Repository,
    prod_files: list[tuple[str, str]],
    techs: list[dict[str, Any]],
    route_inv: dict[str, Any],
    workflows: list[dict[str, Any]],
    dep_info: dict[str, Any],
    readme_text: str,
) -> dict[str, Any]:
    """
    Unified, evidence-backed repository type & architecture pattern classifier.
    Distinguishes apps consuming frameworks from libraries implementing them,
    and AI orchestration / multi-agent apps from ML training pipelines.
    """
    active_by_cat: dict[str, list[str]] = defaultdict(list)
    for t in techs:
        if t["usage_status"] in ("ACTIVE_SOURCE", "DECLARED_MANIFEST"):
            active_by_cat[t["category"]].append(t["name"])

    has_fe = bool(active_by_cat["frontend_framework"])
    has_be = bool(active_by_cat["backend_framework"])
    has_wf = bool(active_by_cat["workflow_orchestration"])
    has_ai = bool(active_by_cat["ai_provider"])

    # Distinguish IMPLEMENTING a framework/library vs CONSUMING it in an app
    app_signals = 0
    lib_signals = 0
    app_evidence: list[str] = []
    lib_evidence: list[str] = []

    has_prod_app_init = any(
        re.search(r"=\s*(?:FastAPI|Flask)\s*\(|express\s*\(\s*\)", c)
        for _, c in prod_files if c
    )
    has_server_startup = any(
        re.search(r"\buvicorn\.run\s*\(|\bapp\.listen\s*\(|\br\.Run\s*\(", c)
        for _, c in prod_files if c
    )
    if (has_prod_app_init and (route_inv["counts"]["backend_routes"] > 0 or has_fe)) or (has_prod_app_init and has_server_startup):
        app_signals += 4
        if route_inv["counts"]["backend_routes"] > 0:
            app_evidence.append(f"Initializes web app with {route_inv['counts']['backend_routes']} backend route(s)")
        else:
            app_evidence.append("Initializes web app with direct server startup")
    if has_fe and has_be:
        app_signals += 4
        app_evidence.append(f"Separate frontend ({', '.join(active_by_cat['frontend_framework'])}) and backend ({', '.join(active_by_cat['backend_framework'])}) stacks")
    if any(p.startswith(("frontend/", "web/", "client/")) for p, _ in prod_files) and any(p.startswith(("backend/", "api/", "server/")) for p, _ in prod_files):
        app_signals += 3
        app_evidence.append("Distinct frontend/ and backend/ component directories")
    if dep_info.get("scripts"):
        if any(s["name"] in ("dev", "start") for s in dep_info["scripts"]):
            app_signals += 2
            app_evidence.append("Runnable dev/start script in package manifest")

    # Package library signals (no concrete deployed app composition)
    if not has_prod_app_init and not has_server_startup and route_inv["counts"]["backend_routes"] == 0:
        lib_signals += 4
        lib_evidence.append("No concrete deployed application server or route declarations")
    elif not has_server_startup and route_inv["counts"]["backend_routes"] == 0 and not has_fe:
        lib_signals += 4
        lib_evidence.append("No deployed server startup or route declarations")
    if any(re.search(r"class\s+(?:Flask|FastAPI|APIRoute|BaseCommand|Command|ZodType|Engine|Gson)\b", c) for _, c in prod_files if c):
        lib_signals += 4
        lib_evidence.append("Defines core reusable framework/library classes")

    # ML training pipeline vs AI orchestration check
    has_ml_training = any(
        re.search(r"\.backward\s*\(|optimizer\.step\s*\(|Trainer\s*\(|model\.fit\s*\(", c)
        for _, c in prod_files if c
    )

    evidence = []
    if has_fe and has_be and app_signals >= lib_signals:
        repo_type = "FULL_STACK_APPLICATION"
        arch_pattern = "Multi-Agent AI Orchestration (Full-Stack)" if (has_wf or workflows) and has_ai else "Fullstack Web Application"
        evidence = app_evidence + ([f"LangGraph/workflow orchestration ({len(workflows)} graph(s))"] if workflows else [])
        matched_signals = len(evidence)
        expected_signals = 5
    elif (has_wf or workflows) and has_ai and app_signals >= lib_signals:
        repo_type = "AI_ORCHESTRATION_APPLICATION"
        arch_pattern = "Multi-Agent AI Orchestration"
        evidence = app_evidence + [f"Workflow orchestration frameworks: {', '.join(active_by_cat['workflow_orchestration'])}"]
        matched_signals = len(evidence)
        expected_signals = 4
    elif has_be and app_signals > lib_signals:
        repo_type = "BACKEND_SERVICE"
        arch_pattern = "Layered API Service"
        evidence = app_evidence
        matched_signals = len(evidence)
        expected_signals = 4
    elif has_fe and not has_be and app_signals >= lib_signals:
        repo_type = "FRONTEND_APPLICATION"
        arch_pattern = "Component-Based Frontend"
        evidence = app_evidence
        matched_signals = len(evidence)
        expected_signals = 3
    elif has_ml_training:
        repo_type = "ML_PIPELINE"
        arch_pattern = "ML Training / Inference Pipeline"
        evidence = ["Training/optimization loops detected in production source"]
        matched_signals = 1
        expected_signals = 2
    else:
        # General CLI signals across Python, Go, and Node (no repo hardcoding)
        has_cli_signal = any(
            re.search(
                r"argparse\.ArgumentParser|@click\.command|class\s+BaseCommand|"
                r"github\.com/(?:alecthomas/kong|spf13/cobra|urfave/cli)|"
                r"\bflag\.Parse\s*\(|from\s+['\"](?:commander|yargs)['\"]|require\(['\"](?:commander|yargs)['\"]\)",
                c,
            )
            for _, c in prod_files if c
        )
        has_go_main = any(p.endswith("main.go") and re.search(r"\bfunc\s+main\s*\(", c) for p, c in prod_files if c)
        if not has_be and not has_fe and (has_cli_signal or (has_go_main and any("cli" in (t.get("name", "").lower()) for t in techs))):
            repo_type = "CLI_TOOL"
            arch_pattern = "CLI Tool"
            evidence = (
                (["Go main() entrypoint with CLI framework"] if has_go_main and has_cli_signal else [])
                + (["CLI command/flag framework detected in production source"] if has_cli_signal else [])
                + lib_evidence
            )
            matched_signals = min(len(evidence), 3)
            expected_signals = 3
        else:
            repo_type = "LIBRARY"
            arch_pattern = "Library / Framework Core"
            evidence = lib_evidence or ["Reusable package structure without deployed application entrypoint"]
            matched_signals = len(lib_evidence)
            expected_signals = 3

    # Honest evidence-derived ratio (never arbitrary 95/100 baselines)
    ratio = min(matched_signals / max(expected_signals, 1), 1.0)
    evidence_status = (
        "HIGH_STATIC_EVIDENCE" if matched_signals >= 3
        else ("MODERATE_STATIC_EVIDENCE" if matched_signals == 2
              else ("LIMITED_STATIC_EVIDENCE" if matched_signals == 1 else "UNKNOWN"))
    )
    confidence = round(ratio * 90) if matched_signals > 0 else 0
    confidence_basis = f"{matched_signals}/{expected_signals} structural signals matched (capped at 90 — static evidence strength, not statistical probability)"

    # Pick true primary framework (never validation libs like Pydantic when web frameworks exist!)
    primary_fw = None
    if active_by_cat["backend_framework"]:
        # Prefer actual web frameworks over uvicorn/sse-starlette
        web_pref = [f for f in active_by_cat["backend_framework"] if f not in ("Uvicorn", "sse-starlette (SSE)", "Starlette")]
        primary_fw = web_pref[0] if web_pref else active_by_cat["backend_framework"][0]
    elif active_by_cat["frontend_framework"]:
        primary_fw = active_by_cat["frontend_framework"][0]
    elif active_by_cat["workflow_orchestration"]:
        primary_fw = active_by_cat["workflow_orchestration"][0]

    # Compose honest purpose from README first paragraph + verified structure (no .env copy instructions!)
    purpose = ""
    if readme_text:
        clean_lines = []
        in_code = False
        for line in readme_text.splitlines():
            s = line.strip()
            if s.startswith("```"):
                in_code = not in_code
                continue
            if in_code or not s or s.startswith(("#", "!", "[", "|", ">", "```", "---", "- ", "* ", "• ")):
                continue
            if any(skip in s.lower() for skip in ("cp .env", "never commit", "setup instruction", "npm install", "pip install", "required:", "optional (", "add your api key", "edit .env", "prerequisites")):
                continue
            clean_lines.append(s)
            if len(" ".join(clean_lines)) >= 260:
                break
        purpose = " ".join(clean_lines)[:400]
    if not purpose:
        purpose = f"{repo_type.replace('_', ' ').title()} built with {', '.join(active_by_cat['backend_framework'] + active_by_cat['frontend_framework']) or repo.primary_language or 'multiple components'}."

    return {
        "repository_type": repo_type,
        "architecture_pattern": arch_pattern,
        "confidence": confidence,
        "evidence_status": evidence_status,
        "confidence_basis": confidence_basis,
        "evidence": evidence,
        "primary_framework": primary_fw,
        "purpose": purpose,
        "is_reusable_library": repo_type in ("LIBRARY", "CLI_TOOL", "SDK", "PLUGIN", "FRAMEWORK"),
        "has_ml_training": has_ml_training,
        "has_workflow_orchestration": bool(has_wf or workflows),
    }


def _extract_canonical_readme(files: list[tuple[str, str]]) -> str:
    """Prioritize canonical root README.md over translated/nested READMEs."""
    candidates = []
    for fpath, content in files:
        if not content:
            continue
        norm = fpath.replace("\\", "/")
        base = norm.rsplit("/", 1)[-1].lower()
        if "/" in norm:
            continue
        if base in ("readme.md", "readme.rst", "readme.txt", "readme"):
            candidates.append((0, fpath, content))
        elif base.startswith("readme"):
            candidates.append((1, fpath, content))
    candidates.sort(key=lambda x: (x[0], x[1]))
    return candidates[0][2] if candidates else ""


def build_canonical_intelligence(db: Session, repository_id: str, force_refresh: bool = False) -> dict[str, Any]:
    """
    Build (or return cached) canonical repository intelligence bound to
    (repository_id, commit_sha, snapshot_id, SCHEMA_VERSION).
    """
    repo = db.get(Repository, repository_id)
    if not repo:
        raise ValueError(f"Repository {repository_id} not found")

    snap = db.scalars(
        select(RepoSnapshot)
        .where(RepoSnapshot.repository_id == repository_id)
        .order_by(RepoSnapshot.created_at.desc())
        .limit(1)
    ).first()
    commit_sha = (snap.commit_sha if snap and snap.commit_sha else "unknown")
    snapshot_id = (snap.id if snap else "none")
    cache_key = (repository_id, commit_sha, snapshot_id, SCHEMA_VERSION)

    if not force_refresh and cache_key in _CACHE:
        ts, cached = _CACHE[cache_key]
        if (time.monotonic() - ts) < _CACHE_TTL_S:
            return cached

    # Load all files once for consistent snapshot metrics & static analysis
    all_rows = db.execute(
        select(File.path, File.language, File.file_kind, File.parse_status, File.is_test, File.is_doc, File.is_generated, File.is_vendor, File.content)
        .where(File.repository_id == repository_id)
    ).all()

    role_counts: Counter[str] = Counter()
    code_lang_counts: Counter[str] = Counter()
    non_code_counts: Counter[str] = Counter()
    parse_status_counts: Counter[str] = Counter()

    prod_files: list[tuple[str, str]] = []
    prod_entry_files: list[tuple[str, str, str]] = []
    test_files: list[tuple[str, str]] = []
    manifest_files: list[tuple[str, str]] = []
    readme_candidates: list[tuple[str, str]] = []
    config_env_names: set[str] = set()

    for fpath, lang, fkind, pstatus, is_test_db, is_doc_db, is_gen_db, is_ven_db, content in all_rows:
        role = classify_source_role(fpath)
        role_counts[role] += 1
        parse_status_counts[pstatus or "unknown"] += 1

        lang_str = (lang or "").strip()
        if role in ("production", "test", "debug"):
            if lang_str and lang_str.lower() not in _NON_CODE_LANGS:
                code_lang_counts[lang_str] += 1
        else:
            if lang_str:
                non_code_counts[lang_str] += 1

        if content:
            if role == "production":
                prod_files.append((fpath, content))
                prod_entry_files.append((fpath, lang_str or "unknown", content))
            elif role == "script":
                prod_entry_files.append((fpath, lang_str or "Shell", content))
            elif role == "test":
                test_files.append((fpath, content))
            if _is_manifest_path(fpath):
                manifest_files.append((fpath, content))
            if "/" not in fpath.replace("\\", "/") and fpath.lower().startswith("readme"):
                readme_candidates.append((fpath, content))
            if fpath.rsplit("/", 1)[-1] == ".env.example":
                for line in content.splitlines():
                    s = line.strip()
                    if s and not s.startswith("#") and "=" in s:
                        config_env_names.add(s.split("=", 1)[0].strip())

    # Canonical metrics (explicit denominators)
    discovered = len(all_rows)
    excluded = role_counts["log"] + role_counts["data"] + role_counts["generated"] + role_counts["vendor"] + role_counts["asset"]
    parsed_count = parse_status_counts.get("parsed", 0)
    failed_count = sum(v for k, v in parse_status_counts.items() if k.startswith("failed"))
    symbol_count = db.scalar(select(func.count(Symbol.id)).where(Symbol.repository_id == repository_id)) or 0
    edge_count = db.scalar(select(func.count(SymbolEdge.id)).where(SymbolEdge.repository_id == repository_id)) or 0
    chunk_count = db.scalar(select(func.count(EmbeddingChunk.id)).where(EmbeddingChunk.repository_id == repository_id)) or 0

    total_code_files = sum(code_lang_counts.values()) or 1
    code_languages = [
        {"name": ln, "count": cnt, "percentage": round(cnt / total_code_files * 100, 1)}
        for ln, cnt in code_lang_counts.most_common()
    ]

    dep_info = extract_recursive_dependencies(manifest_files)
    tech_inventory, active_databases = _detect_tech_inventory(prod_files, test_files, dep_info)
    route_inv = build_route_inventory(db, repository_id)
    workflows = extract_langgraph_workflows(db, repository_id)
    raw_entrypoints = _detect_entrypoints(prod_entry_files, dep_info, route_inv)
    readme_text = _extract_canonical_readme(readme_candidates)
    classification = _classify_repo(repo, prod_files, tech_inventory, route_inv, workflows, dep_info, readme_text)

    # Reusable libraries/frameworks do NOT have deployed production server entrypoints.
    if classification["is_reusable_library"] and classification["repository_type"] != "CLI_TOOL":
        entrypoints: dict[str, Any] = {
            "primary_entrypoint": None,
            "backend_entrypoints": [],
            "frontend_entrypoints": [],
            "library_modules": [
                {**c, "role": "library_module"} for c in (raw_entrypoints.get("candidates") or [])[:5]
            ],
            "candidates": [],
            "entrypoint_note": "Reusable library/framework — no deployed production server entrypoint.",
        }
    else:
        entrypoints = {
            **raw_entrypoints,
            "library_modules": [],
            "entrypoint_note": "Static entrypoint candidates only (not runtime-verified).",
        }

    named_test_frameworks = sorted({
        t["name"] for t in tech_inventory if t["category"] == "testing_framework"
    })
    declared_test_packages = sorted(dep_info["dependencies"].get("testing_frameworks", []))

    # Group technologies cleanly by category for downstream pages
    tech_by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in tech_inventory:
        tech_by_cat[t["category"]].append(t)

    # Explicit analysis limitations
    limitations: list[str] = []
    if not active_databases:
        limitations.append("No active database driver initialization was statically verified in production source.")
    if any(t["usage_status"] == "CONFIGURED_DEFAULT" for t in tech_inventory):
        cfg_only = [t["name"] for t in tech_inventory if t["usage_status"] == "CONFIGURED_DEFAULT"]
        limitations.append(f"Configuration default string(s) detected without active driver/import usage: {', '.join(cfg_only)}.")
    if role_counts["data"] > 0 or role_counts["log"] > 0:
        limitations.append(f"Excluded {role_counts['data']} data/run artifact(s) and {role_counts['log']} log file(s) from executable-code analysis.")
    limitations.append("Test execution and code coverage are NOT_RUN / NOT_MEASURED (untrusted repository code is never executed).")

    result: dict[str, Any] = {
        "repository_id": repository_id,
        "repository_name": repo.name,
        "commit_sha": commit_sha,
        "snapshot_id": snapshot_id,
        "schema_version": SCHEMA_VERSION,
        "classification": classification,
        "metrics": {
            "discovered_files": discovered,
            "eligible_files": discovered - excluded,
            "indexed_files": parsed_count,
            "excluded_files": excluded,
            "failed_files": failed_count,
            "parsed_files": parsed_count,
            "source_files": role_counts["production"],
            "test_files": role_counts["test"],
            "debug_files": role_counts["debug"],
            "doc_files": role_counts["doc"],
            "config_files": role_counts["config"],
            "build_files": role_counts["build"],
            "data_files": role_counts["data"],
            "log_files": role_counts["log"],
            "generated_files": role_counts["generated"],
            "symbols": symbol_count,
            "graph_edges": edge_count,
            "embedded_chunks": chunk_count,
            "code_language_denominator": sum(code_lang_counts.values()),
            "programming_languages": code_languages,
            "non_code_breakdown": dict(non_code_counts.most_common()),
            "source_role_breakdown": dict(role_counts),
            "metrics_note": "discovered_files == eligible_files + excluded_files; sum(source_role_breakdown) == discovered_files; source_files counts role=='production' only (excludes tests, conftest/test configs, debug scripts, logs, data artifacts).",
        },
        "dependencies": dep_info["dependencies"],
        "testing_frameworks_detected": named_test_frameworks,
        "testing_packages_declared": declared_test_packages,
        "manifest_scripts": dep_info["scripts"],
        "technologies": tech_inventory,
        "technologies_by_category": dict(tech_by_cat),
        "databases": active_databases,
        "entrypoints": entrypoints,
        "routes": route_inv,
        "workflows": workflows,
        "config_variable_names": sorted(config_env_names),
        "limitations": limitations,
    }

    _CACHE[cache_key] = (time.monotonic(), result)
    return result
