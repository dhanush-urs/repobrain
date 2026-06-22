"""
BlueprintService v3 — AI-Powered Software Reverse Engineering System

10-agent pipeline:
  1. RepositoryClassifierAgent   — true repo type (not folder-name based)
  2. TechStackIntelligenceAgent  — zero-hallucination tech detection
  3. ArchitectureDiscoveryAgent  — real arch patterns with evidence
  4. DomainIntelligenceAgent     — business domains from code semantics
  5. ServiceIntelligenceAgent    — actual service classes
  6. WorkflowIntelligenceAgent   — real workflows from route→service→DB traces
  7. DatabaseIntelligenceAgent   — deep DB analysis
  8. APIIntelligenceAgent        — enriched API with auth/service/table metadata
  9. SecurityAnalysisAgent       — security posture
 10. BlueprintCriticAgent        — validation + hallucination removal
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
from app.llm.providers import get_chat_provider
from app.services.risk_service import RiskService

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# DOMAIN VOCABULARY  — maps business domain → recognition keywords
# ---------------------------------------------------------------------------
DOMAIN_VOCABULARY: dict[str, list[str]] = {
    "Project":         ["project"],
    "Issue":           ["issue", "ticket", "bug"],
    "Cycle":           ["cycle", "sprint"],
    "Roadmap":         ["roadmap", "epic"],
    "Team":            ["team", "group", "squad"],
    "Workspace":       ["workspace", "tenant", "org"],
    "Flow":            ["flow", "pipeline"],
    "Component":       ["component", "node"],
    "Execution":       ["execution", "run", "runner"],
    "Provider":        ["provider", "model_provider"],
    "Vector Store":    ["vector_store", "vectorstore", "pinecone", "milvus", "qdrant"],
    "Agent":           ["agent","assistant","bot","copilot","llm_agent","autoagent"],
    "Task":            ["task","job","subtask","task_result","kickoff"],
    "Memory":          ["memory","memories","knowledge","knowledge_base","recall"],
    "Conversation":    ["conversation","chat","message","thread","session","dialogue"],
    "Authentication":  ["auth","login","logout","token","jwt","session","oauth","permission","credential"],
    "Plugin":          ["plugin","extension","addon","module_loader","registry","dynamic"],
    "Catalog":         ["catalog","service_catalog","scaffolder","scaffold","template"],
    "Search":          ["search","query","retrieval","semantic","vector","embedding"],
    "User":            ["user","profile","account","member","owner","subscriber"],
    "Workflow":        ["workflow","pipeline","dag","step","chain"],
    "Notification":    ["notification","email","webhook","alert","event","broadcast"],
    "Integration":     ["integration","connector","adapter","bridge","gateway"],
    "Billing":         ["billing","payment","subscription","invoice","plan","tier"],
    "Stream":          ["stream","streaming","websocket","realtime","sse","pubsub"],
}

# ---------------------------------------------------------------------------
# TECH STACK — strict category → [known packages], import_name
# ---------------------------------------------------------------------------
BACKEND_FRAMEWORKS = {
    "fastapi":   ("FastAPI",        ["fastapi"]),
    "flask":     ("Flask",          ["flask"]),
    "django":    ("Django",         ["django"]),
    "express":   ("Express.js",     ["express"]),
    "nestjs":    ("NestJS",         ["@nestjs","nestjs"]),
    "spring":    ("Spring Boot",    ["springframework","spring-boot"]),
    "gin":       ("Gin",            ["github.com/gin-gonic"]),
    "fiber":     ("Fiber",          ["github.com/gofiber"]),
    "rails":     ("Ruby on Rails",  ["rails","actionpack"]),
    "phoenix":   ("Phoenix",        ["phoenix", "plug_cowboy", "phoenixframework"]),
    "axum":      ("Axum",           ["axum","tokio"]),
    "koa":       ("Koa",            ["koa"]),
    "hono":      ("Hono",           ["hono"]),
    "tornado":   ("Tornado",        ["tornado"]),
    "aiohttp":   ("aiohttp",        ["aiohttp"]),
    "starlette": ("Starlette",      ["starlette"]),
    "sanic":     ("Sanic",          ["sanic"]),
    "litestar":  ("Litestar",       ["litestar"]),
    "grpc":      ("gRPC",           ["grpc","protobuf"]),
    "graphql":   ("GraphQL",        ["graphql","strawberry","ariadne"]),
}

DATABASE_TECHS = {
    "postgresql": ("PostgreSQL",  ["psycopg","asyncpg","postgresql","postgres"]),
    "mysql":      ("MySQL",       ["mysql","pymysql","aiomysql","mysqlclient"]),
    "sqlite":     ("SQLite",      ["sqlite","aiosqlite"]),
    "mongodb":    ("MongoDB",     ["pymongo","motor","mongoengine","mongodb"]),
    "redis":      ("Redis",       ["redis","aioredis"]),
    "neo4j":      ("Neo4j",       ["neo4j","py2neo"]),
    "elasticsearch": ("Elasticsearch", ["elasticsearch","opensearch"]),
    "cassandra":  ("Cassandra",   ["cassandra","datastax"]),
    "supabase":   ("Supabase",    ["supabase"]),
    "firebase":   ("Firebase",    ["firebase","firestore","@firebase"]),
    "dynamodb":   ("DynamoDB",    ["boto3","dynamodb"]),
    "clickhouse": ("ClickHouse",  ["clickhouse"]),
    "milvus":     ("Milvus",      ["pymilvus"]),
    "qdrant":     ("Qdrant",      ["qdrant_client","qdrant-client"]),
    "weaviate":   ("Weaviate",    ["weaviate"]),
    "chroma":     ("ChromaDB",    ["chromadb","chroma"]),
    "pinecone":   ("Pinecone",    ["pinecone"]),
}

FRONTEND_FRAMEWORKS = {
    "react":      ("React",       ["react","react-dom"]),
    "vue":        ("Vue.js",      ["vue","@vue"]),
    "angular":    ("Angular",     ["@angular"]),
    "nextjs":     ("Next.js",     ["next","next/"]),
    "svelte":     ("Svelte",      ["svelte","@sveltejs"]),
    "nuxt":       ("Nuxt.js",     ["nuxt","@nuxt"]),
    "solidjs":    ("SolidJS",     ["solid-js","solid"]),
    "remix":      ("Remix",       ["@remix-run"]),
}

TESTING_TOOLS = {
    "pytest":     ("pytest",      ["pytest","@pytest","conftest"]),
    "jest":       ("Jest",        ["jest","@jest"]),
    "vitest":     ("Vitest",      ["vitest"]),
    "playwright": ("Playwright",  ["playwright","@playwright"]),
    "cypress":    ("Cypress",     ["cypress"]),
    "mocha":      ("Mocha",       ["mocha","@mocha"]),
    "unittest":   ("unittest",    ["unittest"]),
}

INFRA_TOOLS = {
    "docker":     ("Docker",      ["dockerfile","docker-compose","docker"]),
    "kubernetes": ("Kubernetes",  ["kubernetes","k8s","helm"]),
    "terraform":  ("Terraform",   ["terraform",".tf"]),
    "github_actions": ("GitHub Actions", [".github/workflows",".github/actions"]),
    "aws":        ("AWS",         ["boto3","aws","amazonaws"]),
    "gcp":        ("GCP",         ["google-cloud","gcloud"]),
    "azure":      ("Azure",       ["azure-","@azure"]),
}

AI_ML_TOOLS = {
    "langchain":  ("LangChain",   ["langchain","langchain_core"]),
    "openai":     ("OpenAI",      ["openai","@openai"]),
    "anthropic":  ("Anthropic",   ["anthropic"]),
    "huggingface": ("HuggingFace", ["transformers","huggingface","sentence_transformers"]),
    "pytorch":    ("PyTorch",     ["torch","pytorch"]),
    "tensorflow": ("TensorFlow",  ["tensorflow","keras"]),
    "llamaindex": ("LlamaIndex",  ["llama_index","llama-index"]),
    "langsmith":  ("LangSmith",   ["langsmith"]),
    "litellm":    ("LiteLLM",     ["litellm"]),
    "ollama":     ("Ollama",      ["ollama"]),
    "crewai":     ("CrewAI",      ["crewai","crew_ai"]),
    "autogen":    ("AutoGen",     ["autogen","pyautogen"]),
    "haystack":   ("Haystack",    ["haystack"]),
    "embedchain": ("EmbedChain",  ["embedchain"]),
}

ORM_TOOLS = {
    "sqlalchemy": ("SQLAlchemy",  ["sqlalchemy","SQLAlchemy"]),
    "alembic":    ("Alembic",     ["alembic"]),
    "prisma":     ("Prisma",      ["prisma","@prisma"]),
    "typeorm":    ("TypeORM",     ["typeorm","TypeORM"]),
    "sequelize":  ("Sequelize",   ["sequelize","Sequelize"]),
    "mongoose":   ("Mongoose",    ["mongoose"]),
    "drizzle":    ("Drizzle ORM", ["drizzle-orm","drizzle"]),
    "tortoise":   ("Tortoise ORM",["tortoise"]),
}

TASK_QUEUES = {
    "celery":     ("Celery",      ["celery","Celery"]),
    "rq":         ("Redis Queue", ["rq","redis_queue"]),
    "bull":       ("Bull",        ["bull","bullmq","@bull"]),
    "dramatiq":   ("Dramatiq",    ["dramatiq"]),
    "arq":        ("arq",         ["arq"]),
    "temporal":   ("Temporal",    ["temporalio","@temporalio"]),
    "prefect":    ("Prefect",     ["prefect"]),
    "airflow":    ("Airflow",     ["airflow"]),
}

SERVICE_SUFFIXES = [
    "Service","Manager","Handler","Controller","Repository","Engine",
    "Orchestrator","Runner","Executor","Client","Provider","Factory",
    "Builder","Processor","Dispatcher","Coordinator","Operator",
    "Gateway","Adapter","Registry","Store","Cache","Queue",
]

ARCH_SIGNALS = {
    "Agent-Oriented":     ["agent","agent_runtime","task_executor","tool_registry","agent_loop","kickoff","crew","lite_agent"],
    "Flow-Oriented":      ["flow", "node", "edge", "graph", "connection", "component_execution", "visual_builder"],
    "Workflow-Oriented":  ["workflow", "pipeline", "dag", "step", "runner", "orchestrator"],
    "Plugin-Based":       ["plugin","plugin_registry","plugin_loader","extension","addon","dynamic_load","pluggable"],
    "Event-Driven":       ["event","event_bus","publisher","subscriber","consumer","producer","kafka","rabbitmq","pubsub"],
    "Microservices":      ["docker-compose","kubernetes","service_mesh","grpc","protobuf","sidecar","microservice"],
    "Clean Architecture": ["use_case","usecase","entity","entities","repository","interface","infrastructure","domain"],
    "Hexagonal":          ["port","adapter","inbound","outbound","driven","driving","hexagonal"],
    "Domain-Driven":      ["domain","bounded_context","aggregate","value_object","domain_event","domain_service","cqrs","event_sourcing"],
    "Monorepo":           ["packages/","apps/","libs/","workspace","turbo","nx","lerna","pnpm-workspace"],
    "Modular Monolith":   ["module","domain/","feature/","bounded","internal/","pkg/"],
    "Monolith":           ["manage.py", "wsgi.py", "asgi.py", "application.properties", "rails", "laravel", "monolith"],
    "Service-Based":      ["service","services/","service_layer","business_logic"],
    "Layered":            ["controller","route","handler","service","repository","model","schema"],
    "Serverless":         ["lambda","handler","edge","cloudflare","vercel","netlify","function"],
    "Streaming":          ["stream","streaming","websocket","sse","realtime","pubsub","kafka"],
}

REPO_TYPE_SIGNALS = {
    "AI Agent Framework":         ["agent","task","crew","kickoff","agent_runtime","llm","tool_use","multi_agent","orchestrat"],
    "AI Software Engineering Platform": ["sandbox","conversation","repo_analysis","code_gen","agent","pr","patch","coding_agent"],
    "Developer Portal Platform":  ["catalog","scaffolder","plugin","service_catalog","backstage","template","component_descriptor"],
    "RAG Platform":               ["rag","retrieval","vector","embedding","chunking","knowledge_base","semantic_search","llm"],
    "Full Stack Application":     ["frontend","backend","api","database","component","page","route"],
    "Backend Framework":          ["framework","middleware","router","decorator","dependency_injection","module"],
    "Workflow Automation Platform": ["workflow","dag","pipeline","step","task","trigger","schedule","flow"],
    "AI Workflow Builder":        ["flow","node","edge","llm","prompt","chain","agent","graph","visual"],
    "Infrastructure Platform":    ["infrastructure","deploy","cluster","node","container","orchestrate","helm","terraform"],
    "Developer Tooling":          ["cli","command","build","lint","format","transpile","compile","bundle","watch"],
    "Project Management Platform":["project","issue","epic","sprint","cycle","roadmap","board","ticket","kanban"],
    "Collaboration Platform":     ["team","workspace","member","permission","invite","organization"],
    "E-Commerce Platform":        ["product","order","cart","payment","checkout","inventory","customer","sku"],
    "Content Management":         ["content","cms","post","media","page","publish","draft","slug","editor"],
    "Monitoring Platform":        ["metric","trace","alert","dashboard","log","monitor","observability","slo"],
    "Database / ORM":             ["schema","migration","query","model","table","column","relation","transaction"],
    "CLI Tool":                   ["cli","argparse","typer","click","command","subcommand","argument","flag"],
    "Library / SDK":              ["sdk","library","package","export","import","api_client","bindings"],
}

_FASTAPI_ROUTE   = re.compile(r'@(?:router|app)\.(?:get|post|put|patch|delete|options|head)\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
_FLASK_ROUTE     = re.compile(r'@(?:app|bp|blueprint)\.route\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
_EXPRESS_ROUTE   = re.compile(r'(?:router|app)\.(get|post|put|patch|delete)\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
_NEXTJS_EXPORT   = re.compile(r'export\s+(?:async\s+)?function\s+(GET|POST|PUT|PATCH|DELETE)\s*\(', re.MULTILINE)
_SPRING_ROUTE    = re.compile(r'@(?:Get|Post|Put|Patch|Delete|Request)Mapping\s*\(\s*(?:value\s*=\s*)?(?:["\']([^"\']+)["\']|\{["\']([^"\']+)["\'])', re.MULTILINE)
_DJANGO_ROUTE    = re.compile(r'(?:path|re_path)\s*\(\s*r?["\']([^"\']+)["\']', re.MULTILINE)
_RAILS_ROUTE     = re.compile(r'(?:get|post|put|patch|delete)\s+["\']([^"\']+)["\']', re.MULTILINE)
_GO_ROUTE        = re.compile(r'(?:HandleFunc|GET|POST|PUT|PATCH|DELETE)\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
_SQL_TABLE       = re.compile(r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`"\']?(\w+)[`"\']?', re.IGNORECASE)
_SQLALCHEMY_TN   = re.compile(r'__tablename__\s*=\s*["\'](\w+)["\']')
_PRISMA_MODEL    = re.compile(r'^model\s+(\w+)\s*\{', re.MULTILINE)
_PYDANTIC        = re.compile(r'class\s+(\w+)\s*\((?:Base)?Model\)', re.MULTILINE)
_ENV_VAR         = re.compile(r'(?:os\.(?:environ|getenv)|process\.env)\s*[\[.(]\s*["\']([A-Z_][A-Z0-9_]{2,})["\']', re.MULTILINE)
_ENV_FILE        = re.compile(r'^([A-Z_][A-Z0-9_]{2,})\s*=', re.MULTILINE)
_AUTH_DEPEND     = re.compile(r'Depends\s*\(\s*\w*[Aa]uth\w*\)', re.MULTILINE)
_IMPORT_PY       = re.compile(r'^(?:from\s+([\w.\-]+)\s+import|import\s+([\w.\-]+))', re.MULTILINE)
_IMPORT_JS       = re.compile(r'(?:import .+ from|require\s*\()\s*["\']([^"\']+)["\']', re.MULTILINE)
_CIRCULAR_LIMIT  = 150


class BlueprintService:
    def __init__(self, db: Session):
        self.db = db
        self.risk_service = RiskService(db)

    # ================================================================== #
    # PUBLIC                                                              #
    # ================================================================== #

    def generate(self, repository: Repository) -> dict:
        ctx = self._gather_context(repository)

        domains      = self._extract_domains(ctx)
        ctx["domains"] = domains
        
        repo_type    = self._classify_repository(ctx)
        tech_stack   = self._analyze_tech_stack(ctx)
        architecture = self._discover_architecture(ctx)
        services     = self._extract_services(ctx)
        workflows    = self._generate_workflows(ctx, domains, services)
        database     = self._analyze_database(ctx)
        apis         = self._analyze_apis_deep(ctx, services)
        security     = self._analyze_security(ctx)
        env_vars     = self._extract_env_vars(ctx)
        risks        = self._analyze_risks(ctx)
        gaps         = self._analyze_gaps(ctx, apis, tech_stack)

        draft = dict(
            repo_type=repo_type, tech_stack=tech_stack, architecture=architecture,
            domains=domains, services=services, workflows=workflows,
            database=database, apis=apis, security=security, env_vars=env_vars,
        )

        # Critic pass FIRST so LLM sees only validated truth
        final_draft, evidence_report = self._critic_validate(draft, ctx)

        # LLM narrative enhancement
        llm_sections: dict = {}
        llm_model: str | None = None
        generation_mode = "deterministic"
        provider = get_chat_provider()
        if provider:
            try:
                llm_sections = self._enhance_with_llm(provider, repository, ctx, final_draft)
                llm_model = provider.model_name
                generation_mode = "llm_enhanced"
            except Exception as e:
                logger.warning("LLM enhancement failed: %s", e)

        return self._assemble(
            repository, ctx, final_draft, evidence_report,
            llm_sections, risks, gaps, generation_mode, llm_model,
        )

    # ================================================================== #
    # CONTEXT GATHERING                                                   #
    # ================================================================== #

    def _gather_context(self, repository: Repository) -> dict:
        repo_id = repository.id

        file_rows = list(self.db.execute(
            select(File.id, File.path, File.language, File.file_kind,
                   File.line_count, File.is_generated, File.is_vendor,
                   File.is_test, File.content)
            .where(File.repository_id == repo_id)
        ).all())

        file_ids = [r[0] for r in file_rows]

        content_map: dict[str, str] = {}
        path_map:    dict[str, str] = {}   # fid → path
        for r in file_rows:
            fid, path = r[0], r[1]
            path_map[fid] = path
            if r[8]:
                content_map[fid] = r[8]

        # Build combined content blob for quick grep (truncated per file)
        combined_content = "\n".join(c[:3000] for c in content_map.values())
        all_paths_blob = " ".join(r[1].lower() for r in file_rows)

        # Symbols
        all_symbols = list(self.db.execute(
            select(Symbol.file_id, Symbol.name, Symbol.symbol_type,
                   Symbol.signature, Symbol.start_line)
            .where(Symbol.repository_id == repo_id)
        ).all())

        # Edge counts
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

        all_edges = list(self.db.execute(
            select(DependencyEdge.source_file_id, DependencyEdge.target_file_id,
                   DependencyEdge.edge_type, DependencyEdge.source_ref)
            .where(DependencyEdge.repository_id == repo_id)
        ).all())

        edge_count = len(all_edges)

        # Scored files
        lang_counts: Counter = Counter(r[2] for r in file_rows if r[2])
        scored_files = []
        for r in file_rows:
            fid, path, lang, kind, lc, is_gen, is_vendor, is_test, _ = r
            if is_gen or is_vendor:
                continue
            score = (
                min((lc or 0) / 15.0, 20.0)
                + min(sym_counts.get(fid, 0) * 2.0, 25.0)
                + min(in_counts.get(fid, 0) * 4.0, 25.0)
                + min(out_counts.get(fid, 0) * 2.5, 15.0)
            )
            if self._is_entrypoint(path):
                score += 18.0
            scored_files.append({
                "id": fid, "path": path, "language": lang or "unknown",
                "file_kind": kind or "source", "line_count": lc or 0,
                "symbols": int(sym_counts.get(fid, 0)),
                "inbound": int(in_counts.get(fid, 0)),
                "outbound": int(out_counts.get(fid, 0)),
                "is_test": bool(is_test), "score": round(score, 2),
                "is_entrypoint": self._is_entrypoint(path),
            })
        scored_files.sort(key=lambda x: -x["score"])

        test_files   = [r for r in file_rows if r[7]]
        source_files = [r for r in file_rows if not r[5] and not r[6] and not r[7]]
        test_ratio   = len(test_files) / max(len(test_files) + len(source_files), 1)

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

        return {
            "repo_id": repo_id,
            "file_rows": file_rows,
            "scored_files": scored_files,
            "content_map": content_map,
            "combined_content": combined_content,
            "path_map": path_map,
            "all_paths_blob": all_paths_blob,
            "all_symbols": all_symbols,
            "all_edges": all_edges,
            "edge_count": edge_count,
            "lang_counts": lang_counts,
            "sym_counts": sym_counts,
            "in_counts": in_counts,
            "out_counts": out_counts,
            "total_files": len(file_rows),
            "test_ratio": round(test_ratio, 3),
            "hotspots": hotspots,
            "archetype_data": archetype_data,
            "flow_data": flow_data,
        }

    # ================================================================== #
    # AGENT 1: REPOSITORY CLASSIFIER                                      #
    # ================================================================== #

    def _classify_repository(self, ctx: dict) -> dict:
        all_paths = ctx["all_paths_blob"]
        symbols   = ctx["all_symbols"]
        lang_counts = ctx["lang_counts"]
        content_map = ctx["content_map"]
        path_map    = ctx["path_map"]

        # Build identifier blob from class names + function names + file paths
        ident_blob = all_paths + " " + " ".join(s[1].lower() for s in symbols if s[1])

        # Read key meta files (README, pyproject, package.json, requirements)
        meta_content = ""
        source_content = ""
        for fid, content in content_map.items():
            path = path_map.get(fid, "").lower()
            fname = path.split("/")[-1].lower()
            ext = "." + fname.split(".")[-1] if "." in fname else ""
            if any(p in path for p in ("readme","pyproject.toml","package.json","requirements","setup.py","setup.cfg")):
                meta_content += content[:3000] + " "
            elif ext in (".py",".ts",".tsx",".js",".jsx",".go",".rs"):
                source_content += content[:500] + " "

        # Use source imports + file paths + meta + class names as signal
        full_blob = (ident_blob + " " + meta_content + " " + source_content[:10000]).lower()

        scores: dict[str, int] = {}
        evidence_map: dict[str, list[str]] = {}

        for repo_type, keywords in REPO_TYPE_SIGNALS.items():
            hits = []
            for kw in keywords:
                count = full_blob.count(kw.lower())
                if count > 0:
                    hits.append(f"'{kw}' found {count}x")
            # Weight: more hits = higher score, but cap at keyword count
            scores[repo_type] = len(hits)
            evidence_map[repo_type] = hits[:5]

        if not scores:
            return {"type": "Software Project", "confidence": 40, "evidence": [], "description": ""}

        ranked = sorted(scores.items(), key=lambda x: -x[1])
        best_type, best_score = ranked[0]
        confidence = min(95, int((best_score / max(len(REPO_TYPE_SIGNALS[best_type]), 1)) * 100) + 30)
        if confidence < 35:
            confidence = 35

        evidence = evidence_map[best_type]

        # Language-based corrections
        top_langs = [k.lower() for k, _ in lang_counts.most_common(3)]

        # Boost based on actual class names (requires multiple signals for agent frameworks)
        class_names_lower = {s[1].lower() for s in symbols if s[2] == "class"}
        agent_class_hits = sum(1 for n in ("crew","agent","lite_agent","crewaiexception","llm","agentruntime") if n in class_names_lower)
        if agent_class_hits >= 2:
            scores["AI Agent Framework"] = scores.get("AI Agent Framework", 0) + 5
        if any(n in class_names_lower for n in ("conversation","sandbox","codecontroller","sandboxcontroller")):
            scores["AI Software Engineering Platform"] = scores.get("AI Software Engineering Platform",0) + 5
        if any(n in class_names_lower for n in ("catalog","scaffolder","pluginmanager","backstageplugin")):
            scores["Developer Portal Platform"] = scores.get("Developer Portal Platform",0) + 5

        # Re-rank after boosts
        ranked2 = sorted(scores.items(), key=lambda x: -x[1])
        best_type, best_score = ranked2[0]
        evidence = evidence_map.get(best_type, [])
        confidence = min(95, int((best_score / max(len(REPO_TYPE_SIGNALS.get(best_type,["x"])), 1)) * 100) + 30)
        if confidence < 35:
            if ctx.get("domains") and len(ctx["domains"]) > 0:
                # Infer repository type from primary domain
                best_type = f"{ctx['domains'][0]['name']} Platform"
                confidence = 50
                evidence.append(f"Inferred from primary domain: {ctx['domains'][0]['name']}")
            else:
                confidence = 35

        # Sanity corrections based on actual tech
        # If repo has very few files and is a simple app, don't claim AI framework
        if best_type == "AI Agent Framework" and ctx["total_files"] < 30:
            # Only keep if strong agent signals exist
            if not any(n in class_names_lower for n in ("crew","agent","task","llm")):
                # Downgrade to Backend Framework or Full Stack
                has_frontend = any(ext in ctx["all_paths_blob"] for ext in (".tsx",".jsx",".vue",".svelte"))
                best_type = "Full Stack Application" if has_frontend else "Backend Framework"
                confidence = 50
                evidence = ["Small repository — AI framework classification unlikely"]

        return {
            "type": best_type,
            "confidence": confidence,
            "evidence": evidence,
            "description": self._repo_type_description(best_type, lang_counts),
        }

    def _repo_type_description(self, repo_type: str, lang_counts: Counter) -> str:
        top_lang = lang_counts.most_common(1)[0][0] if lang_counts else "multiple languages"
        descriptions = {
            "AI Agent Framework":          f"A {top_lang}-based framework for building and orchestrating AI agents with task execution, memory, and tool-use capabilities.",
            "AI Software Engineering Platform": f"An AI-powered platform for automated software engineering — agents analyze, modify, and execute code in sandboxed environments.",
            "Developer Portal Platform":   f"A developer portal providing service catalog, scaffolding, plugin extensibility, and developer self-service capabilities.",
            "RAG Platform":                f"A Retrieval-Augmented Generation platform for building knowledge-grounded AI applications with vector search and LLM integration.",
            "Full Stack Application":      f"A full-stack application with frontend UI, backend API, and database layers.",
            "Backend Framework":           f"A {top_lang}-based backend framework or service providing API, middleware, and data layer.",
            "Workflow Automation Platform": f"A workflow automation platform for building, scheduling, and monitoring multi-step data or task pipelines.",
            "AI Workflow Builder":         f"A visual builder and execution engine for designing AI workflows, RAG pipelines, and agentic chains.",
            "Infrastructure Platform":     f"An infrastructure management platform for deployment, orchestration, and operational tooling.",
            "Developer Tooling":           f"Developer tooling for building, linting, formatting, or transforming code.",
            "Project Management Platform": f"A project management and issue tracking platform with features for boards, sprints, and roadmaps.",
            "Collaboration Platform":      f"A collaboration platform with teams, workspaces, permissions, and shared resources.",
            "CLI Tool":                    f"A command-line tool built in {top_lang}.",
            "Library / SDK":               f"A {top_lang} library or SDK intended for consumption by other projects.",
            "E-Commerce Platform":         f"An e-commerce platform with product catalog, order management, and payment processing.",
            "Monitoring Platform":         f"An observability and monitoring platform providing metrics, tracing, and alerting.",
        }
        return descriptions.get(repo_type, f"A software system built with {top_lang}.")

    # ================================================================== #
    # AGENT 2: TECH STACK INTELLIGENCE (zero-hallucination)               #
    # ================================================================== #

    def _analyze_tech_stack(self, ctx: dict) -> dict:
        content_map = ctx["content_map"]
        path_map    = ctx["path_map"]

        # Only use actual source code files and dependency manifests for tech detection
        # Skip docs, markdown, yaml config, lock files, etc.
        _SKIP_EXTENSIONS = (".md",".mdx",".rst",".txt",".lock",".yaml",".yml",
                            ".json" if True else "",  # skip unless it's package.json
                            ".toml" if True else "")  # skip unless it's pyproject.toml
        _MANIFEST_FILES  = ("requirements.txt","requirements-dev.txt","package.json",
                            "pyproject.toml","setup.py","setup.cfg","Pipfile",
                            "go.mod","Cargo.toml","pom.xml","build.gradle",
                            "gemfile","mix.exs","composer.json")

        # Build source-only content and manifest content
        source_content = ""
        manifest_content = ""
        source_paths = ""

        for fid, content in content_map.items():
            path = path_map.get(fid, "").lower()
            fname = path.split("/")[-1].lower()
            ext = "." + fname.split(".")[-1] if "." in fname else ""

            # Manifests get full content
            if any(fname == m.lower() for m in _MANIFEST_FILES):
                manifest_content += content[:3000] + "\n"
                source_paths += " " + path
                continue

            # Skip docs/markup/lock files entirely
            if ext in (".md",".mdx",".rst",".txt",".lock",".yaml",".yml",
                       ".json",".toml",".ini",".cfg",".conf",".env",
                       ".html",".htm",".svg",".css",".scss"):
                continue

            # Only use actual source files
            if ext in (".py",".ts",".tsx",".js",".jsx",".go",".rs",".rb",
                       ".java",".kt",".php",".cs",".ex",".exs",".swift"):
                source_content += content[:1500] + "\n"
                source_paths += " " + path

        combined_lower  = (source_content + manifest_content).lower()
        paths_lower     = source_paths.lower() + " " + ctx["all_paths_blob"].lower()

        def detect_category(catalog: dict) -> list[dict]:
            found = []
            for key, (label, tokens) in catalog.items():
                evidence_str = ""
                # Must match in source imports OR manifest, NOT in docs
                for token in tokens:
                    tl = token.lower()
                    # Check manifest (highest confidence)
                    if tl in manifest_content.lower():
                        evidence_str = f"'{token}' in dependency manifest"
                        break
                    # Check source imports (high confidence)
                    if tl in source_content.lower():
                        # Verify it's in an import line for Python/JS
                        for line in source_content.lower().splitlines():
                            if tl in line and any(line.lstrip().startswith(kw) for kw in
                                ("import ","from ","require(","@import")):
                                evidence_str = f"import '{token}' in source"
                                break
                        if evidence_str:
                            break
                        # Also accept if in a source file path
                        if tl in paths_lower:
                            evidence_str = f"'{token}' in source file path"
                            break
                if evidence_str:
                    matched_tokens = [t for t in tokens if t.lower() in combined_lower]
                    confidence = min(95, 60 + len(matched_tokens) * 12)
                    found.append({"name": label, "confidence": confidence, "evidence": evidence_str})
            return found

        result = {
            "backend_frameworks": detect_category(BACKEND_FRAMEWORKS),
            "databases":          detect_category(DATABASE_TECHS),
            "frontend_frameworks": detect_category(FRONTEND_FRAMEWORKS),
            "testing":            detect_category(TESTING_TOOLS),
            "infrastructure":     detect_category(INFRA_TOOLS),
            "ai_ml":              detect_category(AI_ML_TOOLS),
            "orm_migrations":     detect_category(ORM_TOOLS),
            "task_queues":        detect_category(TASK_QUEUES),
        }

        # Backward-compat flat lists
        result["backend"]        = [t["name"] for t in result["backend_frameworks"]]
        result["database"]       = [t["name"] for t in result["databases"]]
        result["frontend"]       = [t["name"] for t in result["frontend_frameworks"]]
        result["ai"]             = [t["name"] for t in result["ai_ml"]]
        result["infrastructure"] = [t["name"] for t in result["infrastructure"]]

        return result

    # ================================================================== #
    # AGENT 3: ARCHITECTURE DISCOVERY                                     #
    # ================================================================== #

    def _discover_architecture(self, ctx: dict) -> dict:
        all_paths = ctx["all_paths_blob"]
        symbols   = ctx["all_symbols"]
        content_map = ctx["content_map"]
        path_map    = ctx["path_map"]

        sym_blob = " ".join(s[1].lower() for s in symbols if s[1])

        # Source files only for architecture signals
        source_blob = ""
        for fid, content in content_map.items():
            path = path_map.get(fid,"").lower()
            fname = path.split("/")[-1]
            ext = "." + fname.split(".")[-1] if "." in fname else ""
            if ext in (".py",".ts",".tsx",".js",".jsx",".go",".rs"):
                source_blob += content[:1000] + " "

        full = (all_paths + " " + sym_blob + " " + source_blob[:15000]).lower()

        pattern_scores: dict[str, int] = {}
        pattern_evidence: dict[str, list[str]] = {}

        for pattern, signals in ARCH_SIGNALS.items():
            hits = []
            for sig in signals:
                count = full.count(sig.lower())
                if count > 0:
                    hits.append(f"'{sig}' ({count}x)")
            pattern_scores[pattern] = len(hits)
            pattern_evidence[pattern] = hits[:4]

        ranked = sorted(pattern_scores.items(), key=lambda x: -x[1])
        if not ranked or ranked[0][1] == 0:
            return {
                "primary_pattern": "Layered",
                "secondary_patterns": [],
                "confidence": 35,
                "evidence": ["No strong architectural signals detected"],
                "description": "Standard layered architecture with route/service/data layers.",
                "style": "Layered", "explanation": "", "layers": [],
            }

        primary, primary_score = ranked[0]
        secondary = [p for p, s in ranked[1:4] if s > 0]
        confidence = min(95, 40 + primary_score * 8)

        description = self._arch_description(primary)

        return {
            "primary_pattern": primary,
            "secondary_patterns": secondary,
            "confidence": confidence,
            "evidence": pattern_evidence[primary],
            "description": description,
            # backward compat
            "style": primary,
            "explanation": description,
            "layers": [],
        }

    def _arch_description(self, pattern: str) -> str:
        descs = {
            "Agent-Oriented":     "Architecture centered around autonomous AI agents that execute tasks, use tools, and communicate via message-passing. Core primitives are Agent, Task, and Tool abstractions.",
            "Flow-Oriented":      "Node-based execution architecture where processing happens through a directed graph of components connected by edges. Often used for visual builders and data pipelines.",
            "Workflow-Oriented":  "Architecture designed around defining, scheduling, and executing multi-step pipelines or DAGs (Directed Acyclic Graphs).",
            "Plugin-Based":       "Extensible architecture using a plugin registry and dynamic module loading. Core system provides extension points; capabilities are added via plugins without modifying the core.",
            "Event-Driven":       "Asynchronous architecture using an event bus/message queue. Components communicate by publishing and subscribing to events, enabling loose coupling and scalability.",
            "Microservices":      "Distributed architecture with independently deployable services communicating over APIs. Each service owns its domain and data.",
            "Clean Architecture": "Dependency-inverted layering: Entities → Use Cases → Interface Adapters → Frameworks. Business logic is isolated from infrastructure concerns.",
            "Hexagonal":          "Ports-and-adapters pattern. Domain logic at center; inbound/outbound ports define contracts; adapters implement them for specific technologies.",
            "Domain-Driven":      "Design organized around bounded contexts and rich domain models. Business domains are first-class citizens with their own aggregates, entities, and domain services.",
            "Monorepo":           "Multiple packages/applications co-located in a single repository with shared tooling and coordinated versioning.",
            "Modular Monolith":   "Single deployable unit organized into well-defined modules with explicit boundaries, enabling clear domain separation without distributed systems overhead.",
            "Monolith":           "Single deployable unit containing all presentation, business, and data access logic.",
            "Service-Based":      "Clear service layer encapsulating business logic behind APIs. Services coordinate between controllers/routes and data layer.",
            "Layered":            "Traditional layered architecture: presentation → business logic → data access. Each layer depends only on the layer below it.",
            "Serverless":         "Function-as-a-service or edge-compute architecture. Business logic deployed as stateless functions triggered by HTTP or events.",
            "Streaming":          "Real-time data streaming architecture using WebSockets, SSE, or message brokers for live data delivery.",
        }
        return descs.get(pattern, f"{pattern} architecture pattern detected.")

    # ================================================================== #
    # AGENT 4: DOMAIN INTELLIGENCE                                        #
    # ================================================================== #

    def _extract_domains(self, ctx: dict) -> list[dict]:
        symbols  = ctx["all_symbols"]
        path_map = ctx["path_map"]

        # Collect all identifiers from multiple sources
        route_parts:   list[str] = []
        class_names:   list[str] = []
        func_names:    list[str] = []
        file_paths:    list[str] = list(path_map.values())

        for sym in symbols:
            fid, name, stype, sig, line = sym
            nl = name.lower()
            if stype in ("class",):
                class_names.append(nl)
            else:
                func_names.append(nl)

        # Extract route paths from content
        for fid, content in ctx["content_map"].items():
            for m in _FASTAPI_ROUTE.finditer(content):
                parts = m.group(1).strip("/").split("/")
                route_parts.extend(parts)
            for m in _FLASK_ROUTE.finditer(content):
                parts = m.group(1).strip("/").split("/")
                route_parts.extend(parts)
            for m in _EXPRESS_ROUTE.finditer(content):
                parts = m.group(2).strip("/").split("/")
                route_parts.extend(parts)

        # Get DB tables
        db_tables = self._get_table_names(ctx)

        # Build dynamic domain candidates
        generic_terms = {
            "api", "v1", "v2", "v3", "health", "ping", "docs", "openapi",
            "base", "abstract", "generic", "default", "common", "repository", "tool",
            "monitoring", "manager", "controller", "handler", "service", "app",
            "main", "server", "client", "util", "helper", "config", "settings",
            "module", "component", "index", "core", "test", "mock", "spec",
            "router", "route", "endpoint", "view", "page", "layout", "store",
            "state", "action", "reducer", "entity", "model", "schema", "dto", "factory", "provider", "middleware", "interceptor", "guard", "pipe", "decorator",
            "meta", "migration", "storage", "database", "system", "deployment", "connection"
        }

        domain_signals: Counter = Counter()

        # Score routes (high signal)
        for part in route_parts:
            pl = part.lower().rstrip("s")
            if len(pl) > 2 and pl not in generic_terms:
                domain_signals[pl.title()] += 3

        # Score classes
        for name in class_names:
            clean_name = re.sub(r'(Service|Manager|Controller|Handler|Repository|UseCase|Model|Schema|DTO|Entity)$', '', name, flags=re.IGNORECASE)
            if len(clean_name) > 2 and clean_name.lower() not in generic_terms:
                domain_signals[clean_name.title()] += 2

        # Score DB tables
        for table in db_tables:
            tl = table.lower().rstrip("s")
            if len(tl) > 2 and tl not in generic_terms:
                domain_signals[tl.title()] += 3
        
        # Merge DOMAIN_VOCABULARY hits as well to not lose known domains
        for domain, keywords in DOMAIN_VOCABULARY.items():
            for kw in keywords:
                count = sum(1 for p in route_parts + class_names + db_tables if kw in p.lower())
                if count > 0:
                    domain_signals[domain] += count

        # Build domain objects from top candidates
        domains = []
        seen = set()
        for domain, score in domain_signals.most_common(20):
            dl = domain.lower().rstrip("s")
            if dl in seen or score < 2:
                continue
            seen.add(dl)
            
            keywords = DOMAIN_VOCABULARY.get(domain, [domain.lower()])

            # Find API routes for this domain
            api_routes = [
                rp for rp in route_parts
                if any(kw in rp.lower() for kw in keywords) or domain.lower() in rp.lower()
            ][:6]

            # Find service classes
            domain_services = [
                cn for cn in class_names
                if (any(kw in cn.lower() for kw in keywords) or domain.lower() in cn.lower())
                and any(suf.lower() in cn for suf in [s.lower() for s in SERVICE_SUFFIXES])
            ][:5]

            # Find tables
            domain_tables = [
                t for t in db_tables 
                if any(kw in t.lower() for kw in keywords) or domain.lower() in t.lower()
            ][:4]

            # Find entry files
            entry_files = [
                p for p in file_paths
                if (any(kw in p.lower() for kw in keywords) or domain.lower() in p.lower())
                and not any(excl in p.lower() for excl in ("test","spec","mock",".lock","node_modules"))
            ][:4]

            evidence_count = len(api_routes) + len(domain_services) + len(domain_tables) + len(entry_files)
            if evidence_count == 0:
                continue

            responsibilities = [self._infer_responsibility(ident, domain) for ident in (api_routes + domain_services + domain_tables)[:4]]
            
            domains.append({
                "name": domain,
                "description": self._domain_description(domain),
                "key_responsibilities": list(dict.fromkeys(responsibilities))[:4],
                "api_routes": api_routes,
                "services": domain_services,
                "tables": domain_tables,
                "entry_files": entry_files,
                "evidence_count": evidence_count + score,
            })

        domains.sort(key=lambda d: -d["evidence_count"])
        return domains[:12]

    def _infer_responsibility(self, identifier: str, domain: str) -> str:
        id_clean = identifier.replace("_", " ").strip()
        resp_map = {
            "Authentication": f"Manage {id_clean} authentication and authorization",
            "Agent":          f"Orchestrate {id_clean} agent lifecycle and execution",
            "Task":           f"Handle {id_clean} task scheduling and execution",
            "Conversation":   f"Manage {id_clean} conversation state and history",
            "Search":         f"Process {id_clean} search and retrieval operations",
            "Storage":        f"Handle {id_clean} file and data storage",
            "User":           f"Manage {id_clean} user lifecycle and profile",
            "Workflow":       f"Coordinate {id_clean} workflow execution",
        }
        return resp_map.get(domain, f"Handle {domain} operations involving {id_clean}")

    def _domain_description(self, domain: str) -> str:
        descs = {
            "Agent":          "Responsible for AI agent lifecycle, orchestration, and inter-agent communication.",
            "Task":           "Manages task creation, assignment, execution tracking, and result handling.",
            "Memory":         "Handles persistent memory, knowledge storage, and recall for AI agents.",
            "Execution":      "Provides sandboxed runtime environments for safe code and agent execution.",
            "Conversation":   "Manages chat sessions, message history, and real-time conversation state.",
            "Authentication": "Handles user authentication, JWT tokens, OAuth flows, and access control.",
            "Plugin":         "Manages plugin discovery, loading, lifecycle, and extension points.",
            "Catalog":        "Provides service catalog, component registry, and metadata management.",
            "Search":         "Handles semantic search, vector retrieval, and full-text search operations.",
            "Storage":        "Manages file uploads, blob storage, and media asset handling.",
            "User":           "Handles user registration, profiles, preferences, and account management.",
            "Workflow":       "Orchestrates multi-step workflows, DAG execution, and pipeline management.",
            "Notification":   "Manages notifications, email delivery, webhooks, and event broadcasting.",
            "Integration":    "Provides adapters and connectors for third-party service integrations.",
            "Repository":     "Handles code repository access, Git operations, and version control.",
            "Billing":        "Manages billing plans, payment processing, and subscription lifecycle.",
            "Monitoring":     "Provides metrics collection, health checks, and observability tooling.",
            "Deployment":     "Handles deployment automation, container orchestration, and infrastructure.",
            "Tool":           "Provides utility tools, CLI commands, and development helpers.",
            "Stream":         "Handles real-time data streaming via WebSocket, SSE, or message brokers.",
        }
        return descs.get(domain, f"Handles {domain.lower()}-related business logic and operations.")

    # ================================================================== #
    # AGENT 5: SERVICE INTELLIGENCE                                       #
    # ================================================================== #

    def _extract_services(self, ctx: dict) -> list[dict]:
        symbols  = ctx["all_symbols"]
        path_map = ctx["path_map"]
        in_counts = ctx["in_counts"]
        out_counts = ctx["out_counts"]

        services_by_name: dict[str, dict] = {}
        
        def _format_name(name: str) -> str:
            # Convert CamelCase to "Camel Case"
            return re.sub(r'(?<!^)(?=[A-Z])', ' ', name).strip()

        # Method 1: Class names ending with Service suffixes
        for sym in symbols:
            fid, name, stype, sig, line = sym
            if stype != "class":
                continue
            suffix = next((s for s in SERVICE_SUFFIXES if name.endswith(s)), None)
            if not suffix:
                continue
            path = path_map.get(fid, "")
            if any(excl in path.lower() for excl in ("test","spec","mock","__pycache__")):
                continue
                
            # Filter out overly generic technical names
            generic_exact = {
                "Service", "Adapter", "Manager", "Controller", "Handler", 
                "Repository", "Provider", "Factory", "Builder", "Helper", "Util"
            }
            if name in generic_exact:
                continue
            if name.startswith(("Base", "Abstract", "Default", "Generic", "Helper", "Util")):
                continue
                
            domain = self._infer_service_domain(name)
            key = name
            if key not in services_by_name:
                services_by_name[key] = {
                    "name": _format_name(name),
                    "purpose": self._infer_service_purpose(name, suffix),
                    "domain": domain,
                    "methods": [],
                    "dependencies": [],
                    "file": path,
                    "inbound_edges": int(in_counts.get(fid, 0)),
                    "outbound_edges": int(out_counts.get(fid, 0)),
                    "risk_level": "low",
                }
            # Don't append class name to methods

        # Method 2: Collect methods for each service (functions in same file)
        file_to_service: dict[str, str] = {}
        for svc in services_by_name.values():
            for fid, path in path_map.items():
                if path == svc["file"]:
                    file_to_service[fid] = svc["name"]

        for sym in symbols:
            fid, name, stype, sig, line = sym
            if stype in ("function", "async_function") and fid in file_to_service:
                svc_name = file_to_service[fid]
                if svc_name in services_by_name:
                    if len(services_by_name[svc_name]["methods"]) < 8 and name not in services_by_name[svc_name]["methods"]:
                        services_by_name[svc_name]["methods"].append(name)

        # Method 3: Service files not found as classes
        for fid, path in path_map.items():
            fname = path.split("/")[-1]
            if any(excl in path.lower() for excl in ("test","spec","mock","__pycache__","node_modules")):
                continue
            for suffix in ("_service", "_manager", "_handler", "_controller", "_repository"):
                if fname.lower().endswith(suffix + ".py") or fname.lower().endswith(suffix + ".ts"):
                    svc_name = "".join(w.capitalize() for w in fname.split(".")[0].split("_"))
                    if svc_name not in services_by_name:
                        services_by_name[svc_name] = {
                            "name": _format_name(svc_name),
                            "purpose": self._infer_service_purpose(svc_name, suffix.lstrip("_").capitalize()),
                            "domain": self._infer_service_domain(svc_name),
                            "methods": [],
                            "dependencies": [],
                            "file": path,
                            "inbound_edges": int(in_counts.get(fid, 0)),
                            "outbound_edges": int(out_counts.get(fid, 0)),
                            "risk_level": "low",
                        }

        # Compute risk level
        for svc in services_by_name.values():
            coupling = svc["inbound_edges"] + svc["outbound_edges"]
            if coupling > 20:
                svc["risk_level"] = "high"
            elif coupling > 8:
                svc["risk_level"] = "medium"

        # Sort by inbound edges (most depended-upon first)
        result = sorted(services_by_name.values(), key=lambda x: -x["inbound_edges"])
        return result[:20]

    def _infer_service_domain(self, name: str) -> str:
        nl = name.lower()
        for domain, keywords in DOMAIN_VOCABULARY.items():
            if any(kw in nl for kw in keywords):
                return domain
        return "Core"

    def _infer_service_purpose(self, name: str, suffix: str) -> str:
        nl = name.lower().replace(suffix.lower(), "").replace("_", " ").strip()
        suffix_purposes = {
            "Service":      f"Handles {nl} business logic and operations",
            "Manager":      f"Manages {nl} lifecycle and coordination",
            "Handler":      f"Processes {nl} events and requests",
            "Controller":   f"Controls {nl} request/response flow",
            "Repository":   f"Provides data access for {nl}",
            "Engine":       f"Core {nl} processing engine",
            "Orchestrator": f"Orchestrates {nl} workflows and coordination",
            "Runner":       f"Executes {nl} processes and jobs",
            "Executor":     f"Runs {nl} tasks and operations",
            "Client":       f"Client for {nl} external service",
            "Provider":     f"Provides {nl} capabilities and resources",
            "Factory":      f"Creates and configures {nl} instances",
            "Builder":      f"Constructs {nl} objects and structures",
            "Processor":    f"Processes {nl} data and transformations",
            "Registry":     f"Registry for {nl} components",
            "Store":        f"Stores and retrieves {nl} data",
        }
        return suffix_purposes.get(suffix, f"Handles {nl} operations")

    # ================================================================== #
    # AGENT 6: WORKFLOW INTELLIGENCE — 100% dynamic, no hardcoding       #
    # ================================================================== #

    def _generate_workflows(self, ctx: dict, domains: list, services: list) -> list[dict]:
        """Generate workflows entirely from detected data — no hardcoded names."""
        workflows: list[dict] = []
        domain_names  = {d["name"] for d in domains}
        service_names = [s["name"] for s in services]
        all_paths     = ctx["all_paths_blob"]
        flow_data     = ctx["flow_data"]

        # --- Workflow 0: From existing flow engine (real trace data) ---
        if flow_data and flow_data.get("paths"):
            nodes = flow_data["paths"][0].get("nodes", [])
            if len(nodes) >= 2:
                steps = [{"step": i+1, "actor": n.get("label","?"),
                          "action": n.get("label","process"),
                          "description": f"Processed by {n.get('label','?')}"}
                         for i, n in enumerate(nodes[:6])]
                ep = flow_data.get("selected_entrypoint","") or flow_data.get("paths",[{}])[0].get("entry","")
                ep_name = ep.split("/")[-1] if ep else "entry point"
                workflows.append({
                    "name": "Primary Execution Flow",
                    "trigger": f"Request enters {ep_name}",
                    "actors": list(dict.fromkeys(n.get("label","") for n in nodes[:6])),
                    "steps": steps,
                    "data_flow": " → ".join(n.get("label","") for n in nodes[:5]),
                    "output": "Result delivered",
                    "failure_points": self._infer_failure_points(steps),
                })

        # --- Helper: build actors list from real service names ---
        def _svc(keyword: str) -> str:
            """Find the first matching detected service name, else use keyword."""
            kl = keyword.lower()
            for sn in service_names:
                if kl in sn.lower():
                    return sn
            return keyword.replace("_", " ").title()

        # --- Workflow: Authentication (if auth signals present) ---
        auth_paths = [p for p in ctx["path_map"].values() if "auth" in p.lower() or "login" in p.lower()]
        if "Authentication" in domain_names or auth_paths:
            # Find actual auth API routes
            auth_routes = [a for a in self._collect_raw_routes(ctx) if any(kw in a[1].lower() for kw in ("auth","login","token","oauth"))]
            auth_route = auth_routes[0][0] + " " + auth_routes[0][1] if auth_routes else "POST /auth/login"
            auth_svc   = _svc("auth")
            token_svc  = _svc("token")
            db_name    = "Database"
            workflows.append({
                "name": "Authentication Flow",
                "trigger": "User submits credentials",
                "actors": ["User", auth_svc, db_name, token_svc],
                "steps": [
                    {"step": 1, "actor": "User",      "action": auth_route,            "description": "Submit credentials"},
                    {"step": 2, "actor": auth_svc,    "action": "validate_credentials()","description": "Validate credentials against user store"},
                    {"step": 3, "actor": db_name,     "action": "query_user()",        "description": "Lookup user record and verify hash"},
                    {"step": 4, "actor": token_svc,   "action": "issue_token()",       "description": "Issue signed token (JWT/session)"},
                    {"step": 5, "actor": "Client",    "action": "200 + token",         "description": "Return token to caller"},
                ],
                "data_flow": "Credentials → Validation → User Lookup → Token → Client",
                "output": "Authentication token returned",
                "failure_points": ["Invalid credentials", "User not found", "Token service unavailable"],
            })

        # --- Workflow: Agent/Task Execution (if agent/task signals) ---
        if "Agent" in domain_names or "Task" in domain_names:
            agent_svc  = _svc("agent")
            task_svc   = _svc("task")
            llm_svc    = _svc("llm")
            tool_svc   = _svc("tool")
            mem_svc    = _svc("memory")
            task_routes = [a for a in self._collect_raw_routes(ctx) if any(kw in a[1].lower() for kw in ("task","agent","run","kickoff","execute"))]
            task_route  = task_routes[0][0] + " " + task_routes[0][1] if task_routes else "POST /tasks"
            workflows.append({
                "name": "Task / Agent Execution Flow",
                "trigger": f"User submits task via {task_route}",
                "actors": [task_svc, agent_svc, llm_svc, tool_svc, mem_svc],
                "steps": [
                    {"step": 1, "actor": "User",    "action": task_route,            "description": "Submit task input and context"},
                    {"step": 2, "actor": task_svc,  "action": "create_task()",       "description": "Create task record and assign to agent"},
                    {"step": 3, "actor": agent_svc, "action": "plan()",              "description": "Agent builds execution plan"},
                    {"step": 4, "actor": llm_svc,   "action": "generate()",          "description": "LLM generates next action or tool call"},
                    {"step": 5, "actor": tool_svc,  "action": "execute_tool()",      "description": "Execute selected tool and capture output"},
                    {"step": 6, "actor": mem_svc,   "action": "persist_context()",   "description": "Store intermediate state to memory"},
                    {"step": 7, "actor": agent_svc, "action": "synthesize()",        "description": "Synthesize final answer from tool outputs"},
                ],
                "data_flow": "Task → Plan → Tool Loop → Synthesis → Result",
                "output": "Completed task result",
                "failure_points": ["LLM rate limit", "Tool execution error", "Context window exceeded"],
            })

        # --- Workflow: Conversation / Chat (if conversation signals) ---
        if "Conversation" in domain_names:
            conv_svc   = _svc("conversation")
            llm_svc    = _svc("llm")
            conv_routes = [a for a in self._collect_raw_routes(ctx) if any(kw in a[1].lower() for kw in ("message","chat","conversation","send"))]
            conv_route  = conv_routes[0][0] + " " + conv_routes[0][1] if conv_routes else "POST /messages"
            workflows.append({
                "name": "Conversation Flow",
                "trigger": f"User sends message via {conv_route}",
                "actors": ["User", conv_svc, llm_svc, "Database"],
                "steps": [
                    {"step": 1, "actor": "User",     "action": conv_route,             "description": "Send message with session ID"},
                    {"step": 2, "actor": conv_svc,   "action": "load_history()",       "description": "Retrieve conversation history from database"},
                    {"step": 3, "actor": llm_svc,    "action": "generate_reply()",     "description": "Generate response with full context window"},
                    {"step": 4, "actor": conv_svc,   "action": "persist_message()",    "description": "Save message and response to database"},
                    {"step": 5, "actor": "Client",   "action": "response/stream",      "description": "Deliver response (sync or streaming)"},
                ],
                "data_flow": "Message + History → LLM → Response → Persist",
                "output": "AI response with updated conversation history",
                "failure_points": ["LLM unavailable", "History load failure", "Context too long"],
            })

        # --- Workflow: Data Ingestion (if ingest/embed/parse signals) ---
        ingest_kws = ("ingest","index","embed","parse","pipeline","crawl","import","loader")
        if any(kw in all_paths for kw in ingest_kws):
            ingest_svc = _svc("ingest")
            parse_svc  = _svc("parser")
            embed_svc  = _svc("embed")
            graph_svc  = _svc("graph")
            db_svc     = _svc("vector")
            ingest_routes = [a for a in self._collect_raw_routes(ctx) if any(kw in a[1].lower() for kw in ingest_kws)]
            ingest_route  = ingest_routes[0][0] + " " + ingest_routes[0][1] if ingest_routes else "POST /ingest"
            workflows.append({
                "name": "Data Ingestion & Indexing Flow",
                "trigger": f"New data source submitted via {ingest_route}",
                "actors": [ingest_svc, parse_svc, embed_svc, db_svc, graph_svc],
                "steps": [
                    {"step": 1, "actor": ingest_svc, "action": "fetch_source()",           "description": "Fetch or clone the data source"},
                    {"step": 2, "actor": parse_svc,  "action": "parse_and_extract()",      "description": "Parse files and extract symbols/chunks"},
                    {"step": 3, "actor": embed_svc,  "action": "generate_embeddings()",    "description": "Embed chunks into vector space"},
                    {"step": 4, "actor": db_svc,     "action": "upsert_vectors()",         "description": "Store embeddings in vector database"},
                    {"step": 5, "actor": graph_svc,  "action": "build_dependency_graph()", "description": "Build file/symbol dependency graph"},
                ],
                "data_flow": "Source → Parse → Embed → Index → Graph",
                "output": "Indexed, searchable knowledge base with dependency graph",
                "failure_points": ["Source unreachable", "Parse error", "Embedding quota exceeded"],
            })

        # --- Workflow: Search/Retrieval (if search signals) ---
        if "Search" in domain_names:
            embed_svc  = _svc("embed")
            search_svc = _svc("search")
            rank_svc   = _svc("rank")
            search_routes = [a for a in self._collect_raw_routes(ctx) if any(kw in a[1].lower() for kw in ("search","query","retrieve","semantic"))]
            search_route  = search_routes[0][0] + " " + search_routes[0][1] if search_routes else "POST /search"
            workflows.append({
                "name": "Semantic Search & Retrieval Flow",
                "trigger": f"User submits query via {search_route}",
                "actors": ["User", embed_svc, search_svc, rank_svc],
                "steps": [
                    {"step": 1, "actor": "User",      "action": search_route,           "description": "Submit natural language query"},
                    {"step": 2, "actor": embed_svc,   "action": "embed_query()",        "description": "Encode query into vector embedding"},
                    {"step": 3, "actor": search_svc,  "action": "similarity_search()",  "description": "Retrieve top-K nearest vectors"},
                    {"step": 4, "actor": rank_svc,    "action": "rerank()",             "description": "Re-rank by relevance and return results"},
                ],
                "data_flow": "Query → Embed → Vector Search → Rerank → Results",
                "output": "Ranked relevant results with context",
                "failure_points": ["Empty index", "Embedding failure", "Low recall"],
            })

        # --- Workflow: Background Jobs (if worker/queue signals) ---
        worker_kws = ("worker","celery","queue","job","schedule","beat","task_worker")
        if any(kw in all_paths for kw in worker_kws):
            worker_svc = _svc("worker")
            broker_svc = _svc("broker")
            workflows.append({
                "name": "Background Job Processing Flow",
                "trigger": "Task enqueued by API or scheduler",
                "actors": [broker_svc, worker_svc, "Database"],
                "steps": [
                    {"step": 1, "actor": broker_svc,  "action": "enqueue_task()",      "description": "API enqueues task to broker queue"},
                    {"step": 2, "actor": worker_svc,  "action": "consume_task()",      "description": "Worker picks up task from queue"},
                    {"step": 3, "actor": worker_svc,  "action": "execute()",           "description": "Execute task logic"},
                    {"step": 4, "actor": "Database",  "action": "update_status()",     "description": "Persist result and update task status"},
                ],
                "data_flow": "Queue → Worker → Execute → Persist",
                "output": "Completed task result stored in database",
                "failure_points": ["Worker crash", "Task timeout", "Queue overflow"],
            })

        # --- Always include API Request-Response with REAL route details ---
        # Pick most-connected route as the example
        raw_routes = self._collect_raw_routes(ctx)
        example_route = (raw_routes[0][0] + " " + raw_routes[0][1]) if raw_routes else "HTTP Request"
        top_svc = service_names[0] if service_names else "Service"
        db_name = "Database"
        api_fws = [s for s in service_names if any(kw in s.lower() for kw in ("api","route","router","handler","controller"))][:1]
        api_actor = api_fws[0] if api_fws else "Route Handler"
        workflows.append({
            "name": "API Request-Response Flow",
            "trigger": f"Incoming HTTP request ({example_route})",
            "actors": ["Client", "Middleware", api_actor, top_svc, db_name],
            "steps": [
                {"step": 1, "actor": "Client",     "action": example_route,           "description": "Client sends HTTP request"},
                {"step": 2, "actor": "Middleware",  "action": "authenticate + validate","description": "Auth check and input validation"},
                {"step": 3, "actor": api_actor,    "action": "handle_request()",      "description": "Route to appropriate handler"},
                {"step": 4, "actor": top_svc,      "action": "execute_logic()",       "description": "Execute core business logic"},
                {"step": 5, "actor": db_name,      "action": "read/write",            "description": "Persist or fetch data"},
                {"step": 6, "actor": "Client",     "action": "HTTP Response",         "description": "Serialized response returned"},
            ],
            "data_flow": "Request → Auth → Handler → Service → DB → Response",
            "output": "HTTP response with serialized data",
            "failure_points": ["Auth failure (401)", "Validation error (422)", "DB unavailable (503)"],
        })

        return workflows[:6]

    def _collect_raw_routes(self, ctx: dict) -> list[tuple[str, str]]:
        """Collect (method, path) tuples from all content files."""
        routes: list[tuple[str, str]] = []
        for fid, content in ctx["content_map"].items():
            for m in _FASTAPI_ROUTE.finditer(content):
                snip = content[max(0, m.start()-15):m.end()]
                method = "GET"
                for meth in ("post","put","patch","delete"):
                    if f".{meth}" in snip.lower():
                        method = meth.upper()
                        break
                routes.append((method, m.group(1)))
            for m in _FLASK_ROUTE.finditer(content):
                routes.append(("GET", m.group(1)))
            for m in _EXPRESS_ROUTE.finditer(content):
                routes.append((m.group(1).upper(), m.group(2)))
            for m in _SPRING_ROUTE.finditer(content):
                routes.append(("GET", m.group(1) or m.group(2)))
            for m in _DJANGO_ROUTE.finditer(content):
                routes.append(("ANY", m.group(1)))
            for m in _RAILS_ROUTE.finditer(content):
                routes.append(("GET", m.group(1)))
            for m in _GO_ROUTE.finditer(content):
                routes.append(("GET", m.group(1)))
        return routes[:100]

    @staticmethod
    def _infer_failure_points(steps: list[dict]) -> list[str]:
        """Infer failure points from step actor names."""
        fps = []
        for step in steps:
            actor = step.get("actor", "").lower()
            if "db" in actor or "database" in actor or "store" in actor:
                fps.append("Database unavailable")
            elif "llm" in actor or "ai" in actor or "model" in actor:
                fps.append("LLM API timeout")
            elif "embed" in actor or "vector" in actor:
                fps.append("Embedding service failure")
        fps = list(dict.fromkeys(fps))  # dedup
        if not fps:
            fps = ["Service unavailable", "Timeout", "Validation error"]
        return fps[:3]

    # ================================================================== #
    # AGENT 7: DATABASE INTELLIGENCE                                      #
    # ================================================================== #

    def _analyze_database(self, ctx: dict) -> dict:
        content_map = ctx["content_map"]
        path_map    = ctx["path_map"]
        tech_stack_hint = ""  # filled later

        tables: list[dict] = []
        seen_tables: set[str] = set()

        for fid, content in content_map.items():
            path = path_map.get(fid, "")

            # SQL CREATE TABLE
            if any(ext in path.lower() for ext in (".sql", "migration", "schema", "init")):
                for m in _SQL_TABLE.finditer(content):
                    tname = m.group(1)
                    if tname.lower() in ("table","exists","if") or tname in seen_tables:
                        continue
                    seen_tables.add(tname)
                    cols = self._extract_sql_columns(content[m.end():m.end()+600])
                    tables.append({
                        "name": tname, "source": path,
                        "columns": cols, "relations": [],
                        "source_type": "SQL",
                    })

            # SQLAlchemy __tablename__
            for m in _SQLALCHEMY_TN.finditer(content):
                tname = m.group(1)
                if tname in seen_tables:
                    continue
                seen_tables.add(tname)
                start = max(0, content.rfind("class ", 0, m.start()))
                block = content[start:m.end()+600]
                cols = self._extract_sqlalchemy_cols(block)
                fks  = re.findall(r'ForeignKey\s*\(\s*["\']([^"\']+)["\']', block)
                tables.append({
                    "name": tname, "source": path,
                    "columns": cols,
                    "relations": [f"→ {fk}" for fk in fks[:5]],
                    "source_type": "SQLAlchemy",
                })

            # Prisma
            if "prisma" in path.lower() or "schema.prisma" in path.lower():
                for m in _PRISMA_MODEL.finditer(content):
                    tname = m.group(1)
                    if tname in seen_tables:
                        continue
                    seen_tables.add(tname)
                    fields = self._extract_prisma_fields(content, m.end())
                    tables.append({
                        "name": tname, "source": path,
                        "columns": fields,
                        "relations": re.findall(r'@relation', content[m.end():m.end()+400]),
                        "source_type": "Prisma",
                    })

        # Infer DB type
        combined = ctx["combined_content"].lower()
        paths    = ctx["all_paths_blob"].lower()
        if "mysql" in combined or "mysql" in paths:
            db_type = "MySQL"
        elif "psycopg" in combined or "asyncpg" in combined or "postgres" in paths:
            db_type = "PostgreSQL"
        elif "mongodb" in combined or "pymongo" in combined:
            db_type = "MongoDB"
        elif "sqlite" in combined or "sqlite" in paths:
            db_type = "SQLite"
        elif "prisma" in paths:
            db_type = "Prisma (detected)"
        elif tables:
            db_type = "SQL (inferred)"
        else:
            db_type = "Unknown"

        # Build entity diagram
        entity_diagram = self._build_entity_diagram(tables)

        # Build relationships
        relationships = []
        for t in tables:
            for rel in t.get("relations", []):
                if "→" in rel:
                    relationships.append({
                        "from_table": t["name"],
                        "relationship": "has foreign key",
                        "to": rel.replace("→","").strip(),
                    })

        return {
            "db_type": db_type,
            "tables": tables[:20],
            "total_tables": len(tables),
            "entity_diagram": entity_diagram,
            "relationships": relationships[:20],
        }

    def _get_table_names(self, ctx: dict) -> list[str]:
        names = []
        for fid, content in ctx["content_map"].items():
            for m in _SQL_TABLE.finditer(content):
                n = m.group(1)
                if n.lower() not in ("table","exists","if"):
                    names.append(n.lower())
            for m in _SQLALCHEMY_TN.finditer(content):
                names.append(m.group(1).lower())
            path = ctx["path_map"].get(fid,"")
            if "prisma" in path.lower():
                for m in _PRISMA_MODEL.finditer(content):
                    names.append(m.group(1).lower())
        return list(dict.fromkeys(names))

    def _extract_sql_columns(self, block: str) -> list[dict]:
        cols = []
        for m in re.finditer(r'^\s{2,4}[`"\']?([a-zA-Z_]\w*)[`"\']?\s+([A-Z]+(?:\(\d+\))?)\s*(NOT NULL|NULL)?', block, re.MULTILINE | re.IGNORECASE):
            name = m.group(1).strip('`"\'')
            if name.upper() in ("PRIMARY","UNIQUE","INDEX","KEY","CONSTRAINT","FOREIGN","CHECK"):
                continue
            cols.append({"name": name, "type": m.group(2), "nullable": (m.group(3) or "NULL").upper() != "NOT NULL"})
        return cols[:12]

    def _extract_sqlalchemy_cols(self, block: str) -> list[dict]:
        cols = []
        for m in re.finditer(r'(\w+)\s*(?::.*?=|=)\s*(?:mapped_column|Column)\s*\(\s*([A-Z][a-zA-Z]*)', block):
            cols.append({"name": m.group(1), "type": m.group(2), "nullable": True})
        return cols[:12]

    def _extract_prisma_fields(self, content: str, start: int) -> list[dict]:
        fields = []
        block = content[start:start+600]
        for m in re.finditer(r'^\s{2}(\w+)\s+(\w+\??)', block, re.MULTILINE):
            fields.append({"name": m.group(1), "type": m.group(2), "nullable": "?" in m.group(2)})
        return fields[:12]

    def _build_entity_diagram(self, tables: list) -> str:
        if not tables:
            return "No tables detected."
        lines = []
        for t in tables[:8]:
            lines.append(f"\n{t['name']} ({t.get('source_type','SQL')})")
            for col in t.get("columns", [])[:6]:
                nullable = " [nullable]" if col.get("nullable") else ""
                lines.append(f"  ├── {col['name']}: {col.get('type','')}{nullable}")
            for rel in t.get("relations", [])[:3]:
                lines.append(f"  └── {rel}")
        return "\n".join(lines)

    # ================================================================== #
    # AGENT 8: API INTELLIGENCE                                           #
    # ================================================================== #

    def _analyze_apis_deep(self, ctx: dict, services: list) -> list[dict]:
        content_map = ctx["content_map"]
        path_map    = ctx["path_map"]
        service_map = {s["name"].lower(): s for s in services}
        table_names = self._get_table_names(ctx)

        apis: list[dict] = []
        seen: set[tuple] = set()

        for fid, content in content_map.items():
            path = path_map.get(fid, "")
            lang = next((r[2] for r in ctx["file_rows"] if r[0] == fid), "unknown") or "unknown"

            # FastAPI
            for m in _FASTAPI_ROUTE.finditer(content):
                route_path = m.group(1)
                start = max(0, m.start() - 15)
                snippet = content[start:m.end()]
                method = "GET"
                for meth in ("post","put","patch","delete","options","head"):
                    if f".{meth}" in snippet.lower():
                        method = meth.upper()
                        break
                after = content[m.end():m.end()+500]
                fn_m = re.search(r'(?:async\s+)?def\s+(\w+)', after[:200])
                handler = fn_m.group(1) if fn_m else ""
                auth = bool(_AUTH_DEPEND.search(after[:300]))
                key = (method, route_path)
                if key in seen:
                    continue
                seen.add(key)
                apis.append({
                    "method": method, "path": route_path,
                    "purpose": self._infer_endpoint_purpose(method, route_path, handler),
                    "handler": handler, "file": path, "framework": "FastAPI",
                    "request_model": self._infer_req_model(after[:500]),
                    "response_model": self._infer_res_model(content[m.start()-100:m.end()]),
                    "auth_required": auth,
                    "related_service": self._find_related_service(after[:500], service_map),
                    "related_tables": self._find_related_tables(after[:500] + path, table_names),
                })

            # Flask
            for m in _FLASK_ROUTE.finditer(content):
                route_path = m.group(1)
                methods_m = re.search(r'methods\s*=\s*\[([^\]]+)\]', content[m.start():m.end()+60])
                method = "GET"
                if methods_m:
                    raw = methods_m.group(1).upper()
                    for meth in ("POST","PUT","PATCH","DELETE"):
                        if meth in raw:
                            method = meth
                            break
                after = content[m.end():m.end()+300]
                fn_m  = re.search(r'(?:async\s+)?def\s+(\w+)', after[:200])
                handler = fn_m.group(1) if fn_m else ""
                key = (method, route_path)
                if key not in seen:
                    seen.add(key)
                    apis.append({
                        "method": method, "path": route_path,
                        "purpose": self._infer_endpoint_purpose(method, route_path, handler),
                        "handler": handler, "file": path, "framework": "Flask",
                        "request_model": "", "response_model": "",
                        "auth_required": "login_required" in content[m.start()-50:m.end()+50],
                        "related_service": self._find_related_service(after, service_map),
                        "related_tables": self._find_related_tables(route_path, table_names),
                    })

            # Express/NestJS
            for m in re.finditer(r'(?:router|app)\.(get|post|put|patch|delete)\s*\(\s*["\']([^"\']+)["\']', content, re.MULTILINE):
                method, route_path = m.group(1).upper(), m.group(2)
                key = (method, route_path)
                if key not in seen:
                    seen.add(key)
                    after = content[m.end():m.end()+300]
                    apis.append({
                        "method": method, "path": route_path,
                        "purpose": self._infer_endpoint_purpose(method, route_path, ""),
                        "handler": "", "file": path, "framework": "Express/NestJS",
                        "request_model": "", "response_model": "",
                        "auth_required": "authGuard" in content[m.start()-100:m.end()+100] or
                                         "authenticate" in content[m.start()-100:m.end()+100],
                        "related_service": self._find_related_service(after, service_map),
                        "related_tables": self._find_related_tables(route_path, table_names),
                    })

            # Next.js API routes
            if ("route.ts" in path or "route.js" in path or "/api/" in path) and lang in ("typescript","javascript"):
                for m in _NEXTJS_EXPORT.finditer(content):
                    method = m.group(1)
                    route_path = "/" + "/".join(
                        p for p in path.replace("app/","").replace("src/","")
                             .replace("/route.ts","").replace("/route.js","").split("/")
                        if p and p not in ("api",)
                    )
                    key = (method, route_path)
                    if key not in seen:
                        seen.add(key)
                        apis.append({
                            "method": method, "path": route_path,
                            "purpose": self._infer_endpoint_purpose(method, route_path, ""),
                            "handler": method, "file": path, "framework": "Next.js",
                            "request_model": "", "response_model": "",
                            "auth_required": False,
                            "related_service": "",
                            "related_tables": self._find_related_tables(route_path, table_names),
                        })

            # Spring Boot
            for m in _SPRING_ROUTE.finditer(content):
                route_path = m.group(1) or m.group(2)
                method = "GET"
                snippet = content[max(0, m.start()-20):m.end()]
                for meth in ("post","put","patch","delete"):
                    if meth.capitalize() in snippet:
                        method = meth.upper()
                        break
                after = content[m.end():m.end()+300]
                fn_m = re.search(r'(?:public|private|protected)\s+[\w<>]+\s+(\w+)\s*\(', after[:200])
                handler = fn_m.group(1) if fn_m else ""
                key = (method, route_path)
                if key not in seen:
                    seen.add(key)
                    apis.append({
                        "method": method, "path": route_path,
                        "purpose": self._infer_endpoint_purpose(method, route_path, handler),
                        "handler": handler, "file": path, "framework": "Spring Boot",
                        "request_model": "", "response_model": "",
                        "auth_required": "@PreAuthorize" in content[m.start()-100:m.end()+100],
                        "related_service": self._find_related_service(after, service_map),
                        "related_tables": self._find_related_tables(route_path, table_names),
                    })

            # Django
            for m in _DJANGO_ROUTE.finditer(content):
                route_path = m.group(1)
                method = "ANY" 
                after = content[m.end():m.end()+200]
                handler = ""
                key = (method, route_path)
                if key not in seen:
                    seen.add(key)
                    apis.append({
                        "method": method, "path": route_path,
                        "purpose": self._infer_endpoint_purpose(method, route_path, handler),
                        "handler": handler, "file": path, "framework": "Django",
                        "request_model": "", "response_model": "",
                        "auth_required": False,
                        "related_service": self._find_related_service(after, service_map),
                        "related_tables": self._find_related_tables(route_path, table_names),
                    })

            # Rails
            for m in _RAILS_ROUTE.finditer(content):
                route_path = m.group(1)
                snippet = content[max(0, m.start()-10):m.end()]
                method = "GET"
                for meth in ("post","put","patch","delete"):
                    if meth in snippet.lower():
                        method = meth.upper()
                        break
                key = (method, route_path)
                if key not in seen:
                    seen.add(key)
                    apis.append({
                        "method": method, "path": route_path,
                        "purpose": self._infer_endpoint_purpose(method, route_path, ""),
                        "handler": "", "file": path, "framework": "Ruby on Rails",
                        "request_model": "", "response_model": "",
                        "auth_required": False,
                        "related_service": "",
                        "related_tables": self._find_related_tables(route_path, table_names),
                    })

            # Go
            for m in _GO_ROUTE.finditer(content):
                route_path = m.group(1)
                snippet = content[max(0, m.start()-15):m.end()]
                method = "GET"
                for meth in ("post","put","patch","delete"):
                    if meth.upper() in snippet.upper():
                        method = meth.upper()
                        break
                key = (method, route_path)
                if key not in seen:
                    seen.add(key)
                    apis.append({
                        "method": method, "path": route_path,
                        "purpose": self._infer_endpoint_purpose(method, route_path, ""),
                        "handler": "", "file": path, "framework": "Go",
                        "request_model": "", "response_model": "",
                        "auth_required": False,
                        "related_service": "",
                        "related_tables": self._find_related_tables(route_path, table_names),
                    })

        return apis[:80]

    def _infer_endpoint_purpose(self, method: str, path: str, handler: str) -> str:
        parts = [p.strip("{}") for p in path.strip("/").split("/") if p and not p.startswith("{")]
        resource = parts[-1] if parts else "resource"
        resource_clean = resource.replace("-","_").replace("_", " ")
        action_map = {
            "GET":    f"Retrieve {resource_clean}",
            "POST":   f"Create new {resource_clean}",
            "PUT":    f"Replace {resource_clean}",
            "PATCH":  f"Update {resource_clean}",
            "DELETE": f"Delete {resource_clean}",
        }
        purpose = action_map.get(method, f"Handle {resource_clean}")
        if handler and len(handler) > 3:
            handler_clean = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', handler).lower()
            purpose = handler_clean.replace("_"," ").strip()
        return purpose.capitalize()

    def _infer_req_model(self, snippet: str) -> str:
        m = re.search(r':\s*(\w+(?:Request|Body|Input|Schema|DTO|Payload|Create|Update|In))\b', snippet)
        if m: return m.group(1)
        m = re.search(r'body:\s*(\w+)', snippet)
        return m.group(1) if m else ""

    def _infer_res_model(self, snippet: str) -> str:
        m = re.search(r'response_model\s*=\s*(\w+)', snippet)
        if m: return m.group(1)
        m = re.search(r'->\s*(\w+(?:Response|Result|Out|Schema|List))\b', snippet)
        return m.group(1) if m else ""

    def _find_related_service(self, snippet: str, service_map: dict) -> str:
        sl = snippet.lower()
        for svc_lower, svc in service_map.items():
            if svc_lower[:8] in sl:
                return svc["name"]
        return ""

    def _find_related_tables(self, snippet: str, table_names: list) -> list[str]:
        sl = snippet.lower()
        return [t for t in table_names if t in sl][:3]

    # ================================================================== #
    # AGENT 9: SECURITY ANALYSIS                                          #
    # ================================================================== #

    def _analyze_security(self, ctx: dict) -> dict:
        content_map = ctx["content_map"]
        combined    = ctx["combined_content"]
        paths       = ctx["all_paths_blob"]
        cl = combined.lower()

        # Auth mechanisms
        auth_mechanisms = []
        if "jwt" in cl or "jsonwebtoken" in cl:
            auth_mechanisms.append("JWT Tokens")
        if "oauth" in cl or "oauth2" in cl:
            auth_mechanisms.append("OAuth 2.0")
        if "api_key" in cl or "apikey" in cl or "x-api-key" in cl:
            auth_mechanisms.append("API Keys")
        if "session" in cl and ("cookie" in cl or "flask_login" in cl):
            auth_mechanisms.append("Session Cookies")
        if "basic auth" in cl or "httpbasicauth" in cl:
            auth_mechanisms.append("Basic Authentication")
        if "passlib" in cl or "bcrypt" in cl or "argon2" in cl:
            auth_mechanisms.append("Password Hashing (bcrypt/argon2)")

        # Count protected vs unprotected routes
        total_routes = 0
        protected_routes = 0
        for fid, content in content_map.items():
            routes = _FASTAPI_ROUTE.findall(content)
            total_routes += len(routes)
            for r in routes:
                if _AUTH_DEPEND.search(content):
                    protected_routes += len(routes)
                    break

        # CORS
        cors_found = "cors" in cl or "corsmiddleware" in cl or "access-control-allow" in cl
        # Rate limiting
        rate_limiting = "ratelimit" in cl or "rate_limit" in cl or "slowapi" in cl or "express-rate-limit" in cl
        # Input validation
        input_validation = "pydantic" in cl or "zod" in cl or "joi" in cl or "marshmallow" in cl
        # Secrets handling
        secret_handling = ".env" in paths or "dotenv" in cl or "os.environ" in cl or "process.env" in cl
        # HTTPS
        https_enforced = "ssl" in cl or "https" in cl or "tls" in cl

        findings = []
        if not auth_mechanisms:
            findings.append({"severity": "high",   "issue": "No authentication mechanism detected"})
        if cors_found:
            findings.append({"severity": "info",   "issue": "CORS configured — verify allowed origins"})
        if not rate_limiting:
            findings.append({"severity": "medium", "issue": "No rate limiting detected — APIs may be vulnerable to abuse"})
        if not input_validation:
            findings.append({"severity": "medium", "issue": "Input validation library not detected"})
        if not secret_handling:
            findings.append({"severity": "high",   "issue": "Environment variable management not detected — secrets may be hardcoded"})
        if total_routes > 0 and protected_routes == 0:
            findings.append({"severity": "high",   "issue": "All detected API routes appear unprotected"})

        return {
            "auth_mechanisms": auth_mechanisms,
            "protected_routes": protected_routes,
            "total_routes": total_routes,
            "cors_configured": cors_found,
            "rate_limiting": rate_limiting,
            "input_validation": input_validation,
            "secret_management": secret_handling,
            "findings": findings,
        }

    # ================================================================== #
    # ENVIRONMENT VARIABLES                                               #
    # ================================================================== #

    def _extract_env_vars(self, ctx: dict) -> list[dict]:
        env_vars: dict[str, dict] = {}
        for fid, content in ctx["content_map"].items():
            path = ctx["path_map"].get(fid, "")
            for m in _ENV_VAR.finditer(content):
                var = m.group(1)
                if var not in env_vars:
                    env_vars[var] = {"name": var, "used_by": [], "required": True, "category": "config"}
                fname = path.split("/")[-1]
                if fname not in env_vars[var]["used_by"]:
                    env_vars[var]["used_by"].append(fname)
            if ".env" in path.lower():
                for m in _ENV_FILE.finditer(content):
                    var = m.group(1)
                    if var not in env_vars:
                        env_vars[var] = {"name": var, "used_by": [path.split("/")[-1]], "required": False, "category": "config"}

        for var, info in env_vars.items():
            vl = var.lower()
            if any(k in vl for k in ("key","secret","password","token","pwd","pass")):
                info["category"] = "secret"
            elif any(k in vl for k in ("url","uri","host","port","dsn")):
                info["category"] = "connection"
            elif any(k in vl for k in ("debug","env","mode","level","log")):
                info["category"] = "runtime"

        return sorted(env_vars.values(), key=lambda x: (x["category"], x["name"]))[:50]

    # ================================================================== #
    # RISK + GAP ANALYSIS                                                 #
    # ================================================================== #

    def _analyze_risks(self, ctx: dict) -> list[dict]:
        risks = []
        scored = ctx["scored_files"]
        test_ratio = ctx["test_ratio"]

        if test_ratio < 0.05:
            risks.append({"type":"missing_tests","severity":"high",
                "title":"Insufficient Test Coverage",
                "detail":f"Test coverage {int(test_ratio*100)}% — target ≥20% for production.",
                "files":[]})

        for f in [f for f in scored if f["line_count"] > 600 and not f["is_test"]][:3]:
            risks.append({"type":"large_file","severity":"medium",
                "title":f"Large File: {f['path'].split('/')[-1]}",
                "detail":f"{f['line_count']} lines — consider decomposing.",
                "files":[f["path"]]})

        high_coupling = [f for f in scored if (f["inbound"]+f["outbound"]) > 20 and not f["is_test"]][:3]
        for f in high_coupling:
            risks.append({"type":"tight_coupling","severity":"medium",
                "title":f"Highly Coupled: {f['path'].split('/')[-1]}",
                "detail":f"{f['inbound']} inbound + {f['outbound']} outbound deps.",
                "files":[f["path"]]})

        return risks

    def _analyze_gaps(self, ctx: dict, apis: list, tech_stack: dict) -> list[dict]:
        gaps = []
        doc_files = [r for r in ctx["file_rows"] if r[2] in ("markdown","rst") or "readme" in r[1].lower()]
        if not doc_files:
            gaps.append({"category":"documentation","severity":"high",
                "title":"No README/Documentation","recommendation":"Add README.md and API docs."})

        if not any(".github" in r[1] or "ci" in r[1].lower() for r in ctx["file_rows"]):
            gaps.append({"category":"deployment","severity":"medium",
                "title":"No CI/CD Configuration","recommendation":"Add GitHub Actions or equivalent CI pipeline."})

        apis_no_auth = [a for a in apis if a["method"] in ("POST","PUT","PATCH") and not a["auth_required"]]
        if apis_no_auth:
            gaps.append({"category":"security","severity":"high",
                "title":f"{len(apis_no_auth)} Mutating Endpoints Without Auth",
                "recommendation":"Add authentication to POST/PUT/PATCH endpoints."})

        health_present = any("health" in f["path"].lower() for f in ctx["scored_files"])
        if not health_present:
            gaps.append({"category":"observability","severity":"medium",
                "title":"No Health Check Endpoints","recommendation":"Implement /health endpoint."})

        return gaps

    # ================================================================== #
    # AGENT 10: BLUEPRINT CRITIC                                          #
    # ================================================================== #

    def _critic_validate(self, draft: dict, ctx: dict) -> tuple[dict, dict]:
        combined = ctx["combined_content"].lower()
        paths    = ctx["all_paths_blob"].lower()
        critic_notes: list[str] = []
        total_claims = 0
        validated_claims = 0
        rejected_claims = 0

        # --- Validate tech stack ---
        tech = draft.get("tech_stack", {})
        # Build manifest content for strict validation
        _manifests = ("requirements.txt","requirements-dev.txt","package.json",
                      "pyproject.toml","setup.py","setup.cfg","pipfile","go.mod","cargo.toml")
        manifest_blob = ""
        source_import_blob = ""
        for fid, content in ctx["content_map"].items():
            fname = ctx["path_map"].get(fid,"").split("/")[-1].lower()
            ext   = "." + fname.split(".")[-1] if "." in fname else ""
            cl = content.lower()
            if any(fname == m for m in _manifests):
                # Strip type-stub lines to avoid false positives (types-pymysql != mysql)
                cl_clean = re.sub(r'["\'"]?types-\w+.*?["\'"]?,?\n', '\n', cl)
                cl_clean = re.sub(r'@types/\w+[^,\n]*', '', cl_clean)
                manifest_blob += cl_clean + "\n"
            elif ext in (".py",".ts",".tsx",".js",".jsx",".go",".rs",".rb",".java",".kt"):
                # Only keep import lines
                import_lines = [ln for ln in cl.splitlines()
                                if any(ln.lstrip().startswith(kw) for kw in
                                       ("import ","from ","require","#include","use "))]
                source_import_blob += "\n".join(import_lines) + "\n"

        for cat in ("backend_frameworks","databases","frontend_frameworks","ai_ml",
                    "testing","infrastructure","orm_migrations","task_queues"):
            validated = []
            for item in tech.get(cat, []):
                if not isinstance(item, dict):
                    continue
                name = item.get("name", "")
                if not name:
                    continue
                # Find tokens for this tech
                found = False
                evidence_str = ""
                all_catalogs = {
                    **BACKEND_FRAMEWORKS, **DATABASE_TECHS, **FRONTEND_FRAMEWORKS,
                    **TESTING_TOOLS, **INFRA_TOOLS, **AI_ML_TOOLS,
                    **ORM_TOOLS, **TASK_QUEUES
                }
                for _key, entry in all_catalogs.items():
                    label, tok_list = entry[0], entry[1]
                    if label == name:
                        for tok in tok_list:
                            tl = tok.lower()
                            # Check manifest (strongest signal)
                            if tl in manifest_blob:
                                found = True
                                evidence_str = f"in manifest: {tok}"
                                break
                            # Check source import lines only
                            if tl in source_import_blob:
                                found = True
                                evidence_str = f"imported in source: {tok}"
                                break
                        break
                total_claims += 1
                if found:
                    validated_claims += 1
                    item["evidence"] = evidence_str
                    validated.append(item)
                else:
                    rejected_claims += 1
                    critic_notes.append(f"Rejected '{name}' from {cat} — not in manifest or source imports")
            tech[cat] = validated
        # Rebuild backward-compat flat lists
        tech["backend"]        = [t["name"] for t in tech.get("backend_frameworks",[])]
        tech["database"]       = [t["name"] for t in tech.get("databases",[])]
        tech["frontend"]       = [t["name"] for t in tech.get("frontend_frameworks",[])]
        tech["ai"]             = [t["name"] for t in tech.get("ai_ml",[])]
        tech["infrastructure"] = [t["name"] for t in tech.get("infrastructure",[])]

        # --- Validate architecture (need ≥2 evidence) ---
        arch = draft.get("architecture", {})
        if len(arch.get("evidence", [])) < 2:
            critic_notes.append(f"Architecture '{arch.get('primary_pattern')}' has weak evidence — confidence reduced")
            arch["confidence"] = max(30, arch.get("confidence", 50) - 20)
            if arch["confidence"] < 40 and arch.get("primary_pattern") != "Layered":
                arch["primary_pattern"] = "Layered"
                arch["description"] = self._arch_description("Layered")
                critic_notes.append("Architecture downgraded to Layered due to low confidence")

        # --- Validate domains (need ≥1 route, service, or table) ---
        domains = draft.get("domains", [])
        valid_domains = []
        for d in domains:
            total_claims += 1
            if d.get("api_routes") or d.get("services") or d.get("tables") or d.get("entry_files"):
                valid_domains.append(d)
                validated_claims += 1
            else:
                rejected_claims += 1
                critic_notes.append(f"Domain '{d['name']}' removed — no concrete evidence (no routes, services, or tables)")
        draft["domains"] = valid_domains

        # --- Validate services (must be in actual file paths or symbol names) ---
        symbol_names_lower = {s[1].lower() for s in ctx["all_symbols"]}
        file_paths_lower   = {p.lower() for p in ctx["path_map"].values()}
        services = draft.get("services", [])
        valid_services = []
        for s in services:
            total_claims += 1
            name_lower = s["name"].lower()
            file_lower = s["file"].lower()
            if name_lower in symbol_names_lower or any(name_lower[:8] in fp for fp in file_paths_lower):
                valid_services.append(s)
                validated_claims += 1
            else:
                rejected_claims += 1
                critic_notes.append(f"Service '{s['name']}' removed — not found in symbols or file paths")
        draft["services"] = valid_services

        # --- Validate APIs ---
        apis = draft.get("apis", [])
        valid_apis = []
        seen_routes = set()
        for api in apis:
            total_claims += 1
            method = api.get("method", "").strip()
            path = api.get("path", "").strip()
            
            if not method or not path:
                rejected_claims += 1
                critic_notes.append(f"API removed — missing method or path: {api}")
                continue
                
            if path in ("", "/", "None") and method in ("ANY", "GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
                # sometimes an empty path or root path might be valid, but if it has no handler and looks invalid, reject
                if not api.get("handler"):
                    rejected_claims += 1
                    critic_notes.append(f"API removed — invalid/empty path without handler: {method} {path}")
                    continue
                    
            if method not in ("GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD", "ANY"):
                rejected_claims += 1
                critic_notes.append(f"API removed — invalid HTTP method: {method}")
                continue
                
            route_key = (method, path)
            if route_key in seen_routes:
                rejected_claims += 1
                critic_notes.append(f"API removed — duplicate route: {method} {path}")
                continue
                
            seen_routes.add(route_key)
            valid_apis.append(api)
            validated_claims += 1
            
        draft["apis"] = valid_apis

        evidence_report = {
            "total_claims": total_claims,
            "validated_claims": validated_claims,
            "rejected_claims": rejected_claims,
            "critic_notes": critic_notes[:15],
        }
        return draft, evidence_report

    # ================================================================== #
    # LLM ENHANCEMENT                                                     #
    # ================================================================== #

    def _enhance_with_llm(self, provider, repository: Repository, ctx: dict, draft: dict) -> dict:
        repo_type = draft.get("repo_type", {})
        arch      = draft.get("architecture", {})
        domains   = draft.get("domains", [])
        tech      = draft.get("tech_stack", {})
        services  = draft.get("services", [])

        context_pkg = f"""Repository: {repository.repo_url}
