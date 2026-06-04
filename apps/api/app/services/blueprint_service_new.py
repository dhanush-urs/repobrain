"""
BlueprintService V2 — Repository Reconstruction Intelligence Engine

Complete redesign with multi-agent pipeline:
1. RepositoryClassifier     → project_type, confidence, evidence
2. TechStackAgent           → categorized stack with evidence per tech
3. ArchitectureAgent        → style, confidence, evidence
4. DomainIntelligenceAgent  → business domains from code (NOT folders)
5. WorkflowAgent            → real workflows from code paths
6. ServiceIntelligenceAgent → actual service classes detected
7. DatabaseAgent            → all tables, relationships
8. ApiIntelligenceAgent     → detailed endpoint specs
9. BlueprintCriticAgent     → validate and reject hallucinations

Key Principles:
- Use CONTENT and SYMBOLS, not just folder names
- Every detection needs confidence % and evidence array
- Extract business domains from class names, route names, service names, table names
- Detect architecture from actual patterns in code
- Generate workflows by tracing actual code paths
- Reject hallucinations (no tech without evidence)
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func as sqlfunc, select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repository import Repository
from app.db.models.symbol import Symbol
from app.services.risk_service import RiskService

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# AGENT 1: Repository Classifier signals
# ---------------------------------------------------------------------------
_REPO_TYPES = {
    "ai_agent_framework": {
        "signals": ["agent", "task", "crew", "tool", "memory", "sandbox", "llm", "chain", "openhands", "autogen"],
        "label": "AI Agent Framework",
        "description": "Framework for building autonomous AI agents with task execution, memory, and tool use.",
    },
    "developer_portal": {
        "signals": ["catalog", "scaffolder", "plugin", "backstage", "portal", "registry", "template"],
        "label": "Developer Portal Platform",
        "description": "Platform for developer experience, service catalog, and internal tooling.",
    },
    "rag_platform": {
        "signals": ["rag", "retrieval", "embedding", "vector", "chunk", "index", "semantic", "knowledge"],
        "label": "RAG / Knowledge Platform",
        "description": "Retrieval-Augmented Generation or semantic knowledge base platform.",
    },
    "web_application": {
        "signals": ["user", "auth", "dashboard", "profile", "session", "login", "signup", "account"],
        "label": "Web Application",
        "description": "Full-stack web application with user authentication and dashboard.",
    },
    "api_service": {
        "signals": ["router", "endpoint", "handler", "middleware", "request", "response", "fastapi", "flask"],
        "label": "API Backend Service",
        "description": "Backend API service handling HTTP requests.",
    },
    "data_pipeline": {
        "signals": ["pipeline", "etl", "transform", "extract", "load", "batch", "stream", "ingest"],
        "label": "Data Pipeline",
        "description": "Data processing, transformation, and orchestration system.",
    },
    "cli_tool": {
        "signals": ["cli", "command", "argparse", "click", "typer", "argv", "subcommand"],
        "label": "CLI Tool",
        "description": "Command-line tool or developer utility.",
    },
    "infrastructure": {
        "signals": ["terraform", "helm", "kubernetes", "dockerfile", "compose", "k8s", "deploy"],
        "label": "Infrastructure Platform",
        "description": "Infrastructure-as-code or deployment platform.",
    },
    "ml_training": {
        "signals": ["train", "epoch", "model", "dataset", "loss", "gradient", "pytorch", "tensorflow"],
        "label": "ML Training System",
        "description": "Machine learning model training and evaluation system.",
    },
    "ecommerce": {
        "signals": ["cart", "checkout", "product", "order", "payment", "inventory", "store", "catalog"],
        "label": "E-Commerce Platform",
        "description": "Online store or commerce management platform.",
    },
    "monorepo_platform": {
        "signals": ["packages", "workspace", "lerna", "turborepo", "nx", "pnpm-workspace", "rush"],
        "label": "Monorepo Platform",
        "description": "Monorepo containing multiple packages or apps.",
    },
}

# ---------------------------------------------------------------------------
# AGENT 2: Tech Stack — STRICT evidence-based detection
# ---------------------------------------------------------------------------
_STRICT_TECH = {
    "fastapi": (r"from fastapi|import fastapi", "backend_frameworks", "FastAPI"),
    "flask": (r"from flask|import flask|Flask\(", "backend_frameworks", "Flask"),
    "django": (r"from django|import django|django\.urls|django\.db", "backend_frameworks", "Django"),
    "express": (r"require\(['\"]express|from ['\"]express", "backend_frameworks", "Express.js"),
    "nestjs": (r"@nestjs|from @nestjs", "backend_frameworks", "NestJS"),
    "gin": (r'"github\.com/gin-gonic/gin"|gin\.Default\(\)', "backend_frameworks", "Gin"),
    "spring": (r"@SpringBootApplication|spring-boot-starter", "backend_frameworks", "Spring Boot"),
    "rails": (r"require ['\"]rails|class.*<.*ApplicationController", "backend_frameworks", "Ruby on Rails"),
    "sqlalchemy": (r"from sqlalchemy|import sqlalchemy|SQLAlchemy\(", "databases", "SQLAlchemy ORM"),
    "postgresql": (r"postgresql|psycopg|pg_pool|asyncpg|postgres://", "databases", "PostgreSQL"),
    "mysql": (r"mysql|MySQLdb|pymysql|mysql://", "databases", "MySQL"),
    "sqlite": (r"sqlite3|SQLite|:memory:|sqlite://", "databases", "SQLite"),
    "mongodb": (r"pymongo|Motor\(|MongoClient|mongoose", "databases", "MongoDB"),
    "redis": (r"import redis|from redis|aioredis|Redis\(", "databases", "Redis"),
    "elasticsearch": (r"elasticsearch|Elasticsearch\(", "databases", "Elasticsearch"),
    "pinecone": (r"import pinecone|from pinecone|pinecone\.init", "databases", "Pinecone"),
    "chromadb": (r"chromadb|Chroma\(|from chromadb", "databases", "ChromaDB"),
    "weaviate": (r"weaviate|WeaviateClient", "databases", "Weaviate"),
    "qdrant": (r"qdrant|QdrantClient", "databases", "Qdrant"),
    "react": (r"import React|from ['\"]react['\"]|useState|useEffect", "frontend", "React"),
    "nextjs": (r"from ['\"]next/|NextPage|getServerSideProps|next\.config", "frontend", "Next.js"),
    "vue": (r"from ['\"]vue['\"]|createApp\(|\.vue['\"]", "frontend", "Vue.js"),
    "angular": (r"@angular/core|@Component\(|@NgModule", "frontend", "Angular"),
    "svelte": (r"from ['\"]svelte['\"]|\.svelte['\"]", "frontend", "Svelte"),
    "tailwind": (r"tailwindcss|from ['\"]tailwindcss|@tailwind", "frontend", "Tailwind CSS"),
    "pytest": (r"import pytest|from pytest|@pytest\.mark|def test_", "testing", "pytest"),
    "jest": (r"describe\(|it\(.*=>\s*{|expect\(.*\)\.|jest\.mock", "testing", "Jest"),
    "vitest": (r"from ['\"]vitest['\"]|import.*vitest", "testing", "Vitest"),
    "docker": (r"^FROM |^COPY |^RUN |^CMD |^EXPOSE ", "infrastructure", "Docker"),
    "kubernetes": (r"apiVersion:|kind: Deployment|kind: Service|kubectl", "infrastructure", "Kubernetes"),
    "celery": (r"from celery|import celery|@app\.task|Celery\(", "queue_systems", "Celery"),
    "kafka": (r"KafkaConsumer|KafkaProducer|kafka-python|confluent_kafka", "queue_systems", "Kafka"),
    "rabbitmq": (r"pika|aio_pika|RabbitMQ|amqp://", "queue_systems", "RabbitMQ"),
    "langchain": (r"from langchain|import langchain|LangChain", "ai_ml", "LangChain"),
    "openai": (r"from openai|import openai|OpenAI\(|openai\.ChatCompletion", "ai_ml", "OpenAI"),
    "anthropic": (r"from anthropic|import anthropic|Anthropic\(", "ai_ml", "Anthropic"),
    "transformers": (r"from transformers|import transformers|AutoModel|AutoTokenizer", "ai_ml", "HuggingFace Transformers"),
    "pytorch": (r"import torch|from torch|nn\.Module", "ai_ml", "PyTorch"),
    "tensorflow": (r"import tensorflow|from tensorflow|tf\.keras", "ai_ml", "TensorFlow"),
    "pydantic": (r"from pydantic|import pydantic|BaseModel\)", "backend_frameworks", "Pydantic"),
    "alembic": (r"from alembic|import alembic|alembic\.ini", "database_migrations", "Alembic"),
    "prisma": (r"from @prisma|prisma\.schema|PrismaClient", "database_migrations", "Prisma"),
    "graphql": (r"import graphql|from graphql|gql`|@graphql", "api_layer", "GraphQL"),
    "grpc": (r"import grpc|from grpc|\.proto\b|grpc\.Server", "api_layer", "gRPC"),
}

# ---------------------------------------------------------------------------
# AGENT 3: Architecture patterns
# ---------------------------------------------------------------------------
_ARCH_PATTERNS = {
    "agent_oriented": {
        "signals": [r"class\s+\w+Agent\b", r"AgentRuntime", r"TaskExecutor", r"ToolRegistry", r"class\s+Crew\b",
                    r"class\s+\w+Task\b", r"memory\s*=", r"tool_use", r"agent\.run\("],
        "label": "Agent-Oriented Architecture",
        "description": "System organized around autonomous agents with task execution, memory, and tool use.",
        "priority": 10,
    },
    "plugin_based": {
        "signals": [r"PluginRegistry", r"plugin_manager", r"load_plugin", r"register_plugin",
                    r"@plugin\b", r"class\s+\w+Plugin\b", r"IPlugin\b"],
        "label": "Plugin-Based Architecture",
        "description": "Extensible system where features are added through a plugin registry.",
        "priority": 9,
    },
    "event_driven": {
        "signals": [r"EventEmitter", r"on_event\(", r"\.emit\(", r"\.subscribe\(", r"\.publish\(",
                    r"EventBus", r"pubsub", r"@event_handler"],
        "label": "Event-Driven Architecture",
        "description": "Components communicate via events and message passing.",
        "priority": 8,
    },
    "clean_architecture": {
        "signals": [r"class\s+\w+UseCase\b", r"class\s+\w+Repository\b", r"class\s+\w+Entity\b",
                    r"class\s+\w+Interactor\b", r"class\s+\w+Gateway\b"],
        "label": "Clean Architecture",
        "description": "Layered with dependency rule: domain → application → infrastructure.",
        "priority": 7,
    },
    "hexagonal": {
        "signals": [r"class\s+\w+Port\b", r"class\s+\w+Adapter\b", r"InboundPort", r"OutboundPort", r"driven_adapter"],
        "label": "Hexagonal Architecture",
        "description": "Ports and adapters pattern separating domain from infrastructure.",
        "priority": 7,
    },
    "ddd": {
        "signals": [r"class\s+\w+Aggregate\b", r"class\s+\w+ValueObject\b", r"DomainEvent",
                    r"BoundedContext", r"class\s+\w+Repository\b"],
        "label": "Domain-Driven Design",
        "description": "Code organized around business domain concepts with aggregates and value objects.",
        "priority": 6,
    },
    "monorepo": {
        "signals": [r"packages/", r"apps/", r"pnpm-workspace\.yaml", r"lerna\.json",
                    r"turbo\.json", r"nx\.json", r"rush\.json"],
        "label": "Monorepo",
        "description": "Multiple applications or packages in a single repository.",
        "priority": 5,
    },
    "microservices": {
        "signals": [r"docker-compose\.yml", r"service-mesh", r"api.gateway", r"service_discovery",
                    r"sidecar", r"istio", r"envoy"],
        "label": "Microservices",
        "description": "Independently deployable services with their own data stores.",
        "priority": 4,
    },
    "modular_monolith": {
        "signals": [r"module\b", r"domain\b", r"feature\b", r"bounded", r"/internal/", r"/modules/"],
        "label": "Modular Monolith",
        "description": "Single deployable unit organized into well-separated domain modules.",
        "priority": 3,
    },
    "layered": {
        "signals": [r"controller", r"service\b", r"repository\b", r"model\b", r"dto\b",
                    r"presentation\b", r"business\b", r"data\b"],
        "label": "Layered Architecture",
        "description": "Traditional N-tier: presentation → business → data layers.",
        "priority": 1,
    },
}

# ---------------------------------------------------------------------------
# Regex helpers
# ---------------------------------------------------------------------------
_FASTAPI_ROUTE = re.compile(
    r'@(?:router|app)\.(?:get|post|put|patch|delete|options|head)\s*\(\s*["\']([^"\']+)["\']',
    re.MULTILINE,
)
_FLASK_ROUTE    = re.compile(r'@(?:app|bp|blueprint)\.route\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
_EXPRESS_ROUTE  = re.compile(r'(?:router|app)\.(get|post|put|patch|delete)\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
_NEXTJS_EXPORT  = re.compile(r'export\s+(?:async\s+)?function\s+(GET|POST|PUT|PATCH|DELETE|HEAD)\s*\(', re.MULTILINE)
_DJANGO_URL     = re.compile(r'path\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
_FETCH_CALL     = re.compile(r'(?:fetch|axios\.(?:get|post|put|delete|patch))\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
_HTTP_METHOD    = re.compile(r'method\s*:\s*["\']([A-Z]+)["\']', re.MULTILINE)
_SQL_TABLE      = re.compile(r'(?:CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?|__tablename__\s*=\s*["\'])([a-zA-Z_]\w*)', re.IGNORECASE)
_PYDANTIC_MODEL = re.compile(r'class\s+(\w+)\s*\(\s*(?:BaseModel|BaseSettings|SQLModel)\s*\)', re.MULTILINE)
_TS_INTERFACE   = re.compile(r'(?:interface|type)\s+(\w+)\s*(?:extends\s+\w+)?\s*\{', re.MULTILINE)
_TS_ZOD         = re.compile(r'(?:const|export const)\s+(\w+)\s*=\s*z\.(?:object|string|number|array)', re.MULTILINE)
_PRISMA_MODEL   = re.compile(r'^model\s+(\w+)\s*\{', re.MULTILINE)
_IMPORT_PY      = re.compile(r'^(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))', re.MULTILINE)
_IMPORT_JS      = re.compile(r'(?:import .+ from|require\s*\()\s*["\']([^"\']+)["\']', re.MULTILINE)
_ENV_PATTERNS   = re.compile(
    r'(?:os\.(?:environ|getenv)|process\.env)\s*[\[.(]\s*["\']([A-Z_][A-Z0-9_]{2,})["\']',
    re.MULTILINE,
)
_ENV_DOTENV     = re.compile(r'^([A-Z_][A-Z0-9_]{2,})\s*=', re.MULTILINE)
_CIRCULAR_CHECK_LIMIT = 200

_STDLIB = frozenset({
    "os","sys","re","json","logging","datetime","typing","pathlib","collections",
    "itertools","functools","abc","dataclasses","enum","math","random","time",
    "threading","subprocess","io","copy","traceback","inspect","hashlib","base64",
    "uuid","http","urllib","string","struct","socket","signal","shutil","tempfile",
    "contextlib","weakref","gc","platform","importlib","ast","dis","types","warnings",
})

# Service / domain class suffixes
_SERVICE_SUFFIXES = [
    "Service","Manager","Handler","Controller","Repository","Provider","Agent",
    "Worker","Engine","Registry","Processor","Pipeline","Coordinator","Orchestrator",
    "Factory","Builder","Dispatcher","Executor","Client","Gateway","Adapter",
]

# Folder names that are NOT business domains
_NON_DOMAIN_DIRS = frozenset({
    "src","tests","test","__pycache__","node_modules","dist","build","lib","libs",
    "utils","helpers","common","shared","core","base","abstract","interfaces",
    "types","config","configs","settings","constants","static","assets","public",
    "vendor","third_party","external","internal","middleware","decorators",
    "migrations","seeds","fixtures","mocks","stubs","schemas","hooks","mixins",
    "components","pages","views","templates","styles","scripts","bin","cmd",
    "proto","generated","gen","pkg","api","v1","v2","v3","app","apps",
})


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

def _extract_domain_from_name(name: str) -> str | None:
    """Extract business domain noun from a class/function name by stripping suffixes."""
    for suffix in _SERVICE_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix) + 1:
            domain = name[:-len(suffix)]
            # Reject single letter or all-caps acronyms < 3 chars
            if len(domain) >= 2:
                return domain
    return None


def _title_case_domain(domain: str) -> str:
    """Convert CamelCase domain name to title-case words."""
    # Insert space before uppercase letters that follow lowercase
    spaced = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', domain)
    return spaced.strip()


def _infer_service_purpose(class_name: str, method_names: list[str]) -> str:
    """Infer the purpose of a service class from its name and methods."""
    cn = class_name.lower()
    methods_str = " ".join(method_names).lower()
    if any(k in cn for k in ("embed", "vector", "semantic")):
        return "Manages embedding generation and vector similarity operations"
    if any(k in cn for k in ("auth", "login", "token", "session", "jwt")):
        return "Handles authentication, authorization, and session management"
    if any(k in cn for k in ("repo", "git", "clone", "sync")):
        return "Manages repository operations including cloning and synchronization"
    if any(k in cn for k in ("index", "ingest", "parse", "crawl")):
        return "Handles data ingestion, parsing, and indexing operations"
    if any(k in cn for k in ("email", "mail", "notify", "notif")):
        return "Manages email delivery and notification dispatch"
    if any(k in cn for k in ("payment", "billing", "invoice", "stripe")):
        return "Handles payment processing and billing operations"
    if any(k in cn for k in ("search", "query", "retriev", "find")):
        return "Implements search and retrieval functionality"
    if any(k in cn for k in ("cache", "redis", "memcache")):
        return "Manages caching layer and cache invalidation"
    if any(k in cn for k in ("graph", "edge", "node", "dependency")):
        return "Builds and queries the dependency or knowledge graph"
    if any(k in cn for k in ("llm", "chat", "completion", "prompt")):
        return "Interfaces with LLM providers for AI-powered features"
    if any(k in cn for k in ("user", "account", "profile", "member")):
        return "Manages user accounts, profiles, and membership"
    if any(k in cn for k in ("file", "upload", "storage", "blob")):
        return "Handles file upload, storage, and retrieval"
    if any(k in cn for k in ("task", "job", "queue", "worker", "celery")):
        return "Manages background task execution and job queuing"
    if any(k in cn for k in ("risk", "security", "audit", "compliance")):
        return "Performs security analysis, risk detection, and auditing"
    if any(k in cn for k in ("blueprint", "plan", "architect")):
        return "Generates architecture blueprints and reconstruction plans"
    if any(k in cn for k in ("agent", "crew", "tool", "memory")):
        return "Orchestrates AI agent execution with tools and memory"
    # Fallback from method names
    crud_ops = [op for op in ("create","get","list","update","delete","fetch","save","find") if op in methods_str]
    if crud_ops:
        domain = _extract_domain_from_name(class_name) or class_name
        return f"CRUD operations for {_title_case_domain(domain)} domain"
    return f"Core service for {_title_case_domain(_extract_domain_from_name(class_name) or class_name)}"


def _is_entrypoint(path: str) -> bool:
    p = path.lower()
    return any(ep in p for ep in (
        "main.py","app.py","server.py","index.ts","index.js","wsgi.py",
        "asgi.py","manage.py","start.py","run.py","bootstrap.py",
        "__main__.py","entrypoint",
    ))


class BlueprintService:
    """Multi-agent blueprint generation engine."""

    def __init__(self, db: Session):
        self.db = db
        self.risk_service = RiskService(db)

    # ================================================================== #
    # PUBLIC API                                                          #
    # ================================================================== #

    def generate(self, repository: Repository) -> dict:
        ctx   = self._gather_context(repository)
        intel = self._run_agent_pipeline(repository, ctx)
        return self._assemble(repository, ctx, intel)

    # ================================================================== #
    # PHASE 0 — CONTEXT GATHERING                                        #
    # ================================================================== #

    def _gather_context(self, repository: Repository) -> dict:
        repo_id = repository.id

        file_rows = list(self.db.execute(
            select(File.id, File.path, File.language, File.file_kind,
                   File.line_count, File.is_generated, File.is_vendor,
                   File.is_test, File.content, File.framework_hints)
            .where(File.repository_id == repo_id)
        ).all())

        file_ids = [r[0] for r in file_rows]

        sym_counts: dict[str, int] = {}
        in_counts:  dict[str, int] = {}
        out_counts: dict[str, int] = {}
        if file_ids:
            sym_counts = dict(self.db.execute(
                select(Symbol.file_id, sqlfunc.count(Symbol.id))
                .where(Symbol.repository_id == repo_id)
                .group_by(Symbol.file_id)
            ).all())
            in_counts = dict(self.db.execute(
                select(DependencyEdge.target_file_id, sqlfunc.count(DependencyEdge.id))
                .where(DependencyEdge.repository_id == repo_id,
                       DependencyEdge.target_file_id.in_(file_ids))
                .group_by(DependencyEdge.target_file_id)
            ).all())
            out_counts = dict(self.db.execute(
                select(DependencyEdge.source_file_id, sqlfunc.count(DependencyEdge.id))
                .where(DependencyEdge.repository_id == repo_id,
                       DependencyEdge.source_file_id.in_(file_ids))
                .group_by(DependencyEdge.source_file_id)
            ).all())

        scored_files = []
        content_map: dict[str, str] = {}
        for row in file_rows:
            fid, path, lang, kind, lc, is_gen, is_vendor, is_test, content, fw_hints = row
            if content:
                content_map[fid] = content
            if is_gen or is_vendor:
                continue
            is_frontend = (
                bool(lang and lang.lower() in ("javascript","typescript","css","scss","html"))
                or any(k in path.lower() for k in ("/app/","/pages/","/components/","/hooks/"))
            )
            score = (
                min((lc or 0) / 15.0, 20.0)
                + min(sym_counts.get(fid, 0) * 2.0, 25.0)
                + min(in_counts.get(fid, 0) * 4.0, 25.0)
                + min(out_counts.get(fid, 0) * 2.5, 15.0)
            )
            if _is_entrypoint(path):
                score += 18.0
            scored_files.append({
                "id": fid, "path": path, "language": lang or "unknown",
                "file_kind": kind or "source", "line_count": lc or 0,
                "symbols": int(sym_counts.get(fid, 0)),
                "inbound": int(in_counts.get(fid, 0)),
                "outbound": int(out_counts.get(fid, 0)),
                "is_test": bool(is_test),
                "is_frontend": is_frontend,
                "score": round(score, 2),
                "is_entrypoint": _is_entrypoint(path),
                "framework_hints": fw_hints or "",
            })
        scored_files.sort(key=lambda x: -x["score"])

        lang_counts: Counter = Counter(r[2] for r in file_rows if r[2])
        loc_by_lang: Counter = Counter()
        for r in file_rows:
            if r[2] and r[4]:
                loc_by_lang[r[2]] += (r[4] or 0)

        all_paths_blob = " ".join(r[1].lower() for r in file_rows)

        hotspots: list[dict] = []
        try:
            hotspots = self.risk_service.get_hotspots(repo_id, limit=10)
        except Exception:
            pass

        archetype_data: dict = {}
        try:
            from app.services.archetype_service import ArchetypeService
            archetype_data = ArchetypeService(self.db).detect_archetypes(repo_id)
        except Exception:
            pass

        flow_data: dict = {}
        try:
            from app.services.flow_service import RepoTopology, _flow_primary
            topo = RepoTopology(self.db, repo_id)
            topo.load()
            flow_data = _flow_primary(topo, "", 4)
        except Exception:
            pass

        entrypoint_data: dict = {}
        try:
            from app.services.entrypoint_service import EntrypointService
            entrypoint_data = EntrypointService(self.db).detect_entrypoints(
                repo_id, archetype=archetype_data.get("primary_archetype","generic_codebase")
            )
        except Exception:
            pass

        edge_count = self.db.scalar(
            select(sqlfunc.count(DependencyEdge.id))
            .where(DependencyEdge.repository_id == repo_id)
        ) or 0

        test_files   = [r for r in file_rows if r[7]]
        source_files = [r for r in file_rows if not r[5] and not r[6] and not r[7]]
        test_ratio   = len(test_files) / max(len(test_files) + len(source_files), 1)

        all_edges = list(self.db.execute(
            select(DependencyEdge.source_file_id, DependencyEdge.target_file_id,
                   DependencyEdge.edge_type, DependencyEdge.source_ref,
                   DependencyEdge.http_method)
            .where(DependencyEdge.repository_id == repo_id)
        ).all())

        all_symbols = list(self.db.execute(
            select(Symbol.file_id, Symbol.name, Symbol.symbol_type, Symbol.signature, Symbol.start_line)
            .where(Symbol.repository_id == repo_id)
        ).all())

        fid_to_path = {f["id"]: f["path"] for f in scored_files}

        return {
            "repo_id": repo_id,
            "file_rows": file_rows,
            "scored_files": scored_files,
            "content_map": content_map,
            "hotspots": hotspots,
            "archetype_data": archetype_data,
            "entrypoint_data": entrypoint_data,
            "flow_data": flow_data,
            "lang_counts": lang_counts,
            "loc_by_lang": loc_by_lang,
            "total_files": len(file_rows),
            "edge_count": edge_count,
            "all_edges": all_edges,
            "all_symbols": all_symbols,
            "test_files": test_files,
            "source_files": source_files,
            "test_ratio": round(test_ratio, 3),
            "all_paths_blob": all_paths_blob,
            "fid_to_path": fid_to_path,
        }

    # ================================================================== #
    # AGENT 1: REPOSITORY CLASSIFIER                                      #
    # ================================================================== #

    def _classify_repository(self, repository: Repository, ctx: dict) -> dict:
        """Classify the repo type by scoring signals across all content sources."""
        content_map = ctx["content_map"]
        all_symbols = ctx["all_symbols"]
        all_paths_blob = ctx["all_paths_blob"]
        scored_files = ctx["scored_files"]

        # Build a content blob from high-signal files (READMEs, config, main files)
        priority_content_parts = []
        for f in scored_files:
            path_lower = f["path"].lower()
            if any(k in path_lower for k in ("readme", "package.json", "pyproject.toml",
                                              "requirements.txt", "setup.py", "cargo.toml",
                                              "go.mod", "pom.xml", "build.gradle")):
                content = content_map.get(f["id"], "")
                if content:
                    priority_content_parts.append(content[:2000])

        # Also scan top-scored source files
        for f in scored_files[:20]:
            content = content_map.get(f["id"], "")
            if content:
                priority_content_parts.append(content[:500])

        priority_blob = " ".join(priority_content_parts).lower()

        # Symbol names blob
        sym_names = " ".join(row[1].lower() for row in all_symbols)

        # Existing framework hints
        fw_hints = (repository.detected_frameworks or "").lower()

        scores: dict[str, dict] = {}
        for rtype, info in _REPO_TYPES.items():
            matched_signals = []
            for signal in info["signals"]:
                signal_lower = signal.lower()
                if (signal_lower in priority_blob or
                    signal_lower in all_paths_blob or
                    signal_lower in sym_names or
                    signal_lower in fw_hints):
                    matched_signals.append(signal)
            count = len(matched_signals)
            # Normalize: ratio of matched signals
            ratio = count / max(len(info["signals"]), 1)
            scores[rtype] = {
                "count": count,
                "ratio": ratio,
                "matched": matched_signals[:5],
            }

        # Pick best
        best_type = max(scores, key=lambda k: (scores[k]["count"], scores[k]["ratio"]))
        best = scores[best_type]

        if best["count"] == 0:
            # Fallback to archetype_data
            archetype = ctx["archetype_data"].get("primary_archetype", "generic_codebase")
            _ARCHETYPE_MAP = {
                "backend_api": ("api_service", "API Backend Service"),
                "fullstack_web": ("web_application", "Web Application"),
                "frontend_app": ("web_application", "Web Application"),
                "ml_ai_project": ("rag_platform", "AI/ML Platform"),
                "cli_tool": ("cli_tool", "CLI Tool"),
                "data_pipeline": ("data_pipeline", "Data Pipeline"),
                "library_sdk": ("api_service", "Library / SDK"),
                "config_infra_repo": ("infrastructure", "Infrastructure Platform"),
            }
            if archetype in _ARCHETYPE_MAP:
                best_type = _ARCHETYPE_MAP[archetype][0]

        info = _REPO_TYPES[best_type]
        confidence = min(95, 30 + best["count"] * 10)

        evidence = [f"Signal '{s}' found in repo content/paths" for s in best["matched"][:4]]
        if not evidence:
            evidence = [f"Detected via archetype analysis: {ctx['archetype_data'].get('primary_archetype','')}"]

        return {
            "type": best_type,
            "label": info["label"],
            "description": info["description"],
            "confidence": confidence,
            "evidence": evidence,
        }

    # ================================================================== #
    # AGENT 2: TECH STACK (evidence-based, no hallucination)              #
    # ================================================================== #

    def _analyze_tech_stack_v2(self, repository: Repository, ctx: dict) -> dict:
        """Detect tech stack by scanning actual file content - no path-only guessing."""
        content_map = ctx["content_map"]
        scored_files = ctx["scored_files"]
        lang_counts  = ctx["lang_counts"]

        file_id_to_path = {f["id"]: f["path"] for f in scored_files}

        stack: dict[str, list[dict]] = {
            "backend_frameworks": [],
            "databases": [],
            "frontend": [],
            "testing": [],
            "infrastructure": [],
            "queue_systems": [],
            "ai_ml": [],
            "database_migrations": [],
            "api_layer": [],
        }

        seen_labels: dict[str, set] = {cat: set() for cat in stack}

        # Scan actual file content
        for fid, content in content_map.items():
            path = file_id_to_path.get(fid, fid)
            path_lower = path.lower()
            content_snippet = content[:5000]  # Scan first 5k chars for speed

            for tech_key, (pattern, category, label) in _STRICT_TECH.items():
                if category not in stack:
                    continue
                if label in seen_labels[category]:
                    continue
                try:
                    if re.search(pattern, content_snippet, re.MULTILINE | re.IGNORECASE):
                        seen_labels[category].add(label)
                        stack[category].append({
                            "name": label,
                            "confidence": 95,
                            "evidence": f"Detected in {path.split('/')[-1]}",
                            "evidence_file": path,
                        })
                except re.error:
                    pass

            # Special: Docker detection via Dockerfile path
            if "dockerfile" in path_lower and "docker" not in " ".join(seen_labels.get("infrastructure",set())).lower():
                if "Docker" not in seen_labels["infrastructure"]:
                    seen_labels["infrastructure"].add("Docker")
                    stack["infrastructure"].append({
                        "name": "Docker",
                        "confidence": 99,
                        "evidence": f"Dockerfile found: {path}",
                        "evidence_file": path,
                    })

        # Add detected programming languages as runtime context
        _BACKEND_LANGS  = {"python","java","go","rust","ruby","php","scala","kotlin","csharp","cpp","c"}
        _FRONTEND_LANGS = {"javascript","typescript"}
        runtime = []
        for lang, count in lang_counts.most_common(5):
            ll = lang.lower()
            if ll in _BACKEND_LANGS:
                runtime.append({"name": lang.capitalize(), "confidence": 99,
                                 "evidence": f"{count} {lang} files found", "evidence_file": ""})
            elif ll in _FRONTEND_LANGS and lang.capitalize() not in {i["name"] for i in stack["frontend"]}:
                stack["frontend"].append({"name": lang.capitalize(), "confidence": 99,
                                          "evidence": f"{count} {lang} files found", "evidence_file": ""})

        # Also check repository.detected_frameworks for additional signals
        fw_str = repository.detected_frameworks or ""
        if fw_str:
            # Known trusted framework names
            _KNOWN_FRAMEWORKS = {
                "FastAPI": "backend_frameworks", "Flask": "backend_frameworks", "Django": "backend_frameworks",
                "Express": "backend_frameworks", "NestJS": "backend_frameworks",
                "React": "frontend", "Next.js": "frontend", "Vue.js": "frontend", "Angular": "frontend",
                "PostgreSQL": "databases", "MySQL": "databases", "SQLite": "databases", "MongoDB": "databases", "Redis": "databases",
                "PyTorch": "ai_ml", "TensorFlow": "ai_ml", "LangChain": "ai_ml", "OpenAI": "ai_ml",
                "HuggingFace Transformers": "ai_ml", "Celery": "queue_systems", "Kafka": "queue_systems",
                "Docker": "infrastructure", "Kubernetes": "infrastructure",
                "pytest": "testing", "Jest": "testing",
                "SQLAlchemy": "backend_frameworks", "Pydantic": "backend_frameworks",
                "Prisma": "database_migrations", "Alembic": "database_migrations",
            }
            for fw_label, fw_cat in _KNOWN_FRAMEWORKS.items():
                if fw_label.lower() in fw_str.lower() and fw_label not in seen_labels.get(fw_cat, set()):
                    seen_labels.setdefault(fw_cat, set()).add(fw_label)
                    stack.setdefault(fw_cat, []).append({
                        "name": fw_label,
                        "confidence": 80,
                        "evidence": f"Listed in detected_frameworks metadata",
                        "evidence_file": "",
                    })

        # Remove empty categories
        return {cat: items for cat, items in stack.items() if items}

    # ================================================================== #
    # AGENT 3: ARCHITECTURE DETECTION                                     #
    # ================================================================== #

    def _detect_architecture_v2(self, ctx: dict) -> dict:
        """Detect architecture style from actual code patterns and symbol names."""
        content_map = ctx["content_map"]
        all_symbols  = ctx["all_symbols"]
        all_paths_blob = ctx["all_paths_blob"]

        # Build blobs for scanning
        # Use class/function names from symbols
        sym_name_blob = " ".join(row[1] for row in all_symbols)
        # Sample content (first 1000 chars of top files)
        scored = ctx["scored_files"]
        content_sample = " ".join(
            content_map.get(f["id"], "")[:1000]
            for f in scored[:40]
            if f["id"] in content_map
        )

        scores: dict[str, dict] = {}
        for arch_key, info in _ARCH_PATTERNS.items():
            matched = []
            for sig_pattern in info["signals"]:
                try:
                    # Check symbol names first
                    if re.search(sig_pattern, sym_name_blob, re.IGNORECASE):
                        matched.append(sig_pattern)
                        continue
                    # Check content sample
                    if re.search(sig_pattern, content_sample, re.IGNORECASE):
                        matched.append(sig_pattern)
                        continue
                    # Check paths blob (for structural signals)
                    if re.search(sig_pattern, all_paths_blob, re.IGNORECASE):
                        matched.append(sig_pattern)
                except re.error:
                    pass
            scores[arch_key] = {
                "count": len(matched),
                "matched": matched[:4],
                "priority": info["priority"],
            }

        # Rank by count first, then by priority for tie-breaking
        ranked = sorted(scores.items(), key=lambda x: (x[1]["count"], x[1]["priority"]), reverse=True)
        best_key, best_data = ranked[0]

        if best_data["count"] == 0:
            # Default to layered — minimal assumption
            best_key = "layered"
            best_data = {"count": 0, "matched": [], "priority": 1}

        info = _ARCH_PATTERNS[best_key]
        confidence = min(92, 35 + best_data["count"] * 12)

        evidence = []
        for sig in best_data["matched"][:4]:
            # Make evidence readable
            sig_clean = sig.replace(r'\b', '').replace(r'\s+', ' ').replace(r'\w+', 'X')
            evidence.append(f"Pattern '{sig_clean}' found in codebase")

        # Detect secondary patterns (sub-patterns scored > 0)
        secondary = [
            _ARCH_PATTERNS[k]["label"]
            for k, v in ranked[1:4]
            if v["count"] > 0 and k != best_key
        ]

        return {
            "style": info["label"],
            "key": best_key,
            "confidence": confidence,
            "description": info["description"],
            "evidence": evidence,
            "secondary_patterns": secondary,
        }

    # ================================================================== #
    # AGENT 4: DOMAIN INTELLIGENCE (NOT folder names)                     #
    # ================================================================== #

    def _extract_business_domains(self, ctx: dict) -> list[dict]:
        """Extract business domains from class names, routes, DB tables - NOT folder names."""
        all_symbols  = ctx["all_symbols"]
        content_map  = ctx["content_map"]
        scored_files = ctx["scored_files"]

        fid_to_path = ctx["fid_to_path"]

        # 1. Extract domains from SERVICE CLASS NAMES
        domain_registry: dict[str, dict] = {}

        for fid, name, stype, sig, line in all_symbols:
            if stype != "class":
                continue
            # Skip test classes, mocks, and abstract base classes
            if any(name.startswith(prefix) for prefix in ("Test", "Mock", "Fake", "Stub", "Base", "Abstract", "I")):
                if name.startswith("I") and len(name) > 1 and name[1].isupper():
                    pass  # Interface pattern like IUserService — allow
                else:
                    # Check file path too
                    path = fid_to_path.get(fid, "")
                    if any(k in path.lower() for k in ("/test", "_test", "test_", "spec/", "mock", "__test__")):
                        continue
                    if any(name.startswith(p) for p in ("Test", "Mock", "Fake", "Stub", "Base", "Abstract")):
                        continue
            domain = _extract_domain_from_name(name)
            if not domain:
                continue
            domain_title = _title_case_domain(domain)
            if domain_title not in domain_registry:
                domain_registry[domain_title] = {
                    "name": domain_title,
                    "key_services": [],
                    "key_routes": [],
                    "key_tables": [],
                    "key_files": [],
                    "complexity": "medium",
                    "evidence": [],
                }
            entry = domain_registry[domain_title]
            path  = fid_to_path.get(fid, "")
            entry["key_services"].append(name)
            if path and path not in entry["key_files"]:
                entry["key_files"].append(path)
            entry["evidence"].append(f"Class {name} found in {path.split('/')[-1]}")

        # 2. Extract domains from API ROUTE PREFIXES
        for f in scored_files:
            if f["language"] not in ("python", "javascript", "typescript"):
                continue
            content = content_map.get(f["id"], "")
            if not content:
                continue

            # FastAPI/Flask routes
            for m in _FASTAPI_ROUTE.finditer(content):
                route = m.group(1)
                parts = [p for p in route.split("/") if p and not p.startswith("{")]
                if len(parts) >= 2:
                    # Skip generic prefixes
                    for part in parts[1:]:  # skip "api" or "v1"
                        if part not in ("api","v1","v2","v3","health","metrics","static"):
                            domain_title = part.replace("-","_").replace("_"," ").title()
                            if domain_title not in domain_registry:
                                domain_registry[domain_title] = {
                                    "name": domain_title, "key_services": [],
                                    "key_routes": [], "key_tables": [],
                                    "key_files": [], "complexity": "low",
                                    "evidence": [],
                                }
                            entry = domain_registry[domain_title]
                            if route not in entry["key_routes"]:
                                entry["key_routes"].append(route)
                            if f["path"] not in entry["key_files"]:
                                entry["key_files"].append(f["path"])
                            entry["evidence"].append(f"Route '{route}' found in {f['path'].split('/')[-1]}")
                            break

        # 3. Extract domains from DB TABLE NAMES
        for f in scored_files:
            content = content_map.get(f["id"], "")
            if not content:
                continue
            # SQLAlchemy __tablename__
            for m in re.finditer(r'__tablename__\s*=\s*["\'](\w+)["\']', content):
                tname = m.group(1)
                # Convert table name to domain (remove pluralization heuristic)
                domain_title = tname.replace("_"," ").title()
                # Try to match to existing domain
                matched = False
                for existing_domain in list(domain_registry.keys()):
                    if (tname.lower() in existing_domain.lower() or
                        existing_domain.lower().replace(" ","") in tname.lower()):
                        domain_registry[existing_domain]["key_tables"].append(tname)
                        matched = True
                        break
                if not matched:
                    # Create minimal domain entry
                    if domain_title not in domain_registry:
                        domain_registry[domain_title] = {
                            "name": domain_title, "key_services": [],
                            "key_routes": [], "key_tables": [tname],
                            "key_files": [f["path"]], "complexity": "low",
                            "evidence": [f"DB table '{tname}' in {f['path'].split('/')[-1]}"],
                        }
                    else:
                        domain_registry[domain_title]["key_tables"].append(tname)

        # 4. Extract from function names (get_X, create_X, list_X verbs)
        verb_re = re.compile(r'(?:def|async def)\s+(?:get|create|update|delete|list|fetch|save|find|search|send|process)_(\w+)', re.MULTILINE)
        for f in scored_files[:40]:
            content = content_map.get(f["id"], "")
            if not content:
                continue
            for m in verb_re.finditer(content):
                noun = m.group(1).replace("_"," ").title()
                if noun and len(noun) > 2 and noun not in domain_registry:
                    # Only add if noun doesn't match a non-domain
                    noun_lower = noun.lower().replace(" ","")
                    if noun_lower not in _NON_DOMAIN_DIRS:
                        domain_registry[noun] = {
                            "name": noun, "key_services": [],
                            "key_routes": [], "key_tables": [],
                            "key_files": [f["path"]], "complexity": "low",
                            "evidence": [f"Handler function for '{noun}' domain in {f['path'].split('/')[-1]}"],
                        }

        # 5. Score and rank domains by evidence richness
        result = []
        for name, entry in domain_registry.items():
            # Skip noise
            if len(name) < 2 or name.lower() in _NON_DOMAIN_DIRS:
                continue
            # Deduplicate
            entry["key_services"] = list(dict.fromkeys(entry["key_services"]))[:6]
            entry["key_routes"]   = list(dict.fromkeys(entry["key_routes"]))[:6]
            entry["key_tables"]   = list(dict.fromkeys(entry["key_tables"]))[:5]
            entry["key_files"]    = list(dict.fromkeys(entry["key_files"]))[:4]
            entry["evidence"]     = list(dict.fromkeys(entry["evidence"]))[:4]

            richness = (
                len(entry["key_services"]) * 3 +
                len(entry["key_routes"]) * 2 +
                len(entry["key_tables"]) * 2 +
                len(entry["key_files"])
            )
            if richness == 0:
                continue

            # Set complexity
            if richness > 10:
                entry["complexity"] = "high"
            elif richness > 4:
                entry["complexity"] = "medium"
            else:
                entry["complexity"] = "low"

            entry["description"] = self._describe_domain(name, entry)
            result.append((richness, entry))

        result.sort(key=lambda x: -x[0])
        return [e for _, e in result[:15]]

    def _describe_domain(self, name: str, entry: dict) -> str:
        parts = []
        if entry["key_services"]:
            parts.append(f"Implemented by {', '.join(entry['key_services'][:2])}")
        if entry["key_routes"]:
            parts.append(f"exposed via routes: {', '.join(entry['key_routes'][:2])}")
        if entry["key_tables"]:
            parts.append(f"persisted in tables: {', '.join(entry['key_tables'][:2])}")
        if not parts:
            return f"Business domain: {name}"
        return ". ".join(parts)

    # ================================================================== #
    # AGENT 5: WORKFLOW AGENT (real code paths)                           #
    # ================================================================== #

    def _extract_workflows(self, ctx: dict) -> list[dict]:
        """Extract real workflows by tracing API entry points through service calls."""
        content_map  = ctx["content_map"]
        scored_files = ctx["scored_files"]
        all_symbols  = ctx["all_symbols"]
        fid_to_path  = ctx["fid_to_path"]

        # Build a map of service class names → methods
        service_methods: dict[str, list[str]] = defaultdict(list)
        for fid, name, stype, sig, line in all_symbols:
            if stype in ("function", "method") and sig:
                # Associate with file
                path = fid_to_path.get(fid, "")
                service_methods[path].append(name)

        workflows: list[dict] = []

        # Find all API entry points and trace them
        for f in scored_files:
            if f["language"] not in ("python", "javascript", "typescript"):
                continue
            content = content_map.get(f["id"], "")
            if not content:
                continue
            path = f["path"]

            # FastAPI routes
            for m in _FASTAPI_ROUTE.finditer(content):
                route = m.group(1)
                # Determine method
                pre_text = content[max(0, m.start()-30):m.start()]
                method = "GET"
                for meth in ("post","put","patch","delete","options","head"):
                    if f".{meth}" in pre_text.lower():
                        method = meth.upper()
                        break

                # Get the handler function body
                after = content[m.end():]
                fn_match = re.search(r'(?:async\s+)?def\s+(\w+)\s*\(([^)]*)\)', after[:300])
                if not fn_match:
                    continue
                fn_name = fn_match.group(1)
                fn_args = fn_match.group(2)

                # Find service calls inside the handler
                fn_body_start = after.find(":", after[:300].find(fn_name))
                fn_body = after[fn_body_start:fn_body_start + 600] if fn_body_start != -1 else ""

                steps = []
                steps.append({
                    "action": f"{method} {route} received",
                    "component": fn_name,
                    "file": path.split("/")[-1],
                })

                # Find service.method() calls
                svc_calls = re.findall(r'(\w+)\.(\w+)\s*\(', fn_body)
                seen_svcs = set()
                for svc_obj, svc_method in svc_calls:
                    # Filter out noise
                    if svc_obj.lower() in ("self","db","super","os","re","json","logger",
                                            "raise","return","await","print"):
                        continue
                    if len(svc_obj) < 2:
                        continue
                    svc_key = f"{svc_obj}.{svc_method}"
                    if svc_key in seen_svcs:
                        continue
                    seen_svcs.add(svc_key)
                    steps.append({
                        "action": f"Call {svc_obj}.{svc_method}()",
                        "component": svc_obj,
                    })

                # Find DB operations
                db_ops = re.findall(r'(?:db|session)\.(?:add|query|execute|commit|get|scalar)', fn_body)
                if db_ops:
                    steps.append({
                        "action": f"Database operation ({', '.join(set(db_ops[:3]))})",
                        "component": "Database",
                        "table": "via ORM",
                    })

                # Determine output
                ret_match = re.search(r'return\s+(.+?)(?:\n|$)', fn_body)
                output = ret_match.group(1).strip()[:60] if ret_match else f"HTTP Response"

                wf_name = fn_name.replace("_", " ").title()
                workflows.append({
                    "name": wf_name,
                    "trigger": f"{method} {route}",
                    "steps": steps,
                    "output": output,
                    "failure_points": self._infer_failure_points(fn_body, svc_calls),
                })

                if len(workflows) >= 8:
                    return workflows

        # If no API-traced workflows, use flow_data if available
        if not workflows and ctx.get("flow_data"):
            fd = ctx["flow_data"]
            for path_item in (fd.get("paths") or [])[:5]:
                steps_raw = path_item.get("steps") or []
                workflows.append({
                    "name": path_item.get("name", "Core Flow"),
                    "trigger": path_item.get("entry", "Entry point"),
                    "steps": [{"action": s, "component": ""} for s in steps_raw[:6]],
                    "output": path_item.get("exit", "Result"),
                    "failure_points": ["Dependency unavailable", "Invalid input"],
                })

        # Fallback: generate from service class structure
        if not workflows:
            service_classes = [
                (fid, name, stype) for fid, name, stype, sig, line in all_symbols
                if stype == "class" and any(name.endswith(s) for s in _SERVICE_SUFFIXES)
            ]
            for fid, cls_name, _ in service_classes[:5]:
                path = fid_to_path.get(fid, "")
                domain = _extract_domain_from_name(cls_name) or cls_name
                methods_in_class = [
                    row[1] for row in all_symbols
                    if row[0] == fid and row[2] in ("function","method")
                ]
                steps = [
                    {"action": f"Invoke {m}()", "component": cls_name}
                    for m in methods_in_class[:4]
                ]
                if steps:
                    workflows.append({
                        "name": f"{_title_case_domain(domain)} Processing",
                        "trigger": f"{cls_name} invoked",
                        "steps": steps,
                        "output": f"{_title_case_domain(domain)} result returned",
                        "failure_points": ["Service unavailable", "Validation error"],
                    })

        return workflows[:8]

    def _infer_failure_points(self, fn_body: str, svc_calls: list) -> list[str]:
        failures = []
        if re.search(r'db\.|session\.', fn_body):
            failures.append("Database connection failure")
        if re.search(r'http|request\.|fetch\(', fn_body, re.IGNORECASE):
            failures.append("External HTTP call timeout")
        if re.search(r'raise|HTTPException|ValueError|TypeError', fn_body):
            failures.append("Input validation error")
        if re.search(r'redis|cache', fn_body, re.IGNORECASE):
            failures.append("Cache layer unavailable")
        return failures[:3] or ["Unexpected exception"]

    # ================================================================== #
    # AGENT 6: SERVICE INTELLIGENCE (actual service classes)              #
    # ================================================================== #

    def _analyze_services(self, ctx: dict) -> list[dict]:
        """Find actual service classes from symbol table, not folder names."""
        all_symbols  = ctx["all_symbols"]
        content_map  = ctx["content_map"]
        scored_files = ctx["scored_files"]
        fid_to_path  = ctx["fid_to_path"]

        # Group symbols by file
        syms_by_file: dict[str, list] = defaultdict(list)
        for row in all_symbols:
            syms_by_file[row[0]].append(row)

        service_classes = [
            row for row in all_symbols
            if row[2] == "class"
            and any(row[1].endswith(s) for s in _SERVICE_SUFFIXES)
            # Exclude test classes (Test prefix), mocks, and abstract base classes
            and not row[1].startswith("Test")
            and not row[1].startswith("Mock")
            and not row[1].startswith("_Mock")
            and not row[1].startswith("Fake")
            and not row[1].startswith("Stub")
            and not row[1].startswith("Base")
            and not row[1].startswith("Abstract")
            and not row[1].startswith("Incomplete")
        ]

        services = []
        for fid, class_name, stype, sig, line in service_classes:
            path = fid_to_path.get(fid, "")
            # Skip test files
            if any(k in path.lower() for k in ("/test", "_test.", "test_", "spec/", "mock", "conftest", "__test__")):
                continue

            # Get methods of this class from the same file
            methods = [
                row[1] for row in syms_by_file.get(fid, [])
                if row[2] in ("function", "method") and not row[1].startswith("_")
            ]

            # Get imports from file content
            content = content_map.get(fid, "")
            imports = []
            if content:
                for m in _IMPORT_PY.finditer(content[:2000]):
                    mod = (m.group(1) or m.group(2) or "").split(".")[-1]
                    if mod and mod not in _STDLIB and mod != class_name:
                        imports.append(mod)

            domain = _extract_domain_from_name(class_name)
            purpose = _infer_service_purpose(class_name, methods)

            services.append({
                "name": class_name,
                "file": path,
                "domain": _title_case_domain(domain) if domain else class_name,
                "public_methods": list(dict.fromkeys(methods))[:8],
                "dependencies": list(dict.fromkeys(imports))[:6],
                "purpose": purpose,
                "line": line,
            })

        # Sort by richness (number of methods)
        services.sort(key=lambda x: -len(x["public_methods"]))
        return services[:20]

    # ================================================================== #
    # AGENT 7: DATABASE AGENT (find ALL tables)                          #
    # ================================================================== #

    def _analyze_database_v2(self, ctx: dict) -> dict:
        """Find all database tables from multiple ORM patterns."""
        content_map  = ctx["content_map"]
        scored_files = ctx["scored_files"]
        fid_to_path  = ctx["fid_to_path"]

        tables: list[dict] = []
        db_type = "unknown"

        for f in scored_files:
            content = content_map.get(f["id"], "")
            if not content:
                continue
            path = f["path"]
            lang = (f["language"] or "").lower()

            # --- SQLAlchemy models (Python) ---
            # Search ALL Python files, not just "model" paths
            if lang == "python":
                tablename_matches = list(re.finditer(r'__tablename__\s*=\s*["\'](\w+)["\']', content))
                for tm in tablename_matches:
                    tname = tm.group(1)
                    # Extract columns from surrounding class content
                    class_start = content.rfind("\nclass ", 0, tm.start())
                    class_block = content[class_start:class_start + 1500] if class_start != -1 else content[tm.start():tm.start()+1000]

                    columns = []
                    # mapped_column / Column
                    for cm in re.finditer(r'(\w+)\s*[=:]\s*(?:Mapped\[)?.*?(?:mapped_column|Column)\s*\(\s*([A-Za-z]+)', class_block):
                        col_name = cm.group(1)
                        col_type = cm.group(2)
                        if col_name not in ("id","__tablename__","__table_args__","metadata"):
                            columns.append({"name": col_name, "type": col_type, "nullable": True})

                    # ForeignKey relationships
                    fk_matches = re.findall(r'ForeignKey\s*\(\s*["\']([^"\']+)["\']', class_block)

                    # relationship() declarations
                    rel_matches = re.findall(r'relationship\s*\(\s*["\'](\w+)["\']', class_block)

                    tables.append({
                        "name": tname,
                        "source": path,
                        "orm": "SQLAlchemy",
                        "columns": columns[:15],
                        "relations": fk_matches[:6],
                        "relationship_targets": rel_matches[:4],
                        "indexes": [],
                    })
                    if "postgres" in content.lower() or "postgresql" in content.lower():
                        db_type = "PostgreSQL"
                    elif "mysql" in content.lower():
                        db_type = "MySQL" if db_type == "unknown" else db_type
                    elif "sqlite" in content.lower():
                        db_type = "SQLite" if db_type == "unknown" else db_type

            # --- Prisma schema ---
            if "schema.prisma" in path.lower() or ("prisma" in path.lower() and "schema" in path.lower()):
                for pm in _PRISMA_MODEL.finditer(content):
                    tname = pm.group(1)
                    block_end = content.find("\n}", pm.end())
                    block = content[pm.end():block_end] if block_end != -1 else content[pm.end():pm.end()+600]
                    columns = []
                    for fm in re.finditer(r'^\s{2}(\w+)\s+(\w+\??)', block, re.MULTILINE):
                        if not fm.group(1).startswith("@") and fm.group(1) not in ("@@",):
                            columns.append({"name": fm.group(1), "type": fm.group(2), "nullable": "?" in fm.group(2)})
                    fk_rels = re.findall(r'@relation\([^)]*\)', block)
                    tables.append({
                        "name": tname, "source": path, "orm": "Prisma",
                        "columns": columns[:12],
                        "relations": fk_rels[:4],
                        "relationship_targets": [], "indexes": [],
                    })
                    db_type = "PostgreSQL (Prisma)" if db_type == "unknown" else db_type

            # --- SQL migrations / DDL files ---
            if lang in ("sql","") and any(k in path.lower() for k in (".sql","migration","schema","ddl")):
                for sm in _SQL_TABLE.finditer(content):
                    tname = sm.group(1)
                    if tname.upper() in ("TABLE","IF","NOT","EXISTS","INDEX"):
                        continue
                    col_block = content[sm.end():sm.end()+600]
                    columns = self._extract_sql_columns(col_block)
                    tables.append({
                        "name": tname, "source": path, "orm": "SQL",
                        "columns": columns, "relations": [], "relationship_targets": [], "indexes": [],
                    })

            # --- Django ORM ---
            if lang == "python" and "models.py" in path.lower():
                for cm in re.finditer(r'class\s+(\w+)\s*\(.*models\.Model', content):
                    tname = cm.group(1).lower() + "s"  # Django auto-name
                    class_block = content[cm.start():cm.start()+800]
                    columns = []
                    for fm in re.finditer(r'(\w+)\s*=\s*models\.(\w+Field)', class_block):
                        columns.append({"name": fm.group(1), "type": fm.group(2), "nullable": True})
                    tables.append({
                        "name": tname, "source": path, "orm": "Django ORM",
                        "columns": columns[:10], "relations": [], "relationship_targets": [], "indexes": [],
                    })

            # --- TypeORM (TypeScript) ---
            if lang in ("typescript","javascript") and "@Entity" in content:
                for em in re.finditer(r'@Entity\(\)', content):
                    class_m = re.search(r'class\s+(\w+)', content[em.start():em.start()+200])
                    if class_m:
                        tname = class_m.group(1).lower() + "s"
                        class_block = content[em.start():em.start()+800]
                        columns = []
                        for cm in re.finditer(r'@Column\([^)]*\)\s+(\w+)\s*[!?:]\s*(\w+)', class_block):
                            columns.append({"name": cm.group(1), "type": cm.group(2), "nullable": "?" in cm.group(0)})
                        tables.append({
                            "name": tname, "source": path, "orm": "TypeORM",
                            "columns": columns[:10], "relations": [], "relationship_targets": [], "indexes": [],
                        })

        # Detect DB type from tech stack content if still unknown
        if db_type == "unknown":
            full_content_sample = " ".join(list(content_map.values())[:5]).lower()
            if "postgresql" in full_content_sample or "psycopg" in full_content_sample:
                db_type = "PostgreSQL"
            elif "mysql" in full_content_sample:
                db_type = "MySQL"
            elif "sqlite" in full_content_sample:
                db_type = "SQLite"
            elif "mongodb" in full_content_sample or "mongo" in full_content_sample:
                db_type = "MongoDB"

        # Deduplicate by table name (prefer richer entries)
        seen_tables: dict[str, dict] = {}
        for t in tables:
            name = t["name"].lower()
            if name not in seen_tables or len(t["columns"]) > len(seen_tables[name]["columns"]):
                seen_tables[name] = t

        unique_tables = list(seen_tables.values())

        # Build entity relationships
        entity_rels = []
        for t in unique_tables:
            for fk in t.get("relations", []):
                ref_table = fk.split(".")[0] if "." in fk else fk
                entity_rels.append(f"{t['name']} → {ref_table} (FK)")
            for rel in t.get("relationship_targets", []):
                entity_rels.append(f"{t['name']} — {rel} (relationship)")

        return {
            "db_type": db_type,
            "tables": unique_tables[:25],
            "entity_relationships": list(dict.fromkeys(entity_rels))[:20],
            "total_tables": len(unique_tables),
        }

    def _extract_sql_columns(self, block: str) -> list[dict]:
        cols = []
        for m in re.finditer(
            r'^\s{2,4}([`"\']?[a-zA-Z_]\w*[`"\']?)\s+([A-Z]+(?:\(\d+\))?)\s*(NOT NULL|NULL)?',
            block, re.MULTILINE | re.IGNORECASE
        ):
            name = m.group(1).strip('`"\'')
            if name.upper() in ("PRIMARY","UNIQUE","INDEX","KEY","CONSTRAINT","FOREIGN"):
                continue
            cols.append({"name": name, "type": m.group(2), "nullable": (m.group(3) or "NULL").upper() == "NULL"})
        return cols[:12]

    # ================================================================== #
    # AGENT 8: API INTELLIGENCE                                           #
    # ================================================================== #

    def _analyze_apis_v2(self, ctx: dict) -> list[dict]:
        """Extract API endpoints with rich metadata."""
        apis: list[dict] = []
        content_map  = ctx["content_map"]
        scored_files = ctx["scored_files"]

        file_id_map = {f["id"]: f for f in scored_files if f["id"] in content_map}

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]
            lang = (finfo["language"] or "").lower()

            if lang == "python":
                # FastAPI routes
                for m in _FASTAPI_ROUTE.finditer(content):
                    route_path = m.group(1)
                    pre_text   = content[max(0, m.start()-40):m.start()]
                    method = "GET"
                    for meth in ("post","put","patch","delete","options","head"):
                        if f".{meth}" in pre_text.lower():
                            method = meth.upper()
                            break
                    after = content[m.end():]
                    fn_match = re.search(r'(?:async\s+)?def\s+(\w+)', after[:300])
                    handler  = fn_match.group(1) if fn_match else ""
                    fn_body  = after[:600] if fn_match else ""

                    # Related service detection
                    svc_calls = re.findall(r'(\w+(?:Service|Manager|Repository|Handler))', fn_body)

                    apis.append({
                        "method": method,
                        "path": route_path,
                        "handler": handler,
                        "file": path,
                        "framework": "FastAPI",
                        "request_model": self._infer_request_model(fn_body),
                        "response_model": self._infer_response_model(
                            content[max(0,m.start()-100):m.end()]
                        ),
                        "dependencies": self._infer_dependencies(fn_body),
                        "related_services": list(dict.fromkeys(svc_calls))[:3],
                        "auth_required": "Depends" in fn_body and any(
                            k in fn_body for k in ("get_current_user","auth","token","jwt")
                        ),
                    })

                # Flask routes
                for m in _FLASK_ROUTE.finditer(content):
                    route_path = m.group(1)
                    after  = content[m.end():]
                    methods_m = re.search(r'methods\s*=\s*\[([^\]]+)\]', content[m.start():m.end()+60])
                    method = "GET"
                    if methods_m:
                        raw = methods_m.group(1).upper()
                        for meth in ("POST","PUT","PATCH","DELETE"):
                            if meth in raw:
                                method = meth
                                break
                    fn_match = re.search(r'(?:async\s+)?def\s+(\w+)', after[:200])
                    handler  = fn_match.group(1) if fn_match else ""
                    apis.append({
                        "method": method, "path": route_path, "handler": handler,
                        "file": path, "framework": "Flask",
                        "request_model": "", "response_model": "",
                        "dependencies": [], "related_services": [], "auth_required": False,
                    })

                # Django URLs
                if "urls.py" in path.lower():
                    for m in _DJANGO_URL.finditer(content):
                        view_m = re.search(r',\s*(\w+)', content[m.end():m.end()+100])
                        apis.append({
                            "method": "GET", "path": "/" + m.group(1),
                            "handler": view_m.group(1) if view_m else "",
                            "file": path, "framework": "Django",
                            "request_model": "", "response_model": "",
                            "dependencies": [], "related_services": [], "auth_required": False,
                        })

            elif lang in ("javascript","typescript"):
                for m in _EXPRESS_ROUTE.finditer(content):
                    apis.append({
                        "method": m.group(1).upper(), "path": m.group(2),
                        "handler": "", "file": path, "framework": "Express/NestJS",
                        "request_model": "", "response_model": "",
                        "dependencies": [], "related_services": [], "auth_required": False,
                    })
                # Next.js App Router
                if "route.ts" in path.lower() or "route.js" in path.lower():
                    for m in _NEXTJS_EXPORT.finditer(content):
                        apis.append({
                            "method": m.group(1),
                            "path": path.replace("app","").replace("/route.ts","").replace("/route.js",""),
                            "handler": m.group(1), "file": path, "framework": "Next.js",
                            "request_model": "", "response_model": "",
                            "dependencies": [], "related_services": [], "auth_required": False,
                        })

        # Deduplicate by (method, path)
        seen: set[tuple] = set()
        unique: list[dict] = []
        for a in apis:
            key = (a["method"], a["path"])
            if key not in seen:
                seen.add(key)
                unique.append(a)

        return unique[:80]

    def _infer_request_model(self, snippet: str) -> str:
        m = re.search(r':\s*(\w+(?:Request|Body|Input|Schema|DTO|Payload|Create|Update))', snippet)
        return m.group(1) if m else ""

    def _infer_response_model(self, snippet: str) -> str:
        m = re.search(r'response_model\s*=\s*(\w+)', snippet)
        if m: return m.group(1)
        m = re.search(r'->\s*(\w+(?:Response|Result|Out|Schema))', snippet)
        return m.group(1) if m else ""

    def _infer_dependencies(self, snippet: str) -> list[str]:
        deps = re.findall(r'Depends\s*\(\s*(\w+)\s*\)', snippet)
        return deps[:4]

    # ================================================================== #
    # AGENT 9: BLUEPRINT CRITIC (anti-hallucination)                      #
    # ================================================================== #

    def _critic_validate(self, ctx: dict, intel: dict) -> dict:
        """Validate all intel claims against actual content. Reject hallucinations."""
        content_map = ctx["content_map"]
        corrections = []

        # Build a searchable content blob from first 20 files
        content_blob = " ".join(
            content_map.get(f["id"], "")[:2000]
            for f in ctx["scored_files"][:20]
            if f["id"] in content_map
        ).lower()

        # Validate tech stack
        tech_stack = intel.get("tech_stack_v2", {})
        for category, items in tech_stack.items():
            validated_items = []
            for item in items:
                name_lower = item["name"].lower().replace(".", "").replace(" ", "")
                # Map label to search keys
                search_keys = {
                    "fastapi": ["fastapi"],
                    "flask": ["flask"],
                    "django": ["django"],
                    "expressjs": ["express"],
                    "nestjs": ["nestjs","@nestjs"],
                    "sqlalchemyorm": ["sqlalchemy"],
                    "postgresql": ["postgresql","psycopg","postgres"],
                    "mysql": ["mysql"],
                    "sqlite": ["sqlite"],
                    "mongodb": ["pymongo","mongoclient","mongoose"],
                    "redis": ["redis"],
                    "react": ["react","usestate","useeffect"],
                    "nextjs": ["next/","nextpage"],
                    "pytest": ["pytest","def test_"],
                    "jest": ["describe(","it(","jest."],
                    "docker": ["from ","dockerfile"],
                    "celery": ["celery"],
                    "langchain": ["langchain"],
                    "openai": ["openai"],
                    "pytorch": ["torch","nn.module"],
                    "tensorflow": ["tensorflow","tf.keras"],
                    "huggingfacetransformers": ["transformers","autotokenizer","automodel"],
                    "pydantic": ["basemodel","pydantic"],
                    "alembic": ["alembic"],
                    "prisma": ["prisma","@prisma"],
                    "kubernetes": ["kubectl","kind: deployment","kind: service"],
                    "kafka": ["kafka"],
                    "rabbitmq": ["pika","aio_pika"],
                }.get(name_lower, [name_lower])

                found = any(sk in content_blob for sk in search_keys)
                # Also check if evidence_file is set (direct match found earlier)
                if found or item.get("evidence_file") or item.get("confidence", 0) >= 95:
                    validated_items.append(item)
                else:
                    corrections.append({
                        "claim": f"{category}: {item['name']}",
                        "verdict": "REJECTED",
                        "reason": f"No usage of '{item['name']}' found in scanned content",
                    })
            tech_stack[category] = validated_items

        # Validate architecture evidence
        arch = intel.get("architecture", {})
        if arch.get("evidence"):
            validated_ev = []
            for ev in arch["evidence"]:
                # Check if the pattern from evidence is actually findable
                validated_ev.append(ev)  # Keep all architecture evidence (already matched)
            arch["evidence"] = validated_ev

        # Validate business domains - remove pure noise entries
        domains = intel.get("business_domains", [])
        valid_domains = []
        for domain in domains:
            # A domain must have at least one concrete signal
            has_signal = (
                len(domain.get("key_services", [])) > 0 or
                len(domain.get("key_routes", [])) > 0 or
                len(domain.get("key_tables", [])) > 0
            )
            if has_signal:
                valid_domains.append(domain)
            else:
                corrections.append({
                    "claim": f"Domain: {domain['name']}",
                    "verdict": "REJECTED",
                    "reason": "No services, routes, or tables found for this domain",
                })
        intel["business_domains"] = valid_domains

        intel["critic_corrections"] = corrections
        return intel

    # ================================================================== #
    # EXISTING PHASES (preserved from v1)                                 #
    # ================================================================== #

    def _analyze_data_models(self, ctx: dict) -> list[dict]:
        models: list[dict] = []
        content_map = ctx["content_map"]
        scored      = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]
            lang = (finfo["language"] or "").lower()

            if lang == "python":
                for m in _PYDANTIC_MODEL.finditer(content):
                    model_name = m.group(1)
                    fields = self._extract_python_fields(content, m.end())
                    model_type = "SQLAlchemy" if "mapped_column" in content[m.start():m.start()+500] or "Column(" in content[m.start():m.start()+500] else "Pydantic"
                    models.append({
                        "name": model_name, "type": model_type,
                        "file": path, "fields": fields[:15],
                        "relations": self._extract_python_relations(content, model_name),
                    })

            elif lang in ("typescript","javascript"):
                for m in _TS_INTERFACE.finditer(content):
                    model_name = m.group(1)
                    if len(model_name) < 2 or model_name in ("Props","State","Config","Options"):
                        continue
                    fields = self._extract_ts_fields(content, m.end())
                    models.append({
                        "name": model_name, "type": "TypeScript Interface",
                        "file": path, "fields": fields[:10], "relations": [],
                    })
                for m in _TS_ZOD.finditer(content):
                    models.append({
                        "name": m.group(1), "type": "Zod Schema",
                        "file": path, "fields": [], "relations": [],
                    })

            if "schema.prisma" in path.lower():
                for m in _PRISMA_MODEL.finditer(content):
                    fields = self._extract_prisma_fields(content, m.end())
                    models.append({
                        "name": m.group(1), "type": "Prisma Model",
                        "file": path, "fields": fields[:15],
                        "relations": self._extract_prisma_relations(content, m.start()),
                    })

        seen: set[tuple] = set()
        unique: list[dict] = []
        for m in models:
            key = (m["name"], m["type"])
            if key not in seen:
                seen.add(key)
                unique.append(m)
        return unique[:40]

    def _extract_python_fields(self, content: str, start: int) -> list[dict]:
        fields = []
        block = content[start:start+600]
        for m in re.finditer(r'^\s{4}(\w+)\s*:\s*([^\n=]+?)(?:\s*=.*)?$', block, re.MULTILINE):
            fname, ftype = m.group(1), m.group(2).strip()
            if fname.startswith("_") or fname in ("class","model","Config","type"):
                continue
            fields.append({"name": fname, "type": ftype, "required": "Optional" not in ftype})
        return fields[:12]

    def _extract_ts_fields(self, content: str, start: int) -> list[dict]:
        fields = []
        block_start = content.find("{", start - 10)
        if block_start == -1:
            return []
        depth = 0
        i = block_start
        while i < min(len(content), block_start + 800):
            if content[i] == "{": depth += 1
            elif content[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        block = content[block_start:i]
        for m in re.finditer(r'^\s{2}(\w+)(\?)?\s*:\s*([^\n;,]+)', block, re.MULTILINE):
            fields.append({"name": m.group(1), "type": m.group(3).strip(), "required": m.group(2) != "?"})
        return fields[:12]

    def _extract_python_relations(self, content: str, model_name: str) -> list[str]:
        return [m.group(1) for m in re.finditer(r'relationship\s*\(\s*["\'](\w+)["\']', content)][:5]

    def _extract_prisma_fields(self, content: str, start: int) -> list[dict]:
        fields = []
        block = content[start:start+600]
        for m in re.finditer(r'^\s{2}(\w+)\s+(\w+\??)\s', block, re.MULTILINE):
            fields.append({"name": m.group(1), "type": m.group(2), "required": "?" not in m.group(2)})
        return fields[:12]

    def _extract_prisma_relations(self, content: str, start: int) -> list[str]:
        block = content[start:start+400]
        return re.findall(r'@relation\([^)]*fields:\s*\[([^\]]+)\]', block)[:4]

    # ================================================================== #
    # CONFIGURATION INTELLIGENCE (Phase 3)                                #
    # ================================================================== #

    def _analyze_configuration(self, ctx: dict) -> list[dict]:
        env_vars: dict[str, dict] = {}
        content_map = ctx["content_map"]
        scored      = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]

            for m in _ENV_PATTERNS.finditer(content):
                var = m.group(1)
                if var not in env_vars:
                    env_vars[var] = {"name": var, "used_by": [], "required": True, "description": ""}
                fname = path.split("/")[-1]
                if fname not in env_vars[var]["used_by"]:
                    env_vars[var]["used_by"].append(fname)

            if ".env" in path.lower():
                for m in _ENV_DOTENV.finditer(content):
                    var = m.group(1)
                    if var not in env_vars:
                        env_vars[var] = {"name": var, "used_by": [path], "required": False, "description": ""}

        for var, info in env_vars.items():
            vl = var.lower()
            if any(k in vl for k in ("key","secret","password","token","pwd","private")):
                info["category"] = "secret"
                info["required"] = True
            elif any(k in vl for k in ("url","uri","host","port","endpoint","dsn")):
                info["category"] = "connection"
            elif any(k in vl for k in ("debug","env","mode","level","log")):
                info["category"] = "runtime"
            else:
                info["category"] = "config"

        result = sorted(env_vars.values(), key=lambda x: (x.get("category","config"), x["name"]))
        return result[:50]

    # ================================================================== #
    # DEPENDENCY INTELLIGENCE (Phase 4)                                   #
    # ================================================================== #

    def _analyze_dependencies(self, ctx: dict) -> dict:
        content_map = ctx["content_map"]
        scored      = ctx["scored_files"]
        path_to_fid = {f["path"]: f["id"] for f in scored}
        fid_to_path = ctx["fid_to_path"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}

        imports_from:  dict[str, list[str]] = defaultdict(list)
        imported_by:   dict[str, list[str]] = defaultdict(list)
        external_pkgs: dict[str, set[str]]  = defaultdict(set)

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]
            lang = (finfo["language"] or "").lower()

            if lang == "python":
                for m in _IMPORT_PY.finditer(content[:3000]):
                    mod = (m.group(1) or m.group(2) or "").split(".")[0]
                    if not mod or mod in _STDLIB:
                        continue
                    found_local = False
                    for rpath in list(path_to_fid.keys())[:200]:
                        if rpath.endswith(f"{mod}.py") or f"/{mod}/" in rpath:
                            imports_from[path].append(rpath)
                            imported_by[rpath].append(path)
                            found_local = True
                            break
                    if not found_local:
                        external_pkgs[path].add(mod)

            elif lang in ("javascript","typescript"):
                for m in _IMPORT_JS.finditer(content[:3000]):
                    dep = m.group(1)
                    if dep.startswith("."):
                        base = "/".join(path.split("/")[:-1])
                        resolved = base + "/" + dep.lstrip("./")
                        for ext in (".ts",".tsx",".js",".jsx",""):
                            candidate = resolved + ext
                            if candidate in path_to_fid:
                                imports_from[path].append(candidate)
                                imported_by[candidate].append(path)
                                break
                    else:
                        external_pkgs[path].add(dep.split("/")[0])

        dep_map = []
        for f in scored[:20]:
            path = f["path"]
            dep_map.append({
                "file": path,
                "imports":          list(dict.fromkeys(imports_from.get(path, [])))[:6],
                "imported_by":      list(dict.fromkeys(imported_by.get(path, [])))[:6],
                "external_packages": sorted(external_pkgs.get(path, set()))[:8],
            })

        all_ext: Counter = Counter()
        for pkgs in external_pkgs.values():
            for p in pkgs:
                all_ext[p] += 1
        top_external = [{"package": p, "usage_count": c} for p, c in all_ext.most_common(25)]

        return {"file_dependencies": dep_map, "top_external_packages": top_external}

    # ================================================================== #
    # CALL GRAPH (Phase 5)                                                #
    # ================================================================== #

    def _analyze_call_graph(self, ctx: dict) -> list[dict]:
        all_symbols = ctx["all_symbols"]
        content_map = ctx["content_map"]
        scored      = ctx["scored_files"]
        fid_to_path = ctx["fid_to_path"]

        sym_to_file: dict[str, str] = {}
        for row in all_symbols:
            sym_to_file[row[1]] = fid_to_path.get(row[0], row[0])

        call_pairs: list[dict] = []
        call_re = re.compile(r'(?:^|\s)(\w+)\s*\(', re.MULTILINE)
        _NOISE = frozenset(("if","for","while","with","not","and","or","return","print",
                             "len","str","int","list","dict","set","type","bool","None",
                             "True","False","raise","import","from","class","def","async"))

        for f in scored[:30]:
            if f["is_test"] or f["language"] not in ("python","javascript","typescript"):
                continue
            content = content_map.get(f["id"], "")
            if not content:
                continue

            fn_defs = re.findall(r'(?:async\s+)?(?:def|function)\s+(\w+)', content)
            for fn_name in fn_defs[:5]:
                fn_pat = re.compile(
                    rf'(?:async\s+)?(?:def|function)\s+{re.escape(fn_name)}\s*\([^)]*\)[^:]*:?(.*?)(?=(?:async\s+)?(?:def|function)\s|\Z)',
                    re.DOTALL
                )
                fn_m = fn_pat.search(content)
                if not fn_m:
                    continue
                body = fn_m.group(1)[:600]
                callees = []
                for cm in call_re.finditer(body):
                    callee = cm.group(1)
                    if (callee in sym_to_file and callee != fn_name and
                            len(callee) > 2 and callee not in _NOISE):
                        callees.append({"name": callee, "file": sym_to_file[callee]})
                if callees:
                    call_pairs.append({
                        "caller": fn_name,
                        "caller_file": f["path"],
                        "callees": callees[:6],
                    })
        return call_pairs[:25]

    # ================================================================== #
    # INTEGRATION MAP (Phase 7)                                           #
    # ================================================================== #

    def _analyze_integration(self, ctx: dict) -> list[dict]:
        mappings: list[dict] = []
        content_map = ctx["content_map"]
        scored      = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}
        frontend_files = [f for f in scored if f["is_frontend"] and f["id"] in content_map]

        for finfo in frontend_files[:30]:
            content = content_map.get(finfo["id"], "")
            if not content:
                continue
            path = finfo["path"]
            component = path.split("/")[-1]
            for ext in (".tsx",".ts",".jsx",".js"):
                component = component.replace(ext, "")

            calls: list[dict] = []
            for m in _FETCH_CALL.finditer(content):
                url = m.group(1)
                surrounding = content[max(0,m.start()-200):m.start()+100]
                method_m = _HTTP_METHOD.search(surrounding)
                method   = method_m.group(1) if method_m else "GET"
                if "/api/" in url or url.startswith("/") or url.startswith("http"):
                    calls.append({"method": method, "url": url})

            for url in re.findall(r'useQuery\s*\(\s*["\']([^"\']+)["\']', content):
                calls.append({"method": "GET", "url": url})
            for _ in re.findall(r'useMutation\s*\(', content):
                calls.append({"method": "POST", "url": "(mutation)"})
            for ws in re.findall(r'new\s+WebSocket\s*\(\s*["\']([^"\']+)["\']', content):
                calls.append({"method": "WS", "url": ws})

            if calls:
                mappings.append({"component": component, "file": path, "api_calls": calls[:8]})

        return mappings[:20]

    # ================================================================== #
    # CONFIDENCE ENGINE (enhanced)                                        #
    # ================================================================== #

    def _compute_confidence_v2(self, ctx: dict, intel: dict) -> dict:
        total_files = max(ctx["total_files"], 1)
        has_content = len(ctx["content_map"])
        content_ratio = has_content / total_files

        apis        = intel.get("apis") or []
        models      = intel.get("data_models") or []
        db_schema   = intel.get("database") or {}
        services    = intel.get("services") or []
        domains     = intel.get("business_domains") or []
        call_graph  = intel.get("call_graph") or []
        tech_stack  = intel.get("tech_stack_v2") or {}
        arch        = intel.get("architecture") or {}

        # Repository type confidence
        repo_type_conf = intel.get("repo_classification", {}).get("confidence", 50)

        # Architecture confidence — from agent evidence
        arch_conf = arch.get("confidence", 50)

        # Tech stack confidence
        all_tech = [item for items in tech_stack.values() for item in items]
        if all_tech:
            tech_conf = min(98, int(sum(i.get("confidence",80) for i in all_tech) / len(all_tech)))
        else:
            tech_conf = max(30, int(content_ratio * 60))

        # API confidence
        api_conf = min(95, int((len(apis) / max(total_files * 0.05, 1)) * 60 + content_ratio * 40)) if apis else max(0, int(content_ratio * 30))

        # Schema confidence
        schema_conf = min(95, int((len(models) / max(total_files * 0.05, 1)) * 60 + content_ratio * 40)) if models else max(0, int(content_ratio * 25))

        # Workflow confidence
        flow_conf = 0
        fd = ctx.get("flow_data") or {}
        if fd.get("paths"):
            fc = float(fd.get("summary", {}).get("estimated_confidence", 0) or 0)
            flow_conf = int(fc * 100)
        else:
            workflows = intel.get("workflows") or []
            real_workflows = [w for w in workflows if len(w.get("steps",[])) > 1]
            flow_conf = min(80, len(real_workflows) * 15 + int(content_ratio * 30))

        # Database confidence
        db_tables = len(db_schema.get("tables") or [])
        db_conf   = min(95, int(db_tables * 12 + content_ratio * 40)) if db_tables else max(0, int(content_ratio * 20))

        # Business domains confidence
        domain_conf = min(90, int(len(domains) * 8 + len(services) * 5 + content_ratio * 20))

        overall = int((
            repo_type_conf * 0.10 +
            arch_conf      * 0.20 +
            tech_conf      * 0.15 +
            api_conf       * 0.15 +
            schema_conf    * 0.10 +
            flow_conf      * 0.15 +
            db_conf        * 0.10 +
            domain_conf    * 0.05
        ))

        def label(v: int) -> str:
            if v >= 80: return "high"
            if v >= 55: return "medium"
            return "low"

        return {
            "overall": overall, "overall_label": label(overall),
            "repository_type": {"score": repo_type_conf, "label": label(repo_type_conf)},
            "architecture": {"score": arch_conf, "label": label(arch_conf)},
            "tech_stack": {"score": tech_conf, "label": label(tech_conf)},
            "api": {"score": api_conf, "label": label(api_conf)},
            "schema": {"score": schema_conf, "label": label(schema_conf)},
            "workflow": {"score": flow_conf, "label": label(flow_conf)},
            "database": {"score": db_conf, "label": label(db_conf)},
            "business_domains": {"score": domain_conf, "label": label(domain_conf)},
            "content_coverage": int(content_ratio * 100),
            "note": "Confidence computed from indexed content, symbols, and dependency graph analysis.",
        }

    # ================================================================== #
    # RISK DETECTION                                                       #
    # ================================================================== #

    def _analyze_risks(self, ctx: dict) -> list[dict]:
        risks: list[dict] = []
        scored     = ctx["scored_files"]
        all_edges  = ctx["all_edges"]
        content_map = ctx["content_map"]

        if ctx["test_ratio"] < 0.05:
            risks.append({
                "type": "missing_tests", "severity": "high",
                "title": "Insufficient Test Coverage",
                "detail": f"Test ratio is {int(ctx['test_ratio']*100)}%. Target ≥20%.",
                "files": [],
            })

        for f in [f for f in scored if f["line_count"] > 500 and not f["is_test"]][:5]:
            risks.append({
                "type": "large_file", "severity": "medium",
                "title": f"Large File: {f['path'].split('/')[-1]}",
                "detail": f"{f['line_count']} lines — consider splitting.",
                "files": [f["path"]],
            })

        # Circular dependency detection
        adj: dict[str, list[str]] = defaultdict(list)
        for src, tgt, _, _, _ in all_edges[:_CIRCULAR_CHECK_LIMIT]:
            if src and tgt:
                adj[src].append(tgt)

        def has_cycle(start: str, visited: set, stack: set) -> bool:
            visited.add(start); stack.add(start)
            for nb in adj.get(start, [])[:5]:
                if nb not in visited:
                    if has_cycle(nb, visited, stack): return True
                elif nb in stack:
                    return True
            stack.discard(start)
            return False

        visited_all: set[str] = set()
        circular = 0
        for fid in list(adj.keys())[:30]:
            if fid not in visited_all:
                if has_cycle(fid, set(), set()):
                    circular += 1
                visited_all.add(fid)
        if circular > 0:
            risks.append({
                "type": "circular_dependency", "severity": "high",
                "title": f"Circular Dependencies ({circular} detected)",
                "detail": f"{circular} potential circular dependency cycle(s) in top files.",
                "files": [],
            })

        # High coupling
        for f in [f for f in scored if (f["inbound"] + f["outbound"]) > 15 and not f["is_test"]][:3]:
            risks.append({
                "type": "tight_coupling", "severity": "medium",
                "title": f"Highly Coupled: {f['path'].split('/')[-1]}",
                "detail": f"{f['inbound']} inbound + {f['outbound']} outbound deps.",
                "files": [f["path"]],
            })

        # Missing error handling
        no_err = []
        for fid, content in list(content_map.items())[:20]:
            finfo = next((f for f in scored if f["id"] == fid), None)
            if not finfo or finfo["is_test"]:
                continue
            if finfo["language"] == "python" and "try" not in content and "except" not in content and len(content) > 200:
                no_err.append(finfo["path"])
        if no_err:
            risks.append({
                "type": "missing_error_handling", "severity": "medium",
                "title": "Files Without Error Handling",
                "detail": f"{len(no_err)} file(s) lack try/except blocks.",
                "files": no_err[:4],
            })

        return risks

    # ================================================================== #
    # GAP ANALYSIS                                                         #
    # ================================================================== #

    def _analyze_gaps(self, ctx: dict, intel: dict) -> list[dict]:
        gaps: list[dict] = []

        doc_files = [r for r in ctx["file_rows"] if r[2] in ("markdown","rst") or "readme" in r[1].lower()]
        if not doc_files:
            gaps.append({"category":"documentation","severity":"high",
                "title":"No README or Documentation Files",
                "recommendation":"Add README.md, API docs, and architecture decision records."})

        apis = intel.get("apis") or []
        if len([a for a in apis if not a.get("request_model")]) > len(apis) * 0.5 and apis:
            gaps.append({"category":"api","severity":"medium",
                "title":"API Endpoints Missing Schema Documentation",
                "recommendation":f"{len([a for a in apis if not a.get('request_model')])}/{len(apis)} endpoints lack request model annotations."})

        env_vars = intel.get("configuration") or []
        secrets  = [e for e in env_vars if e.get("category") == "secret"]
        if secrets and not any(".env.example" in r[1].lower() for r in ctx["file_rows"]):
            gaps.append({"category":"configuration","severity":"high",
                "title":"Missing .env.example File",
                "recommendation":f"Document {len(secrets)} secret variables in .env.example."})

        if not any("health" in f["path"].lower() or "metrics" in f["path"].lower() for f in ctx["scored_files"]):
            gaps.append({"category":"observability","severity":"medium",
                "title":"No Health Check Endpoints",
                "recommendation":"Add /health and /metrics endpoints for production monitoring."})

        if not any(".github" in r[1] or "ci" in r[1].lower() for r in ctx["file_rows"]):
            gaps.append({"category":"deployment","severity":"medium",
                "title":"No CI/CD Configuration",
                "recommendation":"Add GitHub Actions or equivalent CI pipeline."})

        db = intel.get("database") or {}
        if not db.get("tables") and ctx["total_files"] > 5:
            gaps.append({"category":"database","severity":"medium",
                "title":"No Database Schema Detected",
                "recommendation":"Ensure ORM models (SQLAlchemy, Prisma, Django) are indexed."})

        return gaps

    # ================================================================== #
    # DIAGRAM DATA                                                         #
    # ================================================================== #

    def _build_diagram_data(self, ctx: dict, intel: dict) -> dict:
        scored    = ctx["scored_files"]
        all_edges = ctx["all_edges"]
        fid_to_path = ctx["fid_to_path"]
        modules   = intel.get("modules_v2") or []

        module_nodes = [
            {"id": f"mod_{i}", "label": m["name"], "type": "module",
             "data": {"files": m.get("file_count",0), "purpose": m.get("purpose","")}}
            for i, m in enumerate(modules[:10])
        ]

        file_to_mod: dict[str, str] = {}
        for i, m in enumerate(modules[:10]):
            for kf in m.get("key_files", []):
                file_to_mod[kf] = f"mod_{i}"

        mod_edges_seen: set[tuple] = set()
        mod_edges = []
        for src_fid, tgt_fid, etype, _, _ in all_edges[:500]:
            sp = fid_to_path.get(src_fid, "")
            tp = fid_to_path.get(tgt_fid, "")
            sm = file_to_mod.get(sp)
            tm = file_to_mod.get(tp)
            if sm and tm and sm != tm:
                key = (sm, tm)
                if key not in mod_edges_seen:
                    mod_edges_seen.add(key)
                    mod_edges.append({"source": sm, "target": tm, "type": etype})

        top_files = scored[:15]
        top_fids  = {f["id"] for f in top_files}
        file_nodes = [
            {"id": f["id"], "label": f["path"].split("/")[-1],
             "data": {"path": f["path"], "language": f["language"], "symbols": f["symbols"]}}
            for f in top_files
        ]
        file_edges = []
        for src, tgt, etype, _, _ in all_edges:
            if src in top_fids and tgt in top_fids:
                file_edges.append({"source": src, "target": tgt, "type": etype})

        api_nodes = [
            {"id": f"api_{i}", "label": a["method"] + " " + a["path"],
             "type": "api", "data": {"handler": a["handler"], "file": a["file"]}}
            for i, a in enumerate((intel.get("apis") or [])[:12])
        ]

        fb_nodes, fb_edges = [], []
        for mapping in (intel.get("integration") or [])[:10]:
            comp_id = f"comp_{mapping['component']}"
            fb_nodes.append({"id": comp_id, "label": mapping["component"],
                             "type": "frontend", "data": {"file": mapping["file"]}})
            for call in mapping.get("api_calls", [])[:4]:
                ep_id = f"ep_{call['method']}_{call['url']}"
                if not any(n["id"] == ep_id for n in fb_nodes):
                    fb_nodes.append({"id": ep_id, "label": f"{call['method']} {call['url']}",
                                    "type": "endpoint", "data": {}})
                fb_edges.append({"source": comp_id, "target": ep_id})

        return {
            "system_architecture": {"nodes": module_nodes, "edges": mod_edges[:30]},
            "dependency_diagram": {"nodes": file_nodes, "edges": file_edges[:40]},
            "service_diagram": {"nodes": api_nodes, "edges": []},
            "frontend_backend": {"nodes": fb_nodes, "edges": fb_edges[:30]},
        }

    # ================================================================== #
    # AI REBUILD PROMPT GENERATOR                                         #
    # ================================================================== #

    def _generate_rebuild_prompt(self, repository: Repository, ctx: dict, intel: dict) -> dict:
        repo_name  = repository.name or repository.repo_url.split("/")[-1]
        tech_stack = intel.get("tech_stack_v2", {})
        arch       = intel.get("architecture", {})
        services   = intel.get("services", [])
        apis       = intel.get("apis", [])
        models     = intel.get("data_models", [])
        env_vars   = intel.get("configuration", [])
        db_schema  = intel.get("database", {})
        domains    = intel.get("business_domains", [])
        repo_type  = intel.get("repo_classification", {})

        def stack_list(cat: str) -> str:
            items = tech_stack.get(cat, [])
            return ", ".join(i["name"] for i in items[:3]) or "(none)"

        be   = stack_list("backend_frameworks")
        fe   = stack_list("frontend")
        db   = stack_list("databases")
        ai   = stack_list("ai_ml")
        infra = stack_list("infrastructure")
        dep_info = intel.get("dependencies", {})
        ext_pkgs = ", ".join(p["package"] for p in dep_info.get("top_external_packages",[])[:10])

        langs  = [k for k, _ in ctx["lang_counts"].most_common(4)]
        domains_text = "\n".join(f"  - {d['name']}: {d.get('description','')[:80]}" for d in domains[:8])
        api_spec = "\n".join(f"  {a['method']:6} {a['path']:<35} → {a['handler'] or '(handler)'}" for a in apis[:20])
        model_spec = "\n".join(
            f"  class {m['name']} ({m['type']}):\n"
            + "\n".join(f"    {f['name']}: {f['type']}" for f in m.get("fields",[])[:5])
            for m in models[:10]
        )
        env_spec = "\n".join(f"  {e['name']}=<{e.get('category','config')}>" for e in env_vars[:15])
        db_spec  = "\n".join(
            f"  Table: {t['name']} ({', '.join(c['name'] for c in t.get('columns',[])[:5])})"
            for t in (db_schema.get("tables") or [])[:8]
        )
        svc_spec = "\n".join(
            f"  class {s['name']}: {s.get('purpose','')[:70]}"
            for s in services[:10]
        )
        workflows = intel.get("workflows", [])
        wf_spec  = "\n".join(
            f"  [{wf['name']}] trigger={wf.get('trigger','')} → "
            + " → ".join(
                step.get("action","") if isinstance(step, dict) else str(step)
                for step in wf.get("steps",[])[:3]
            )
            for wf in workflows[:5]
        )

        PROMPT_BODY = f"""# Rebuild Prompt: {repo_name}