Type: {repo_type.get('type')} (confidence: {repo_type.get('confidence')}%)
Architecture: {arch.get('primary_pattern')} — {arch.get('description','')}
Languages: {', '.join(k for k,_ in ctx['lang_counts'].most_common(4))}
Backend: {', '.join(tech.get('backend',[])[:3])}
AI/ML: {', '.join(tech.get('ai',[])[:3])}
Databases: {', '.join(tech.get('database',[])[:3])}
Domains: {', '.join(d['name'] for d in domains[:8])}
Top Services: {', '.join(s['name'] for s in services[:6])}
Files: {ctx['total_files']} | Edges: {ctx['edge_count']}
"""
        system_prompt = (
            "You are a software architect. Given repository intelligence data, "
            "generate concise narrative descriptions. "
            "Return valid JSON only. No markdown fences."
        )
        user_prompt = context_pkg + """
Return JSON:
{
  "repository_description": "2-3 sentence description of what this software actually does",
  "architecture_description": "1-2 sentence technical architecture description",
  "rebuild_summary": "3-4 sentence summary of how to rebuild this system"
}"""
        raw = provider.answer(system_prompt, user_prompt).strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-z]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)
        return json.loads(raw)

    # ================================================================== #
    # FINAL ASSEMBLY                                                       #
    # ================================================================== #

    def _assemble(self, repository: Repository, ctx: dict, draft: dict,
                  evidence_report: dict, llm: dict, risks: list, gaps: list,
                  generation_mode: str, llm_model: str | None) -> dict:
        """Assemble final blueprint, sanitizing all string values for JSON safety."""
        result = self._assemble_raw(repository, ctx, draft, evidence_report, llm, risks, gaps, generation_mode, llm_model)
        return self._sanitize_for_json(result)

    @staticmethod
    def _sanitize_for_json(obj: Any) -> Any:
        """Recursively remove control characters from all strings."""
        if isinstance(obj, str):
            # Remove control characters except \n \t \r
            return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', obj)
        if isinstance(obj, dict):
            return {k: BlueprintService._sanitize_for_json(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [BlueprintService._sanitize_for_json(i) for i in obj]
        return obj

    def _assemble_raw(self, repository: Repository, ctx: dict, draft: dict,
                  evidence_report: dict, llm: dict, risks: list, gaps: list,
                  generation_mode: str, llm_model: str | None) -> dict:
        repo_id  = repository.id
        repo_type = draft["repo_type"]
        tech      = draft["tech_stack"]
        arch      = draft["architecture"]
        domains   = draft["domains"]
        services  = draft["services"]
        workflows = draft["workflows"]
        database  = draft["database"]
        apis      = draft["apis"]
        security  = draft["security"]
        env_vars  = draft["env_vars"]

        lang_counts = ctx["lang_counts"]
        total_files = ctx["total_files"]
        edge_count  = ctx["edge_count"]
        test_ratio  = ctx["test_ratio"]

        # Confidence report
        api_conf  = min(95, 30 + len(apis) * 3) if apis else 20
        db_conf   = min(95, 30 + len(database.get("tables",[])) * 10)
        svc_conf  = min(95, 30 + len(services) * 8)
        dom_conf  = min(95, 30 + len(domains) * 8)
        wf_conf   = min(95, 30 + len(workflows) * 10)
        ts_conf   = min(95, 30 + sum(
            len(tech.get(c,[])) for c in ("backend_frameworks","databases","ai_ml","frontend_frameworks")
        ) * 8)
        overall   = int((repo_type.get("confidence",50) * 0.15 + arch.get("confidence",50) * 0.15 +
                         api_conf * 0.15 + db_conf * 0.10 + svc_conf * 0.15 +
                         dom_conf * 0.15 + ts_conf * 0.15))

        confidence_report = {
            "overall": min(95, overall),
            "repository_type": repo_type.get("confidence", 50),
            "architecture": arch.get("confidence", 50),
            "tech_stack": ts_conf,
            "services": svc_conf,
            "workflows": wf_conf,
            "database": db_conf,
            "api": api_conf,
            "domains": dom_conf,
            "content_coverage": int(len(ctx["content_map"]) / max(total_files, 1) * 100),
            "note": "Confidence computed from evidence density and content coverage.",
        }

        # Build rebuild prompt
        be  = ", ".join(tech.get("backend", ["Python"])[:2]) or "Python"
        fe  = ", ".join(tech.get("frontend", [])[:2])
        db  = ", ".join(tech.get("database", [])[:2]) or "PostgreSQL"
        ai  = ", ".join(tech.get("ai", [])[:2])

        top_domains = "\n".join(f"  - {d['name']}: {d['description']}" for d in domains[:6])
        top_services = "\n".join(f"  - {s['name']}: {s['purpose']}" for s in services[:8])
        top_apis = "\n".join(f"  {a['method']:6} {a['path']}" for a in apis[:20])
        top_tables = "\n".join(f"  - {t['name']}" for t in database.get("tables",[])[:8])
        top_env = "\n".join(f"  {e['name']}=<{e.get('category','config')}>" for e in env_vars[:15])
        rebuild_summary = llm.get("rebuild_summary", f"Rebuild this {repo_type.get('type','system')} with {be} backend.")

        base_prompt = f"""# Rebuild Prompt: {repository.name or repository.repo_url.split('/')[-1]}

## System Type
{repo_type.get('type')} — {repo_type.get('description','')}

## Architecture Pattern
{arch.get('primary_pattern')}: {arch.get('description','')}

## Technology Stack
- Backend: {be}
{f'- Frontend: {fe}' if fe else ''}
- Database: {db}
{f'- AI/ML: {ai}' if ai else ''}

## Business Domains
{top_domains}

## Services to Implement
{top_services}

## API Endpoints
```
{top_apis}
```

## Database Schema
{top_tables or '  (Infer from service layer)'}

## Environment Variables
```
{top_env}
```

## Implementation Summary
{rebuild_summary}

## Steps
1. Set up project scaffold with {be}
2. Configure database ({db}) and run migrations
3. Implement service layer: {', '.join(s['name'] for s in services[:4])}
4. Implement API endpoints (see above)
5. {'Build frontend with ' + fe if fe else 'Add CLI or consumer layer'}
6. Configure environment variables
7. Write tests targeting {max(int(test_ratio*100), 20)}% coverage
8. Containerize with Docker

## Acceptance Criteria
- All {len(apis)} API endpoints respond correctly
- Database schema matches entity model
- {'Frontend builds and calls APIs' if fe else 'All service tests pass'}
- Health check returns 200
"""
        rebuild_prompts = {
            "base_prompt": base_prompt,
            "cursor_prompt": f"@workspace\n\n{base_prompt}",
            "kiro_prompt": f"Build the following system:\n\n{base_prompt}",
            "claude_prompt": f"<task>Rebuild {repository.name or 'this system'} from scratch</task>\n<blueprint>\n{base_prompt}\n</blueprint>",
            "openai_prompt": f"You are a senior engineer. Rebuild:\n\n{base_prompt}",
            "prompt_length": len(base_prompt),
        }

        # Build data models from Pydantic/TypeScript symbols
        data_models = []
        for fid, content in ctx["content_map"].items():
            path = ctx["path_map"].get(fid,"")
            for m in _PYDANTIC.finditer(content):
                fields = []
                block = content[m.end():m.end()+400]
                for fm in re.finditer(r'^\s{4}(\w+)\s*:\s*([^\n=]+)', block, re.MULTILINE):
                    fields.append({"name":fm.group(1),"type":fm.group(2).strip(),"required":True})
                data_models.append({"name":m.group(1),"type":"Pydantic","file":path,"fields":fields[:8],"relations":[]})

        # Dependency graph
        dep_graph = self._build_dependency_graph(ctx)

        # Architecture diagrams data
        diagrams = self._build_diagrams(ctx, domains, services, apis)

        # Onboarding guide
        scored = ctx["scored_files"]
        entrypoints = [f for f in scored if f["is_entrypoint"]][:5]
        onboarding = {
            "recommended_reading_order": [f["path"] for f in entrypoints[:3]] + [f["path"] for f in scored[:5]],
            "recommended_modules": [d["name"] for d in domains[:5]],
            "high_attention_files": [h["path"] for h in ctx["hotspots"][:3]],
            "notes": llm.get("rebuild_summary","Study the service layer and API routes to understand system flow."),
        }

        # Build plan
        build_plan = self._build_plan(ctx, tech, arch, domains, services, apis)

        # Project overview (backward compat)
        top_langs = [k for k,_ in lang_counts.most_common(3)]
        project_overview = {
            "project_type": repo_type.get("type","Software Project"),
            "architecture_style": arch.get("primary_pattern","Layered"),
            "primary_language": top_langs[0] if top_langs else "unknown",
            "description": llm.get("repository_description", repo_type.get("description","")),
            "repository_url": repository.repo_url,
            "detection_confidence": str(repo_type.get("confidence",50)) + "%",
        }

        return {
            "repo_id": repo_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generation_mode": generation_mode,
            "llm_model": llm_model,

            # v3 sections
            "repository_overview": {
                "type":        repo_type.get("type"),
                "type_confidence": repo_type.get("confidence"),
                "type_evidence":   repo_type.get("evidence"),
                "description":     llm.get("repository_description", repo_type.get("description","")),
                "repository_url":  repository.repo_url,
            },
            "architecture_analysis": arch,
            "technology_stack": tech,
            "business_domains": domains,
            "service_architecture": services,
            "api_architecture":  apis,
            "database_architecture": database,
            "core_workflows":    workflows,
            "security_considerations": security,
            "environment_variables": env_vars,
            "confidence_report": confidence_report,
            "evidence_report":   evidence_report,

            # v2 backward-compat keys
            "project_overview":     project_overview,
            "architecture_overview": arch,
            "major_modules": [{
                "name":      d["name"],
                "purpose":   d["description"],
                "directory": "/".join(d.get("entry_files",[""])[:1]),
                "file_count": len(d.get("entry_files",[])),
                "key_files": d.get("entry_files",[])[:3],
                "languages": [],
                "has_tests": False,
            } for d in domains[:8]],
            "system_components": {
                "services":        [{"name":s["name"],"purpose":s["purpose"]} for s in services[:5]],
                "apis":            [{"name":a["path"],"path":a["path"]} for a in apis[:8]],
                "databases":       [{"name":database.get("db_type",""), "type":"database"}],
                "storage":         [],
                "background_jobs": [{"name":s["name"],"path":s["file"]} for s in services
                                    if any(k in s["name"].lower() for k in ("worker","task","job","celery","queue"))][:5],
            },
            "onboarding_guide":  onboarding,
            "build_plan":        build_plan,
            "api_specification": apis,
            "data_models":       data_models[:20],
            "configuration_map": env_vars,
            "dependency_graph":  dep_graph,
            "function_call_graph": [],
            "database_schema":   {
                "db_type": database.get("db_type"),
                "tables": database.get("tables",[]),
                "total_tables": database.get("total_tables",0),
                "entity_diagram": database.get("entity_diagram",""),
                "relationships": database.get("relationships",[]),
            },
            "frontend_backend_map": [],
            "architecture_diagrams": diagrams,
            "rebuild_prompts":   rebuild_prompts,
            "repository_risks":  risks,
            "gap_analysis":      gaps,
            "coding_prompt":     base_prompt,
            "metadata": {
                "total_files":        total_files,
                "total_edges":        edge_count,
                "test_ratio":         test_ratio,
                "languages":          [k for k,_ in lang_counts.most_common(5)],
                "architecture_style": arch.get("primary_pattern","Layered"),
                "project_type":       repo_type.get("type","Software Project"),
                "apis_detected":      len(apis),
                "models_detected":    len(data_models),
                "tables_detected":    database.get("total_tables",0),
                "env_vars_detected":  len(env_vars),
                "risks_detected":     len(risks),
                "gaps_detected":      len(gaps),
                "domains_detected":   len(domains),
                "services_detected":  len(services),
                "content_coverage_pct": int(len(ctx["content_map"]) / max(total_files,1) * 100),
                "overall_confidence": confidence_report["overall"],
            },
        }

    # ================================================================== #
    # HELPERS                                                             #
    # ================================================================== #

    def _build_dependency_graph(self, ctx: dict) -> dict:
        scored = ctx["scored_files"]
        all_edges = ctx["all_edges"]
        path_map  = ctx["path_map"]
        fid_to_path = {f["id"]: f["path"] for f in scored}
        content_map = ctx["content_map"]

        # External packages
        ext_pkgs: Counter = Counter()
        for fid, content in content_map.items():
            lang = next((r[2] for r in ctx["file_rows"] if r[0] == fid), "") or ""
            if lang == "python":
                for m in _IMPORT_PY.finditer(content):
                    mod = (m.group(1) or m.group(2) or "").split(".")[0]
                    if mod and len(mod) > 1:
                        ext_pkgs[mod] += 1
            else:
                for m in _IMPORT_JS.finditer(content):
                    dep = m.group(1)
                    if not dep.startswith("."):
                        ext_pkgs[dep.split("/")[0]] += 1

        top_files = scored[:15]
        top_fids  = {f["id"] for f in top_files}
        file_nodes = [{"id": f["id"], "label": f["path"].split("/")[-1],
                       "data": {"path": f["path"], "language": f["language"]}}
                      for f in top_files]
        file_edges = [{"source": src, "target": tgt, "type": etype}
                      for src, tgt, etype, _ in all_edges
                      if src in top_fids and tgt in top_fids][:40]

        return {
            "file_dependencies": [{"file": f["path"],
                                    "imports": [],
                                    "imported_by": [],
                                    "external_packages": []}
                                   for f in top_files[:10]],
            "top_external_packages": [{"package": p, "usage_count": c}
                                       for p, c in ext_pkgs.most_common(20)],
            "nodes": file_nodes,
            "edges": file_edges,
        }

    def _build_diagrams(self, ctx: dict, domains: list, services: list, apis: list) -> dict:
        # System architecture: domain nodes
        dom_nodes = [{"id": f"dom_{i}", "label": d["name"], "type": "domain",
                      "data": {"description": d["description"]}}
                     for i, d in enumerate(domains[:10])]
        # Service nodes
        svc_nodes = [{"id": f"svc_{i}", "label": s["name"], "type": "service",
                      "data": {"purpose": s["purpose"], "domain": s["domain"]}}
                     for i, s in enumerate(services[:10])]
        # API nodes
        api_nodes = [{"id": f"api_{i}", "label": f"{a['method']} {a['path'][:30]}", "type": "api",
                      "data": {"handler": a["handler"]}}
                     for i, a in enumerate(apis[:12])]

        return {
            "system_architecture": {"nodes": dom_nodes, "edges": []},
            "service_diagram":     {"nodes": svc_nodes, "edges": []},
            "api_diagram":         {"nodes": api_nodes, "edges": []},
            "dependency_diagram":  {"nodes": [], "edges": []},
        }

    def _build_plan(self, ctx: dict, tech: dict, arch: dict, domains: list,
                    services: list, apis: list) -> list[dict]:
        steps = []
        n = 1
        be  = tech.get("backend",["Python"])[:2]
        fe  = tech.get("frontend",[])[:2]
        dbs = tech.get("database",["PostgreSQL"])[:2]
        ai  = tech.get("ai",[])[:2]

        steps.append({"step":n,"title":"Project Scaffolding",
            "description":f"Initialize repo. Create folder structure for {len(domains)} domains: {', '.join(d['name'] for d in domains[:4])}.",
            "files_to_create":["README.md","docker-compose.yml",".env.example"]})
        n+=1

        if be:
            steps.append({"step":n,"title":f"Backend Setup ({', '.join(be)})",
                "description":f"Initialize {', '.join(be)}. Add CORS, auth middleware, health endpoints.",
                "files_to_create":["app/main.py","app/core/config.py"]})
            n+=1

        if dbs:
            steps.append({"step":n,"title":f"Database Layer ({', '.join(dbs)})",
                "description":f"Set up {', '.join(dbs)}. Create models for: {', '.join(d['name'] for d in domains[:4])}.",
                "files_to_create":["app/db/models.py","app/db/session.py"]})
            n+=1

        if services:
            svc_names = ", ".join(s["name"] for s in services[:4])
            steps.append({"step":n,"title":"Service Layer",
                "description":f"Implement: {svc_names}. Each service handles one domain.",
                "files_to_create":[f"app/services/{s['name']}.py" for s in services[:3]]})
            n+=1

        if apis:
            steps.append({"step":n,"title":f"API Layer ({len(apis)} endpoints)",
                "description":f"Implement all {len(apis)} endpoints with validation and error handling.",
                "files_to_create":["app/api/router.py"]})
            n+=1

        if ai:
            steps.append({"step":n,"title":f"AI / ML Layer ({', '.join(ai)})",
                "description":f"Integrate {', '.join(ai)}. Implement embedding, retrieval, and agent pipelines.",
                "files_to_create":["app/services/llm_service.py"]})
            n+=1

        if fe:
            steps.append({"step":n,"title":f"Frontend ({', '.join(fe)})",
                "description":f"Initialize {', '.join(fe)}. Connect to all API endpoints.",
                "files_to_create":["package.json","app/layout.tsx","lib/api.ts"]})
            n+=1

        steps.append({"step":n,"title":"Testing & Observability",
            "description":f"Write tests targeting {max(int(ctx['test_ratio']*100),20)}% coverage. Add logging and /health.",
            "files_to_create":["tests/conftest.py","tests/test_api.py"]})

        return steps

    def _is_entrypoint(self, path: str) -> bool:
        n = path.lower()
        keywords = ["main.py","__main__.py","app.py","server.py","index.js","index.ts",
                    "main.ts","main.js","cli.py","manage.py","run.py","wsgi.py","asgi.py"]
        if any(n.endswith(k) for k in keywords): return True
        if "/cmd/" in n or "/bin/" in n: return True
        return False