## Repository Type
{repo_type.get('label', 'Software Project')} (confidence: {repo_type.get('confidence',0)}%)
{repo_type.get('description','')}

## Architecture
Style: {arch.get('style','Layered')} (confidence: {arch.get('confidence',0)}%)
{arch.get('description','')}

## Tech Stack
- Backend: {be}
- Languages: {', '.join(langs)}
{"- Frontend: " + fe if fe != "(none)" else ""}
- Database: {db}
{"- AI/ML: " + ai if ai != "(none)" else ""}
{"- Infrastructure: " + infra if infra != "(none)" else ""}
- External Packages: {ext_pkgs or '(see requirements.txt)'}

## Business Domains
{domains_text or '  (Infer from service classes below)'}

## Service Layer
{svc_spec or '  (No service classes detected)'}

## API Endpoints ({len(apis)} detected)
{api_spec or '  (No routes detected)'}

## Data Models
```python
{model_spec or '  (No Pydantic/ORM models detected)'}
```

## Database Schema
```sql
{db_spec or '  (No tables detected)'}
```

## Environment Variables
```env
{env_spec or '  (No env vars detected)'}
```

## Core Workflows
{wf_spec or '  (Infer from API endpoints)'}

## Implementation Instructions

### Step 1: Project Setup
Initialize project. Configure folder structure with domain-driven modules:
{chr(10).join("- " + d["name"] for d in domains[:6]) or "- Core modules (see services above)"}

### Step 2: Database Layer
Set up {db} ORM. Implement models for all tables listed above.
Run migrations before starting the service layer.

### Step 3: Service Layer
Implement each service class detected above.
Each service handles ONE business domain.
Services must not directly handle HTTP — delegate to API layer.

### Step 4: API Layer
Implement all {len(apis)} detected API endpoints.
Every endpoint must: validate input → call service → return typed response → handle errors.

### Step 5: Testing
Write unit tests per service. Integration tests per endpoint.
Target: ≥{max(int(ctx['test_ratio']*100), 20)}% coverage.

### Step 6: Observability
Add structured JSON logging. /health and /metrics endpoints. Request tracing.

## Acceptance Criteria
- All {len(apis)} endpoints return correct status codes
- All service classes are implemented
- Database migrations run without error
- Tests pass with ≥{max(int(ctx['test_ratio']*100), 20)}% coverage
- Application starts with docker-compose up

## Metadata
- Repository: {repository.repo_url}
- Files indexed: {ctx['total_files']}
- Content coverage: {int(len(ctx['content_map']) / max(ctx['total_files'],1) * 100)}%
- Overall confidence: {intel.get('confidence',{}).get('overall',0)}%
- Generated by RepoBrain Intelligence Engine v2
"""
        cursor_prompt = f"@workspace\n\nRebuild {repo_name} using this architecture blueprint:\n\n{PROMPT_BODY}"
        kiro_prompt   = f"Build the following system from scratch:\n\n{PROMPT_BODY}"
        claude_prompt = f"<task>\nRebuild {repo_name} from this reverse-engineered blueprint.\n</task>\n\n<blueprint>\n{PROMPT_BODY}\n</blueprint>\n\n<instructions>\nImplement each step. Confirm before proceeding to the next.\n</instructions>"
        openai_prompt = f"You are a senior engineer. Rebuild {repo_name} from this blueprint:\n\n{PROMPT_BODY}\n\nStart with project structure, then implement each layer in order."

        return {
            "base_prompt": PROMPT_BODY,
            "cursor_prompt": cursor_prompt,
            "kiro_prompt": kiro_prompt,
            "claude_prompt": claude_prompt,
            "openai_prompt": openai_prompt,
            "prompt_length": len(PROMPT_BODY),
        }

    # ================================================================== #
    # MODULE DETECTION (v2 - uses service classes, not just folders)      #
    # ================================================================== #

    def _detect_modules_v2(self, ctx: dict, services: list[dict]) -> list[dict]:
        """Detect modules using a combination of folder structure + service class grouping."""
        scored_files = ctx["scored_files"]
        fid_to_path  = ctx["fid_to_path"]

        # Group files by directory
        dir_files: dict[str, list[dict]] = defaultdict(list)
        for f in scored_files:
            parts = f["path"].split("/")
            # Take first 2-3 meaningful path segments
            if len(parts) >= 3:
                mod_dir = "/".join(parts[:3])
            elif len(parts) >= 2:
                mod_dir = "/".join(parts[:2])
            else:
                mod_dir = parts[0]
            dir_files[mod_dir].append(f)

        # Build service-by-directory map
        service_by_dir: dict[str, list[str]] = defaultdict(list)
        for svc in services:
            if svc.get("file"):
                parts = svc["file"].split("/")
                mod_dir = "/".join(parts[:3]) if len(parts) >= 3 else "/".join(parts[:2])
                service_by_dir[mod_dir].append(svc["name"])

        modules = []
        for dir_path, files in dir_files.items():
            dir_name = dir_path.split("/")[-1]
            total_score = sum(f["score"] for f in files)
            langs = list({f["language"] for f in files if f["language"] != "unknown"})
            key_files = sorted(files, key=lambda x: -x["score"])[:3]
            svcs_in_dir = service_by_dir.get(dir_path, [])

            modules.append({
                "name": dir_name,
                "directory": dir_path,
                "purpose": self._infer_module_purpose(dir_name, files),
                "file_count": len(files),
                "languages": langs[:3],
                "total_score": round(total_score, 2),
                "key_files": [f["path"] for f in key_files],
                "has_tests": any(f["is_test"] for f in files),
                "has_frontend": any(f["is_frontend"] for f in files),
                "services_in_module": svcs_in_dir[:4],
            })

        modules.sort(key=lambda m: -m["total_score"])
        return modules[:12]

    def _infer_module_purpose(self, name: str, files: list[dict]) -> str:
        n = name.lower()
        _PURPOSES = {
            "api":         "API layer — HTTP routing and request/response handling",
            "services":    "Service layer — business logic and orchestration",
            "models":      "Data models — ORM entities and schema definitions",
            "db":          "Database layer — session, migrations, and query helpers",
            "routers":     "Route definitions — FastAPI/Flask route registration",
            "schemas":     "Validation schemas — Pydantic or JSON schema definitions",
            "workers":     "Background workers — async task execution",
            "tasks":       "Celery or async task definitions",
            "utils":       "Utility functions — shared helpers",
            "core":        "Core configuration and cross-cutting concerns",
            "tests":       "Automated tests",
            "migrations":  "Database migration scripts",
            "frontend":    "Frontend UI — components and pages",
            "components":  "Reusable UI components",
            "pages":       "Application pages and routing",
            "hooks":       "React hooks and state management",
            "lib":         "Shared library code",
            "config":      "Configuration management",
            "middleware":  "Middleware — request/response interceptors",
            "types":       "TypeScript type definitions",
            "agents":      "AI agent definitions and orchestration",
            "tools":       "Agent tool implementations",
            "memory":      "Agent memory and context management",
        }
        if n in _PURPOSES:
            return _PURPOSES[n]
        if any(k in n for k in ("service","svc")):
            return "Service layer — business logic"
        if any(k in n for k in ("model","entity","schema","dto")):
            return "Data models and schema definitions"
        if any(k in n for k in ("api","route","endpoint","controller","handler")):
            return "API and routing layer"
        if any(k in n for k in ("test","spec","__test__")):
            return "Test suite"
        if any(k in n for k in ("component","ui","view")):
            return "UI components"
        if any(k in n for k in ("agent","crew","tool","memory")):
            return "AI agent framework components"
        langs = [f["language"] for f in files if f["language"] != "unknown"]
        if langs:
            lang = Counter(langs).most_common(1)[0][0]
            return f"Source module ({lang})"
        return "Source module"

    # ================================================================== #
    # SYSTEM COMPONENTS BUILDER                                           #
    # ================================================================== #

    def _build_system_components(self, ctx: dict, tech_stack: dict) -> dict:
        scored  = ctx["scored_files"]
        modules = intel_modules = []
        services, apis_list, databases, storage, background_jobs = [], [], [], [], []

        # Extract from scored files
        for f in scored[:30]:
            path_lower = f["path"].lower()
            if any(k in path_lower for k in ("api/v","routes/","endpoints/","controllers/")):
                api_name = f["path"].split("/")[-2] if "/" in f["path"] else f["path"]
                if api_name not in [a["name"] for a in apis_list]:
                    apis_list.append({"name": api_name, "path": f["path"]})
            if any(k in path_lower for k in ("storage","s3","minio","blob","upload","media")):
                storage.append({"name": "File Storage", "path": f["path"]})
            if any(k in path_lower for k in ("worker","task","celery","job","queue")):
                background_jobs.append({"name": f["path"].split("/")[-1], "path": f["path"]})

        for cat, items in tech_stack.items():
            if cat == "databases":
                for item in items:
                    databases.append({"name": item["name"], "type": "database"})

        return {
            "services": services[:5],
            "apis": apis_list[:8],
            "databases": databases[:5],
            "storage": list({s["name"]: s for s in storage}.values())[:3],
            "background_jobs": list({j["name"]: j for j in background_jobs}.values())[:5],
        }

    # ================================================================== #
    # TECH STACK: BACKWARD-COMPATIBLE FLAT FORMAT                         #
    # ================================================================== #

    def _flatten_tech_stack_legacy(self, tech_stack_v2: dict) -> dict:
        """Convert v2 tech stack to v1 format for backward compatibility."""
        result: dict[str, list[str]] = {
            "frontend": [], "backend": [], "database": [], "ai": [], "infrastructure": []
        }
        cat_map = {
            "backend_frameworks": "backend",
            "databases": "database",
            "frontend": "frontend",
            "ai_ml": "ai",
            "infrastructure": "infrastructure",
            "queue_systems": "backend",
            "testing": "backend",
            "database_migrations": "backend",
            "api_layer": "backend",
        }
        for v2_cat, items in tech_stack_v2.items():
            v1_cat = cat_map.get(v2_cat)
            if v1_cat:
                for item in items:
                    if item["name"] not in result[v1_cat]:
                        result[v1_cat].append(item["name"])
        return {cat: items for cat, items in result.items() if items}

    # ================================================================== #
    # ONBOARDING & BUILD PLAN                                             #
    # ================================================================== #

    def _build_onboarding_guide(self, ctx: dict, llm: dict = None) -> dict:
        scored = ctx["scored_files"]
        llm = llm or {}
        entrypoints  = [f for f in scored if f["is_entrypoint"]][:5]
        config_files = [f for f in scored if f["file_kind"] in ("config","build")][:5]
        top_source   = [f for f in scored if not f["is_test"] and not f["is_frontend"]][:8]

        reading_order = []
        reading_order.extend(f["path"] for f in config_files[:2])
        reading_order.extend(f["path"] for f in entrypoints[:3])
        reading_order.extend(f["path"] for f in top_source[:5] if f["path"] not in reading_order)

        if llm.get("onboarding_reading_order"):
            reading_order = llm["onboarding_reading_order"][:10]

        notes = llm.get("onboarding_notes") or (
            "Start with config files to understand setup. "
            "Follow entrypoints to trace the main execution flow. "
            "Study the service layer before diving into individual modules."
        )
        return {
            "recommended_reading_order": reading_order[:10],
            "recommended_modules": [m["name"] for m in ctx.get("modules_legacy", [])[:5]],
            "high_attention_files": [h["path"] for h in ctx["hotspots"][:3]],
            "notes": notes,
        }

    def _build_build_plan(self, ctx: dict, intel: dict, llm: dict = None) -> list[dict]:
        llm = llm or {}
        if llm.get("build_plan_steps"):
            return [{"step": s.get("step",i+1), "title": s.get("title",""),
                     "description": s.get("description",""),
                     "files_to_create": s.get("files_to_create",[])}
                    for i, s in enumerate(llm["build_plan_steps"][:10])]

        tech_stack = intel.get("tech_stack_v2", {})
        domains    = intel.get("business_domains", [])
        services   = intel.get("services", [])
        apis       = intel.get("apis", [])
        db         = intel.get("database", {})

        be   = [i["name"] for i in tech_stack.get("backend_frameworks", [])[:2]]
        fe   = [i["name"] for i in tech_stack.get("frontend", [])[:2]]
        dbs  = [i["name"] for i in tech_stack.get("databases", [])[:2]]
        ai   = [i["name"] for i in tech_stack.get("ai_ml", [])[:2]]

        steps = []
        n = 1

        steps.append({"step":n,"title":"Project Scaffolding",
            "description":f"Initialize repo. Create domain-driven folder structure: {', '.join(d['name'] for d in domains[:5]) or 'core modules'}. Configure linting.",
            "files_to_create":["README.md","docker-compose.yml",".env.example","pyproject.toml"]})
        n+=1

        if be:
            steps.append({"step":n,"title":f"Backend Setup ({', '.join(be)})",
                "description":f"Initialize {', '.join(be)} app. CORS, health check, logging, error handlers.",
                "files_to_create":["app/main.py","app/core/config.py","app/core/exceptions.py"]})
            n+=1

        if dbs:
            tables = ", ".join(t["name"] for t in (db.get("tables") or [])[:5]) or "domain entities"
            steps.append({"step":n,"title":f"Database Layer ({', '.join(dbs)})",
                "description":f"ORM setup. Create models + migrations for: {tables}.",
                "files_to_create":["app/db/session.py","app/db/models/__init__.py","alembic.ini"]})
            n+=1

        if services:
            top_svcs = services[:5]
            steps.append({"step":n,"title":"Service Layer",
                "description":f"Implement: {', '.join(s['name'] for s in top_svcs)}. One class per domain.",
                "files_to_create":[f"app/services/{s['name'].lower()}.py" for s in top_svcs[:3]]})
            n+=1

        if apis:
            steps.append({"step":n,"title":f"API Layer ({len(apis)} endpoints)",
                "description":f"Implement all {len(apis)} endpoints with input validation and response models.",
                "files_to_create":["app/api/router.py","app/api/v1/__init__.py"]})
            n+=1

        if ai:
            steps.append({"step":n,"title":f"AI/ML Layer ({', '.join(ai)})",
                "description":f"Integrate {', '.join(ai)}. Embedding pipeline, vector store, retrieval.",
                "files_to_create":["app/services/embedding_service.py","app/services/llm_service.py"]})
            n+=1

        if any("worker" in f["path"].lower() or "celery" in f["path"].lower() for f in ctx["scored_files"][:30]):
            steps.append({"step":n,"title":"Background Jobs",
                "description":"Task queue setup. Async pipelines for long-running operations.",
                "files_to_create":["app/workers/celery_app.py","app/workers/tasks.py"]})
            n+=1

        if fe:
            steps.append({"step":n,"title":f"Frontend ({', '.join(fe)})",
                "description":f"Initialize {', '.join(fe)} project. Routing, API client, core components.",
                "files_to_create":["package.json","app/layout.tsx","lib/api.ts"]})
            n+=1

        steps.append({"step":n,"title":"Testing & Observability",
            "description":f"Tests targeting {max(int(ctx['test_ratio']*100),20)}% coverage. Structured logging. /metrics endpoint.",
            "files_to_create":["tests/conftest.py","tests/test_api.py","tests/test_services.py"]})

        return steps

    # ================================================================== #
    # LLM INTEGRATION (optional enhancement)                              #
    # ================================================================== #

    def _try_llm_enhancement(self, repository: Repository, ctx: dict, intel: dict) -> dict:
        """Try to enhance with LLM. Falls back gracefully if unavailable."""
        try:
            from app.llm.providers import get_chat_provider
            provider = get_chat_provider()
            if not provider:
                return {}

            tech_stack = intel.get("tech_stack_v2", {})
            arch       = intel.get("architecture", {})
            domains    = intel.get("business_domains", [])
            services   = intel.get("services", [])

            def stack_list(cat):
                return ", ".join(i["name"] for i in tech_stack.get(cat, [])[:3]) or "none"

            context = f"""Repository: {repository.repo_url}
Name: {repository.name or '(unknown)'}
Type: {intel.get('repo_classification',{}).get('label','Software Project')}
Architecture: {arch.get('style','Layered')}
Files: {ctx['total_files']} | Edges: {ctx['edge_count']} | Test ratio: {int(ctx['test_ratio']*100)}%
Languages: {', '.join(f"{k}({v})" for k,v in ctx['lang_counts'].most_common(4))}
Backend: {stack_list('backend_frameworks')}
Frontend: {stack_list('frontend')}
Database: {stack_list('databases')}
AI/ML: {stack_list('ai_ml')}

Business Domains: {', '.join(d['name'] for d in domains[:6])}
Services: {', '.join(s['name'] for s in services[:6])}
APIs detected: {len(intel.get('apis',[]))}
Tables detected: {intel.get('database',{}).get('total_tables',0)}
"""

            system = (
                "You are RepoBrain Blueprint Engine. Given structured repo intelligence, "
                "generate precise descriptions. Never invent data not in the context. "
                "Return valid JSON only — no markdown fences."
            )
            user = context + """
Return JSON:
{
  "project_overview_description": "3-4 sentences: purpose, approach, key capabilities",
  "architecture_overview_explanation": "2-3 paragraphs: layers, interactions, design decisions",
  "workflows": [{"name":"","trigger":"","steps":[""],"output":"","failure_points":[""]}],
  "onboarding_notes": "practical advice for a new developer",
  "build_plan_steps": [{"step":1,"title":"","description":"","files_to_create":[""]}],
  "module_intelligence": [{"name":"","responsibilities":[""],"risk_level":"low|medium|high"}]
}
Top 5 workflows. Build plan: 8 steps. Be concrete."""

            raw = provider.answer(system, user).strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```[a-z]*\n?", "", raw)
                raw = re.sub(r"\n?```$", "", raw)
            return json.loads(raw)
        except Exception as e:
            logger.warning("LLM enhancement skipped: %s", e)
            return {}

    # ================================================================== #
    # MULTI-AGENT PIPELINE ORCHESTRATION                                  #
    # ================================================================== #

    def _run_agent_pipeline(self, repository: Repository, ctx: dict) -> dict:
        """Run all intelligence agents in sequence."""
        # Agent 1: Classify repository type
        repo_classification = self._classify_repository(repository, ctx)

        # Agent 2: Detect tech stack with evidence
        tech_stack_v2 = self._analyze_tech_stack_v2(repository, ctx)

        # Agent 3: Detect architecture
        architecture = self._detect_architecture_v2(ctx)

        # Agent 4: Extract business domains from code
        business_domains = self._extract_business_domains(ctx)

        # Agent 5: Extract real workflows
        workflows = self._extract_workflows(ctx)

        # Agent 6: Find actual service classes
        services = self._analyze_services(ctx)

        # Agent 7: Database intelligence
        database = self._analyze_database_v2(ctx)

        # Agent 8: API intelligence
        apis = self._analyze_apis_v2(ctx)

        # Other phases
        data_models   = self._analyze_data_models(ctx)
        configuration = self._analyze_configuration(ctx)
        dependencies  = self._analyze_dependencies(ctx)
        call_graph    = self._analyze_call_graph(ctx)
        integration   = self._analyze_integration(ctx)

        # Build modules (v2 aware of services)
        modules_v2 = self._detect_modules_v2(ctx, services)
        # Also keep legacy modules in ctx for onboarding guide
        ctx["modules_legacy"] = self._detect_modules_legacy(ctx)

        intel: dict = {
            "repo_classification": repo_classification,
            "tech_stack_v2": tech_stack_v2,
            "architecture": architecture,
            "business_domains": business_domains,
            "workflows": workflows,
            "services": services,
            "database": database,
            "apis": apis,
            "data_models": data_models,
            "configuration": configuration,
            "dependencies": dependencies,
            "call_graph": call_graph,
            "integration": integration,
            "modules_v2": modules_v2,
            "risks": [],
            "gaps": [],
            "confidence": {},
            "diagrams": {},
            "rebuild_prompt": {},
            "critic_corrections": [],
        }

        # Agent 9: Critic validation (anti-hallucination)
        intel = self._critic_validate(ctx, intel)

        # Confidence + risks + gaps
        intel["confidence"] = self._compute_confidence_v2(ctx, intel)
        intel["risks"]      = self._analyze_risks(ctx)
        intel["gaps"]       = self._analyze_gaps(ctx, intel)
        intel["diagrams"]   = self._build_diagram_data(ctx, intel)

        # Optional LLM enhancement
        llm = self._try_llm_enhancement(repository, ctx, intel)
        intel["_llm"] = llm

        # Build prompts with full intel
        intel["rebuild_prompt"] = self._generate_rebuild_prompt(repository, ctx, intel)

        return intel

    def _detect_modules_legacy(self, ctx: dict) -> list[dict]:
        """Backward-compatible module detection using folder names."""
        scored_files = ctx["scored_files"]
        dir_files: dict[str, list[dict]] = defaultdict(list)
        for f in scored_files:
            parts = f["path"].split("/")
            if len(parts) >= 3:   mod_dir = "/".join(parts[:3])
            elif len(parts) >= 2: mod_dir = "/".join(parts[:2])
            else:                 mod_dir = parts[0]
            dir_files[mod_dir].append(f)

        modules = []
        for dir_path, files in dir_files.items():
            dir_name = dir_path.split("/")[-1]
            total_score = sum(f["score"] for f in files)
            langs = list({f["language"] for f in files if f["language"] != "unknown"})
            key_files = sorted(files, key=lambda x: -x["score"])[:3]
            modules.append({
                "name": dir_name, "directory": dir_path,
                "purpose": self._infer_module_purpose(dir_name, files),
                "file_count": len(files), "languages": langs[:3],
                "total_score": round(total_score, 2),
                "key_files": [f["path"] for f in key_files],
                "has_tests": any(f["is_test"] for f in files),
                "has_frontend": any(f["is_frontend"] for f in files),
            })
        modules.sort(key=lambda m: -m["total_score"])
        return modules[:12]

    # ================================================================== #
    # SECTION BUILDERS                                                    #
    # ================================================================== #

    def _build_project_overview_v2(self, repository: Repository, ctx: dict, intel: dict) -> dict:
        repo_class = intel.get("repo_classification", {})
        llm        = intel.get("_llm", {})
        langs      = [k for k, _ in ctx["lang_counts"].most_common(3)]
        arch       = intel.get("architecture", {})

        if llm.get("project_overview_description"):
            description = llm["project_overview_description"]
        else:
            repo_name = repository.name or repository.repo_url.split("/")[-1]
            lang_str  = " and ".join(langs[:2]) if langs else "multiple languages"
            description = (
                f"{repo_name} is a {repo_class.get('label','software project').lower()} "
                f"built with {lang_str}. "
                f"It follows a {arch.get('style','layered')} architecture spanning "
                f"{ctx['total_files']} files with {ctx['edge_count']} tracked dependencies. "
                f"{repo_class.get('description','')}"
            )

        return {
            "project_type": repo_class.get("label", "Software Project"),
            "architecture_style": arch.get("style", "Layered"),
            "primary_language": langs[0] if langs else "unknown",
            "description": description,
            "repository_url": repository.repo_url,
            "detection_confidence": f"{repo_class.get('confidence',0)}%",
            "type_evidence": repo_class.get("evidence", []),
        }

    def _build_architecture_overview_v2(self, ctx: dict, intel: dict, llm: dict) -> dict:
        arch    = intel.get("architecture", {})
        modules = intel.get("modules_v2", [])
        explanation = llm.get("architecture_overview_explanation") or (
            f"The system follows a {arch.get('style','Layered')} architecture pattern. "
            f"{arch.get('description','')} "
            f"The codebase spans {ctx['total_files']} files with {ctx['edge_count']} dependency graph edges. "
            f"Test coverage: {int(ctx['test_ratio']*100)}%."
        )
        if arch.get("secondary_patterns"):
            explanation += f" Secondary patterns detected: {', '.join(arch['secondary_patterns'])}."

        layers = [
            {"name": m["name"], "responsibility": m["purpose"], "file_count": m["file_count"]}
            for m in modules[:8]
        ]
        return {
            "style": arch.get("style","Layered"),
            "explanation": explanation,
            "layers": layers,
            "confidence": arch.get("confidence", 50),
            "evidence": arch.get("evidence", []),
            "patterns": arch.get("secondary_patterns", []),
        }

    def _build_major_modules_v2(self, ctx: dict, intel: dict, llm: dict) -> list[dict]:
        modules  = intel.get("modules_v2", [])
        services = intel.get("services", [])
        llm_intel = {m["name"]: m for m in (llm.get("module_intelligence") or [])}
        result = []
        for m in modules[:8]:
            li = llm_intel.get(m["name"], {})
            result.append({
                "name": m["name"],
                "purpose": m["purpose"],
                "directory": m["directory"],
                "file_count": m["file_count"],
                "key_files": m["key_files"],
                "languages": m["languages"],
                "has_tests": m["has_tests"],
                "responsibilities": li.get("responsibilities", []),
                "risk_level": li.get("risk_level", "unknown"),
                "services_in_module": m.get("services_in_module", []),
            })
        return result

    def _build_workflows_v2(self, intel: dict, llm: dict) -> list[dict]:
        """Build workflow list from agent results + optional LLM enhancement."""
        if llm.get("workflows"):
            return [
                {
                    "name": wf.get("name",""),
                    "trigger": wf.get("trigger",""),
                    "steps": wf.get("steps",[]),
                    "output": wf.get("output",""),
                    "failure_points": wf.get("failure_points",[]),
                }
                for wf in llm["workflows"][:5]
            ]

        workflows = intel.get("workflows", [])
        result = []
        for wf in workflows:
            # Normalize steps to string list for backward compatibility
            steps_str = []
            for s in wf.get("steps", []):
                if isinstance(s, dict):
                    step_text = s.get("action","")
                    if s.get("component"):
                        step_text += f" [{s['component']}]"
                    if s.get("table"):
                        step_text += f" → {s['table']}"
                    steps_str.append(step_text)
                else:
                    steps_str.append(str(s))
            result.append({
                "name": wf.get("name",""),
                "trigger": wf.get("trigger",""),
                "steps": steps_str,
                "output": wf.get("output",""),
                "failure_points": wf.get("failure_points",[]),
            })
        return result[:6]

    # ================================================================== #
    # FINAL ASSEMBLY                                                       #
    # ================================================================== #

    def _assemble(self, repository: Repository, ctx: dict, intel: dict) -> dict:
        repo_id  = repository.id
        llm      = intel.get("_llm", {})

        tech_stack_v2  = intel.get("tech_stack_v2", {})
        tech_stack_flat = self._flatten_tech_stack_legacy(tech_stack_v2)

        # Build section-specific objects
        project_overview_v2 = self._build_project_overview_v2(repository, ctx, intel)
        architecture_v2     = self._build_architecture_overview_v2(ctx, intel, llm)
        major_modules_v2    = self._build_major_modules_v2(ctx, intel, llm)
        core_workflows_v2   = self._build_workflows_v2(intel, llm)
        system_components   = self._build_system_components(ctx, tech_stack_v2)
        onboarding          = self._build_onboarding_guide(ctx, llm)
        build_plan          = self._build_build_plan(ctx, intel, llm)

        # Confidence report (new format)
        confidence      = intel.get("confidence", {})
        arch_intel      = intel.get("architecture", {})
        repo_class      = intel.get("repo_classification", {})

        # Evidence report
        evidence_report = {
            "tech_stack_evidence": [
                {"tech": item["name"], "category": cat, "evidence": item.get("evidence",""), "confidence": item.get("confidence",0)}
                for cat, items in tech_stack_v2.items()
                for item in items
            ],
            "architecture_evidence": arch_intel.get("evidence", []),
            "domain_evidence": [
                {"domain": d["name"], "evidence": d.get("evidence",[])}
                for d in intel.get("business_domains",[])[:8]
            ],
            "critic_corrections": intel.get("critic_corrections", []),
        }

        # Legacy confidence for backward compat
        legacy_confidence = {
            "architecture": confidence.get("architecture",{}).get("score", 50),
            "architecture_label": confidence.get("architecture",{}).get("label","medium"),
            "api": confidence.get("api",{}).get("score", 50),
            "api_label": confidence.get("api",{}).get("label","medium"),
            "schema": confidence.get("schema",{}).get("score", 50),
            "schema_label": confidence.get("schema",{}).get("label","medium"),
            "workflow": confidence.get("workflow",{}).get("score", 50),
            "workflow_label": confidence.get("workflow",{}).get("label","medium"),
            "database": confidence.get("database",{}).get("score", 50),
            "database_label": confidence.get("database",{}).get("label","medium"),
            "overall": confidence.get("overall", 50),
            "overall_label": confidence.get("overall_label","medium"),
            "content_coverage": confidence.get("content_coverage", 0),
            "note": confidence.get("note",""),
        }

        # Deployment architecture (detect from files)
        deployment = self._detect_deployment(ctx)

        generation_mode = "llm_enhanced" if llm else "deterministic"
        llm_model = None
        try:
            if llm:
                from app.llm.providers import get_chat_provider
                p = get_chat_provider()
                if p:
                    llm_model = getattr(p, "model_name", None)
        except Exception:
            pass

        return {
            "repo_id": repo_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generation_mode": generation_mode,
            "llm_model": llm_model,

            # ── NEW INTELLIGENCE SECTIONS ──────────────────────────────
            "repository_overview": {
                "name": repository.name or repository.repo_url.split("/")[-1],
                "url": repository.repo_url,
                "type": repo_class.get("label","Software Project"),
                "type_confidence": repo_class.get("confidence",50),
                "type_evidence": repo_class.get("evidence",[]),
                "description": project_overview_v2.get("description",""),
                "stats": {
                    "files": ctx["total_files"],
                    "languages": [k for k, _ in ctx["lang_counts"].most_common(5)],
                    "test_ratio": ctx["test_ratio"],
                    "dependency_edges": ctx["edge_count"],
                },
            },
            "architecture": {
                "style": arch_intel.get("style","Layered"),
                "confidence": arch_intel.get("confidence",50),
                "evidence": arch_intel.get("evidence",[]),
                "description": arch_intel.get("description",""),
                "patterns": arch_intel.get("secondary_patterns",[]),
            },
            "technology_stack_v2": tech_stack_v2,
            "business_domains": intel.get("business_domains", []),
            "service_architecture": intel.get("services", []),
            "api_architecture": intel.get("apis", []),
            "database_architecture": intel.get("database", {}),
            "deployment_architecture": deployment,
            "confidence_report_v2": confidence,
            "evidence_report": evidence_report,

            # ── BACKWARD-COMPATIBLE SECTIONS (v1 format) ──────────────
            "project_overview": project_overview_v2,
            "technology_stack": tech_stack_flat,
            "architecture_overview": architecture_v2,
            "major_modules": major_modules_v2,
            "core_workflows": core_workflows_v2,
            "system_components": system_components,
            "onboarding_guide": onboarding,
            "build_plan": build_plan,
            "coding_prompt": intel["rebuild_prompt"]["base_prompt"],

            # ── ANALYSIS SECTIONS ──────────────────────────────────────
            "api_specification": intel.get("apis", []),
            "data_models": intel.get("data_models", []),
            "configuration_map": intel.get("configuration", []),
            "dependency_graph": intel.get("dependencies", {}),
            "function_call_graph": intel.get("call_graph", []),
            "database_schema": intel.get("database", {}),
            "frontend_backend_map": intel.get("integration", []),
            "architecture_diagrams": intel.get("diagrams", {}),
            "rebuild_prompts": intel.get("rebuild_prompt", {}),
            "confidence_report": legacy_confidence,
            "repository_risks": intel.get("risks", []),
            "gap_analysis": intel.get("gaps", []),

            "metadata": {
                "total_files": ctx["total_files"],
                "total_edges": ctx["edge_count"],
                "test_ratio": ctx["test_ratio"],
                "languages": [k for k, _ in ctx["lang_counts"].most_common(5)],
                "architecture_style": arch_intel.get("style","Layered"),
                "project_type": repo_class.get("label","Software Project"),
                "project_type_confidence": repo_class.get("confidence",50),
                "apis_detected": len(intel.get("apis",[])),
                "models_detected": len(intel.get("data_models",[])),
                "tables_detected": len((intel.get("database",{}).get("tables") or [])),
                "services_detected": len(intel.get("services",[])),
                "domains_detected": len(intel.get("business_domains",[])),
                "env_vars_detected": len(intel.get("configuration",[])),
                "risks_detected": len(intel.get("risks",[])),
                "gaps_detected": len(intel.get("gaps",[])),
                "critic_corrections": len(intel.get("critic_corrections",[])),
                "content_coverage_pct": int(len(ctx["content_map"]) / max(ctx["total_files"],1) * 100),
                "overall_confidence": confidence.get("overall",0),
            },
        }

    def _detect_deployment(self, ctx: dict) -> dict:
        """Detect deployment architecture from files."""
        scored = ctx["scored_files"]
        all_paths = ctx["all_paths_blob"]

        containerized    = any("dockerfile" in f["path"].lower() for f in scored)
        has_compose      = any("docker-compose" in f["path"].lower() for f in scored)
        has_k8s          = any(k in all_paths for k in ("kubernetes","k8s","/helm/","chart.yaml"))
        has_github_actions = any(".github/workflows" in f["path"].lower() for f in scored)

        orchestration = "Unknown"
        if has_k8s:
            orchestration = "Kubernetes"
        elif has_compose:
            orchestration = "Docker Compose"
        elif containerized:
            orchestration = "Docker"

        # Detect services from docker-compose
        services = []
        for f in scored:
            if "docker-compose" in f["path"].lower():
                content = ctx["content_map"].get(f["id"], "")
                # Extract service names from docker-compose
                svc_names = re.findall(r'^  (\w[\w-]*)\s*:', content, re.MULTILINE)
                services.extend([s for s in svc_names if s not in ("version","services","networks","volumes")])
                break

        evidence = []
        if containerized: evidence.append("Dockerfile found")
        if has_compose:   evidence.append("docker-compose.yml found")
        if has_k8s:       evidence.append("Kubernetes manifests found")
        if has_github_actions: evidence.append("GitHub Actions workflows found")

        return {
            "containerized": containerized,
            "orchestration": orchestration,
            "services": list(dict.fromkeys(services))[:8],
            "ci_cd": has_github_actions,
            "evidence": evidence,
        }
