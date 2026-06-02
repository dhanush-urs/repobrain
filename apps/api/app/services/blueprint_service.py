"""
BlueprintService — Repository Reconstruction Engine.

Transforms an indexed repository into a complete architecture blueprint
detailed enough for an AI coding agent to rebuild 80-90% of the original.

Phases:
  1.  API Contract Extraction
  2.  Data Model Intelligence
  3.  Configuration Intelligence
  4.  Dependency Intelligence
  5.  Function Call Graph
  6.  Database Intelligence
  7.  Frontend–Backend Mapping
  8.  Architecture Diagram Engine
  9.  Module Intelligence
  10. Workflow Intelligence
  11. Reconstruction Build Plan
  12. AI Rebuild Prompt Generator
  13. Confidence Engine
  14. Risk Detection
  15. Gap Analysis
  16. Export System (handled by API layer)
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
# Constants
# ---------------------------------------------------------------------------

_FRAMEWORK_PATTERNS = {
    "react": "React", "next": "Next.js", "vue": "Vue.js", "nuxt": "Nuxt.js",
    "angular": "Angular", "svelte": "Svelte", "gatsby": "Gatsby",
    "vite": "Vite", "tailwind": "Tailwind CSS", "chakra": "Chakra UI",
    "fastapi": "FastAPI", "flask": "Flask", "django": "Django",
    "express": "Express.js", "nestjs": "NestJS", "spring": "Spring Boot",
    "rails": "Ruby on Rails", "gin": "Gin", "fiber": "Fiber",
    "actix": "Actix Web", "axum": "Axum",
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "mysql": "MySQL",
    "sqlite": "SQLite", "mongodb": "MongoDB", "redis": "Redis",
    "neo4j": "Neo4j", "cassandra": "Cassandra", "elasticsearch": "Elasticsearch",
    "chroma": "ChromaDB", "pinecone": "Pinecone", "weaviate": "Weaviate",
    "qdrant": "Qdrant", "milvus": "Milvus", "faiss": "FAISS",
    "openai": "OpenAI", "anthropic": "Anthropic", "gemini": "Google Gemini",
    "langchain": "LangChain", "llamaindex": "LlamaIndex", "huggingface": "HuggingFace",
    "sentence-transformers": "Sentence Transformers", "transformers": "Transformers",
    "celery": "Celery", "alembic": "Alembic", "sqlalchemy": "SQLAlchemy",
    "pydantic": "Pydantic", "pytest": "pytest", "docker": "Docker",
    "kubernetes": "Kubernetes", "terraform": "Terraform",
}

_ARCH_KEYWORDS = {
    "microservices": ["docker-compose", "kubernetes", "k8s", "service-mesh", "envoy"],
    "event_driven":  ["kafka", "rabbitmq", "pubsub", "event", "queue", "celery", "worker"],
    "layered":       ["controller", "service", "repository", "model", "api", "route", "handler"],
    "modular_monolith": ["module", "domain", "feature", "package", "internal"],
    "service_oriented": ["service", "client", "provider", "gateway", "proxy"],
}

_ENV_PATTERNS = re.compile(
    r'(?:os\.(?:environ|getenv)|process\.env)\s*[\[.(]\s*["\']([A-Z_][A-Z0-9_]{2,})["\']',
    re.MULTILINE,
)
_ENV_DOTENV = re.compile(r'^([A-Z_][A-Z0-9_]{2,})\s*=', re.MULTILINE)

_FASTAPI_ROUTE  = re.compile(r'@(?:router|app)\.(?:get|post|put|patch|delete|options|head)\s*\(\s*["\']([^"\']+)["\']', re.MULTILINE)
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
_FIELD_LINE     = re.compile(r'^\s{2,4}(\w+)\s*[=:]\s*([^\n#]+)', re.MULTILINE)

_IMPORT_PY      = re.compile(r'^(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))', re.MULTILINE)
_IMPORT_JS      = re.compile(r'(?:import .+ from|require\s*\()\s*["\']([^"\']+)["\']', re.MULTILINE)

_CIRCULAR_CHECK_LIMIT = 200


class BlueprintService:
    def __init__(self, db: Session):
        self.db = db
        self.risk_service = RiskService(db)

    # ================================================================== #
    # PUBLIC API                                                          #
    # ================================================================== #

    def generate(self, repository: Repository) -> dict:
        ctx  = self._gather_context(repository)
        intel = self._run_analyzers(repository, ctx)
        return self._assemble(repository, ctx, intel)

    # ================================================================== #
    # PHASE 0 — CONTEXT GATHERING (unchanged base)                        #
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
            if self._is_entrypoint(path): score += 18.0
            scored_files.append({
                "id": fid, "path": path, "language": lang or "unknown",
                "file_kind": kind or "source", "line_count": lc or 0,
                "symbols": int(sym_counts.get(fid, 0)),
                "inbound": int(in_counts.get(fid, 0)),
                "outbound": int(out_counts.get(fid, 0)),
                "is_test": bool(is_test),
                "is_frontend": is_frontend,
                "score": round(score, 2),
                "is_entrypoint": self._is_entrypoint(path),
                "framework_hints": fw_hints or "",
            })
        scored_files.sort(key=lambda x: -x["score"])

        lang_counts: Counter = Counter(r[2] for r in file_rows if r[2])
        loc_by_lang: Counter = Counter()
        for r in file_rows:
            if r[2] and r[4]:
                loc_by_lang[r[2]] += (r[4] or 0)

        all_paths_blob = " ".join(r[1].lower() for r in file_rows)
        tech_stack  = self._detect_tech_stack(repository, all_paths_blob, lang_counts)
        arch_style  = self._detect_architecture_style(all_paths_blob, tech_stack)
        modules     = self._detect_modules(scored_files, file_rows)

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

        # All dependency edges (source, target, type, source_ref)
        all_edges = list(self.db.execute(
            select(DependencyEdge.source_file_id,
                   DependencyEdge.target_file_id,
                   DependencyEdge.edge_type,
                   DependencyEdge.source_ref)
            .where(DependencyEdge.repository_id == repo_id)
        ).all())

        # All symbols
        all_symbols = list(self.db.execute(
            select(Symbol.file_id, Symbol.name, Symbol.symbol_type, Symbol.signature, Symbol.start_line)
            .where(Symbol.repository_id == repo_id)
        ).all())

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
            "tech_stack": tech_stack,
            "arch_style": arch_style,
            "modules": modules,
            "total_files": len(file_rows),
            "edge_count": edge_count,
            "all_edges": all_edges,
            "all_symbols": all_symbols,
            "test_files": test_files,
            "source_files": source_files,
            "test_ratio": round(test_ratio, 3),
            "all_paths_blob": all_paths_blob,
        }

    # ================================================================== #
    # PHASE 1 — API CONTRACT EXTRACTION                                   #
    # ================================================================== #

    def _analyze_apis(self, ctx: dict) -> list[dict]:
        apis: list[dict] = []
        content_map = ctx["content_map"]
        scored = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]
            lang = finfo["language"].lower()

            # FastAPI / Flask (Python)
            if lang == "python":
                for m in _FASTAPI_ROUTE.finditer(content):
                    route_path = m.group(1)
                    # Infer HTTP method from decorator text
                    start = max(0, m.start() - 10)
                    snippet = content[start: m.start() + len(m.group(0))]
                    method = "GET"
                    for meth in ("post", "put", "patch", "delete", "options", "head"):
                        if f".{meth}" in snippet.lower():
                            method = meth.upper()
                            break
                    # Find handler function name after decorator
                    after = content[m.end():]
                    fn_match = re.search(r'(?:async\s+)?def\s+(\w+)', after[:200])
                    handler = fn_match.group(1) if fn_match else ""
                    apis.append({
                        "method": method, "path": route_path,
                        "handler": handler, "file": path,
                        "framework": "FastAPI/Flask",
                        "request_model": self._infer_request_model(after[:500]),
                        "response_model": self._infer_response_model(content[m.start()-100:m.end()]),
                        "dependencies": self._infer_dependencies(after[:300]),
                    })

                for m in _FLASK_ROUTE.finditer(content):
                    route_path = m.group(1)
                    after = content[m.end():]
                    methods_match = re.search(r'methods\s*=\s*\[([^\]]+)\]', content[m.start():m.end()+50])
                    method = "GET"
                    if methods_match:
                        raw = methods_match.group(1).upper()
                        for meth in ("POST","PUT","PATCH","DELETE"):
                            if meth in raw:
                                method = meth
                                break
                    fn_match = re.search(r'(?:async\s+)?def\s+(\w+)', after[:200])
                    handler = fn_match.group(1) if fn_match else ""
                    apis.append({
                        "method": method, "path": route_path,
                        "handler": handler, "file": path,
                        "framework": "Flask",
                        "request_model": self._infer_request_model(after[:500]),
                        "response_model": "", "dependencies": [],
                    })

            # Express / NestJS (JavaScript/TypeScript)
            elif lang in ("javascript", "typescript"):
                for m in _EXPRESS_ROUTE.finditer(content):
                    apis.append({
                        "method": m.group(1).upper(),
                        "path": m.group(2),
                        "handler": "", "file": path,
                        "framework": "Express/NestJS",
                        "request_model": "", "response_model": "",
                        "dependencies": [],
                    })
                # Next.js API routes
                if "route.ts" in path.lower() or "route.js" in path.lower() or "/api/" in path.lower():
                    for m in _NEXTJS_EXPORT.finditer(content):
                        apis.append({
                            "method": m.group(1),
                            "path": path.replace("app/", "/").replace("/route.ts","").replace("/route.js",""),
                            "handler": m.group(1), "file": path,
                            "framework": "Next.js",
                            "request_model": "", "response_model": "",
                            "dependencies": [],
                        })

            # Django
            elif lang == "python" and ("urls.py" in path.lower() or "url" in path.lower()):
                for m in _DJANGO_URL.finditer(content):
                    view_match = re.search(r',\s*(\w+)', content[m.end():m.end()+100])
                    apis.append({
                        "method": "GET",
                        "path": "/" + m.group(1),
                        "handler": view_match.group(1) if view_match else "",
                        "file": path, "framework": "Django",
                        "request_model": "", "response_model": "",
                        "dependencies": [],
                    })

        # Deduplicate by (method, path)
        seen: set[tuple] = set()
        unique: list[dict] = []
        for a in apis:
            key = (a["method"], a["path"])
            if key not in seen:
                seen.add(key)
                unique.append(a)
        return unique[:60]

    def _infer_request_model(self, snippet: str) -> str:
        m = re.search(r':\s*(\w+Request|\w+Body|\w+Input|\w+Schema|\w+DTO|\w+Payload)', snippet)
        return m.group(1) if m else ""

    def _infer_response_model(self, snippet: str) -> str:
        m = re.search(r'response_model\s*=\s*(\w+)', snippet)
        if m: return m.group(1)
        m = re.search(r'->\s*(\w+Response|\w+Result|\w+Out|\w+Schema)', snippet)
        return m.group(1) if m else ""

    def _infer_dependencies(self, snippet: str) -> list[str]:
        deps = re.findall(r'Depends\s*\(\s*(\w+)\s*\)', snippet)
        return deps[:4]

    # ================================================================== #
    # PHASE 2 — DATA MODEL INTELLIGENCE                                   #
    # ================================================================== #

    def _analyze_data_models(self, ctx: dict) -> list[dict]:
        models: list[dict] = []
        content_map = ctx["content_map"]
        scored = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}

        # Also use symbol data for Pydantic models
        sym_by_file: dict[str, list] = defaultdict(list)
        for row in ctx["all_symbols"]:
            sym_by_file[row[0]].append(row)

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]
            lang = finfo["language"].lower()

            if lang == "python":
                # Pydantic / SQLAlchemy / dataclass
                for m in _PYDANTIC_MODEL.finditer(content):
                    model_name = m.group(1)
                    fields = self._extract_python_fields(content, m.end())
                    model_type = "Pydantic" if "BaseModel" in content[m.start():m.start()+100] else "SQLAlchemy"
                    models.append({
                        "name": model_name, "type": model_type,
                        "file": path, "fields": fields[:15],
                        "relations": self._extract_python_relations(content, model_name),
                    })

            elif lang == "typescript" or lang == "javascript":
                # TypeScript interfaces
                for m in _TS_INTERFACE.finditer(content):
                    model_name = m.group(1)
                    if len(model_name) < 2 or model_name in ("Props","State","Config"):
                        continue
                    fields = self._extract_ts_fields(content, m.end())
                    models.append({
                        "name": model_name, "type": "TypeScript Interface",
                        "file": path, "fields": fields[:10], "relations": [],
                    })
                # Zod schemas
                for m in _TS_ZOD.finditer(content):
                    models.append({
                        "name": m.group(1), "type": "Zod Schema",
                        "file": path, "fields": [], "relations": [],
                    })

            # Prisma
            if "prisma" in path.lower() or "schema.prisma" in path.lower():
                for m in _PRISMA_MODEL.finditer(content):
                    fields = self._extract_prisma_fields(content, m.end())
                    models.append({
                        "name": m.group(1), "type": "Prisma Model",
                        "file": path, "fields": fields[:15],
                        "relations": self._extract_prisma_relations(content, m.start()),
                    })

        # Deduplicate by name+type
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
            if fname.startswith("_") or fname in ("class","model","Config"):
                continue
            fields.append({"name": fname, "type": ftype, "required": "Optional" not in ftype})
        return fields[:12]

    def _extract_ts_fields(self, content: str, start: int) -> list[dict]:
        fields = []
        depth = 0
        block_start = content.find("{", start - 10)
        if block_start == -1:
            return []
        i = block_start
        while i < min(len(content), block_start + 800):
            if content[i] == "{": depth += 1
            elif content[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        block = content[block_start:i]
        for m in re.finditer(r'^\s{2}(\w+)(\?)?:\s*([^\n;,]+)', block, re.MULTILINE):
            fields.append({
                "name": m.group(1),
                "type": m.group(3).strip(),
                "required": m.group(2) != "?",
            })
        return fields[:12]

    def _extract_python_relations(self, content: str, model_name: str) -> list[str]:
        rel_pattern = re.compile(r'relationship\s*\(\s*["\'](\w+)["\']')
        return [m.group(1) for m in rel_pattern.finditer(content)][:5]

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
    # PHASE 3 — CONFIGURATION INTELLIGENCE                                #
    # ================================================================== #

    def _analyze_configuration(self, ctx: dict) -> list[dict]:
        env_vars: dict[str, dict] = {}
        content_map = ctx["content_map"]
        scored = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]

            # Scan for os.environ / process.env / getenv usage
            for m in _ENV_PATTERNS.finditer(content):
                var = m.group(1)
                if var not in env_vars:
                    env_vars[var] = {"name": var, "used_by": [], "required": True, "description": ""}
                if path not in env_vars[var]["used_by"]:
                    env_vars[var]["used_by"].append(path.split("/")[-1])

            # Scan .env / .env.example files
            if ".env" in path.lower():
                for m in _ENV_DOTENV.finditer(content):
                    var = m.group(1)
                    if var not in env_vars:
                        env_vars[var] = {"name": var, "used_by": [path], "required": False, "description": ""}

        # Categorize env vars
        for var, info in env_vars.items():
            vl = var.lower()
            if any(k in vl for k in ("key","secret","password","token","pwd")):
                info["category"] = "secret"
                info["required"] = True
            elif any(k in vl for k in ("url","uri","host","port","endpoint")):
                info["category"] = "connection"
            elif any(k in vl for k in ("debug","env","mode","level")):
                info["category"] = "runtime"
            else:
                info["category"] = "config"

        result = sorted(env_vars.values(), key=lambda x: (x.get("category","config"), x["name"]))
        return result[:50]

    # ================================================================== #
    # PHASE 4 — DEPENDENCY INTELLIGENCE                                   #
    # ================================================================== #

    def _analyze_dependencies(self, ctx: dict) -> dict:
        content_map = ctx["content_map"]
        scored = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}
        path_to_fid = {f["path"]: f["id"] for f in scored}
        fid_to_path = {f["id"]: f["path"] for f in scored}

        # Build import graph from content
        imports_from: dict[str, list[str]] = defaultdict(list)  # file → files it imports
        imported_by: dict[str, list[str]] = defaultdict(list)   # file → files that import it
        external_packages: dict[str, set[str]] = defaultdict(set)  # file → external deps

        _STDLIB = {"os","sys","re","json","logging","datetime","typing","pathlib",
                   "collections","itertools","functools","abc","dataclasses","enum",
                   "math","random","time","threading","subprocess","io","copy",
                   "traceback","inspect","hashlib","base64","uuid","http","urllib"}

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]
            lang = finfo["language"].lower()

            if lang == "python":
                for m in _IMPORT_PY.finditer(content):
                    mod = (m.group(1) or m.group(2) or "").split(".")[0]
                    if not mod:
                        continue
                    # Is this a relative / local import?
                    if mod in _STDLIB:
                        continue
                    # Try to find in repo
                    found_local = False
                    for rpath in path_to_fid:
                        rmod = rpath.replace("/", ".").replace(".py", "")
                        if mod in rmod or rpath.endswith(f"{mod}.py"):
                            imports_from[path].append(rpath)
                            imported_by[rpath].append(path)
                            found_local = True
                            break
                    if not found_local:
                        external_packages[path].add(mod)

            elif lang in ("javascript","typescript"):
                for m in _IMPORT_JS.finditer(content):
                    dep = m.group(1)
                    if dep.startswith("."):
                        # Relative import — resolve
                        base = "/".join(path.split("/")[:-1])
                        resolved = base + "/" + dep.lstrip("./")
                        for ext in (".ts",".tsx",".js",".jsx",""):
                            candidate = resolved + ext
                            if candidate in path_to_fid:
                                imports_from[path].append(candidate)
                                imported_by[candidate].append(path)
                                break
                    else:
                        # External package
                        pkg = dep.split("/")[0].lstrip("@")
                        external_packages[path].add(dep.split("/")[0])

        # Build dependency map for top files
        dep_map = []
        top_paths = [f["path"] for f in scored[:20]]
        for path in top_paths:
            ext_pkgs = sorted(external_packages.get(path, set()))[:8]
            loc_deps = list(dict.fromkeys(imports_from.get(path, [])))[:6]
            rev_deps = list(dict.fromkeys(imported_by.get(path, [])))[:6]
            dep_map.append({
                "file": path,
                "imports": loc_deps,
                "imported_by": rev_deps,
                "external_packages": ext_pkgs,
            })

        # Aggregate external packages across all files
        all_ext: Counter = Counter()
        for pkgs in external_packages.values():
            for p in pkgs:
                all_ext[p] += 1
        top_external = [{"package": p, "usage_count": c}
                        for p, c in all_ext.most_common(25)]

        return {
            "file_dependencies": dep_map,
            "top_external_packages": top_external,
        }

    # ================================================================== #
    # PHASE 5 — FUNCTION CALL GRAPH                                       #
    # ================================================================== #

    def _analyze_call_graph(self, ctx: dict) -> list[dict]:
        all_symbols = ctx["all_symbols"]
        content_map = ctx["content_map"]
        scored = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored}

        # Build symbol lookup: name → file
        sym_to_file: dict[str, str] = {}
        for row in all_symbols:
            fid, name, stype, sig, line = row
            sym_to_file[name] = file_id_map.get(fid, {}).get("path", fid)

        # Mine call relationships from content
        call_pairs: list[dict] = []
        call_re = re.compile(r'(?:^|\s)(\w+)\s*\(', re.MULTILINE)

        # Use the top-scored source files
        for f in scored[:30]:
            if f["is_test"] or f["language"] not in ("python","javascript","typescript"):
                continue
            content = content_map.get(f["id"], "")
            if not content:
                continue

            # Find all function defs in this file
            fn_defs = re.findall(r'(?:async\s+)?(?:def|function)\s+(\w+)', content)
            # Find calls within each function body
            for fn_name in fn_defs[:5]:
                fn_pattern = re.compile(
                    rf'(?:async\s+)?(?:def|function)\s+{re.escape(fn_name)}\s*\([^)]*\)[^:]*:?(.*?)(?=(?:async\s+)?(?:def|function)\s|\Z)',
                    re.DOTALL
                )
                fn_match = fn_pattern.search(content)
                if not fn_match:
                    continue
                body = fn_match.group(1)[:600]
                callees = []
                for cm in call_re.finditer(body):
                    callee = cm.group(1)
                    if (callee in sym_to_file and callee != fn_name
                            and len(callee) > 2
                            and callee not in ("if","for","while","with","not","and","or","return","print","len","str","int","list","dict","set")):
                        callees.append({"name": callee, "file": sym_to_file[callee]})
                if callees:
                    call_pairs.append({
                        "caller": fn_name,
                        "caller_file": f["path"],
                        "callees": callees[:6],
                    })

        return call_pairs[:25]

    # ================================================================== #
    # PHASE 6 — DATABASE INTELLIGENCE                                     #
    # ================================================================== #

    def _analyze_database(self, ctx: dict) -> dict:
        tables: list[dict] = []
        db_type = "unknown"
        content_map = ctx["content_map"]
        scored = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}

        # Detect DB from tech stack or file content
        stack = ctx["tech_stack"]
        db_techs = stack.get("database", [])
        if db_techs:
            db_type = db_techs[0]
        else:
            # Infer from paths and content
            all_content = " ".join(list(content_map.values())[:5]).lower()
            paths_lower = ctx.get("all_paths_blob", "")
            if "mysql" in all_content or "mysql" in paths_lower:
                db_type = "MySQL"
            elif "postgres" in all_content or "psycopg" in all_content or "postgres" in paths_lower:
                db_type = "PostgreSQL"
            elif "sqlite" in all_content or "sqlite" in paths_lower:
                db_type = "SQLite"
            elif "mongodb" in all_content or "mongo" in paths_lower:
                db_type = "MongoDB"
            elif "create table" in all_content or "create database" in all_content:
                db_type = "SQL"

        for fid, content in content_map.items():
            finfo = file_id_map.get(fid)
            if not finfo:
                continue
            path = finfo["path"]
            lang = finfo["language"].lower() if finfo["language"] else ""

            # SQL files — parse CREATE TABLE
            if lang in ("sql","") and (".sql" in path.lower() or "migration" in path.lower() or "schema" in path.lower()):
                for m in _SQL_TABLE.finditer(content):
                    table_name = m.group(1)
                    if table_name.lower() in ("table","if","not","exists"):
                        continue
                    col_block = content[m.end():m.end()+500]
                    columns = self._extract_sql_columns(col_block)
                    tables.append({
                        "name": table_name,
                        "source": path,
                        "columns": columns,
                        "relations": [],
                    })

            # SQLAlchemy models
            if lang == "python" and ("model" in path.lower() or "schema" in path.lower()):
                tablename_matches = re.findall(r'__tablename__\s*=\s*["\'](\w+)["\']', content)
                for tname in tablename_matches:
                    col_block = content[content.find(f'__tablename__'):content.find(f'__tablename__')+600]
                    columns = self._extract_sqlalchemy_columns(col_block)
                    fk_matches = re.findall(r'ForeignKey\s*\(\s*["\']([^"\']+)["\']', col_block)
                    tables.append({
                        "name": tname,
                        "source": path,
                        "columns": columns,
                        "relations": fk_matches[:5],
                    })

            # Prisma
            if "prisma" in path.lower() or "schema.prisma" in path.lower():
                for m in _PRISMA_MODEL.finditer(content):
                    tname = m.group(1)
                    fields = self._extract_prisma_fields(content, m.end())
                    tables.append({
                        "name": tname,
                        "source": path,
                        "columns": [{"name": f["name"], "type": f["type"], "nullable": not f["required"]} for f in fields],
                        "relations": self._extract_prisma_relations(content, m.start()),
                    })

        # Deduplicate by table name
        seen_tables: set[str] = set()
        unique_tables = []
        for t in tables:
            if t["name"] not in seen_tables:
                seen_tables.add(t["name"])
                unique_tables.append(t)

        return {
            "db_type": db_type,
            "tables": unique_tables[:20],
            "total_tables": len(unique_tables),
        }

    def _extract_sql_columns(self, block: str) -> list[dict]:
        cols = []
        for m in re.finditer(r'^\s{2,4}([`"\']?[a-zA-Z_]\w*[`"\']?)\s+([A-Z]+(?:\(\d+\))?)\s*(NOT NULL|NULL)?', block, re.MULTILINE | re.IGNORECASE):
            name = m.group(1).strip('`"\'')
            if name.upper() in ("PRIMARY","UNIQUE","INDEX","KEY","CONSTRAINT","FOREIGN"):
                continue
            cols.append({"name": name, "type": m.group(2), "nullable": (m.group(3) or "NULL") == "NULL"})
        return cols[:10]

    def _extract_sqlalchemy_columns(self, block: str) -> list[dict]:
        cols = []
        for m in re.finditer(r'(\w+)\s*=\s*(?:mapped_column|Column)\s*\(\s*([A-Z][a-zA-Z]*)', block):
            cols.append({"name": m.group(1), "type": m.group(2), "nullable": True})
        return cols[:10]

    # ================================================================== #
    # PHASE 7 — FRONTEND–BACKEND MAPPING                                  #
    # ================================================================== #

    def _analyze_integration(self, ctx: dict) -> list[dict]:
        mappings: list[dict] = []
        content_map = ctx["content_map"]
        scored = ctx["scored_files"]
        file_id_map = {f["id"]: f for f in scored if f["id"] in content_map}

        frontend_files = [f for f in scored if f["is_frontend"] and f["id"] in content_map]

        for finfo in frontend_files[:30]:
            fid = finfo["id"]
            content = content_map.get(fid, "")
            if not content:
                continue
            path = finfo["path"]
            component_name = path.split("/")[-1].replace(".tsx","").replace(".ts","").replace(".jsx","").replace(".js","")

            calls: list[dict] = []
            for m in _FETCH_CALL.finditer(content):
                url = m.group(1)
                # Determine HTTP method from surrounding context
                surrounding = content[max(0, m.start()-200):m.start()+100]
                method_match = _HTTP_METHOD.search(surrounding)
                method = method_match.group(1) if method_match else "GET"
                if "/api/" in url or url.startswith("/") or url.startswith("http"):
                    calls.append({"method": method, "url": url})

            # Also detect react-query / SWR patterns
            rq_matches = re.findall(r'useQuery\s*\(\s*["\']([^"\']+)["\']', content)
            for url in rq_matches:
                calls.append({"method": "GET", "url": url})

            mutation_matches = re.findall(r'useMutation\s*\(', content)
            if mutation_matches:
                calls.append({"method": "POST", "url": "(mutation)"})

            # WebSocket
            ws_matches = re.findall(r'new\s+WebSocket\s*\(\s*["\']([^"\']+)["\']', content)
            for ws in ws_matches:
                calls.append({"method": "WS", "url": ws})

            if calls:
                mappings.append({
                    "component": component_name,
                    "file": path,
                    "api_calls": calls[:8],
                })

        return mappings[:20]

    # ================================================================== #
    # PHASE 8 — ARCHITECTURE DIAGRAM DATA                                 #
    # ================================================================== #

    def _build_diagram_data(self, ctx: dict, intel: dict) -> dict:
        scored = ctx["scored_files"]
        modules = ctx["modules"]
        all_edges = ctx["all_edges"]
        file_id_map = {f["id"]: f["path"] for f in scored}

        # System architecture: modules as nodes, edges between modules
        module_nodes = [
            {"id": f"mod_{i}", "label": m["name"], "type": "module",
             "data": {"files": m["file_count"], "purpose": m["purpose"]}}
            for i, m in enumerate(modules[:10])
        ]

        # Map files to modules
        file_to_mod: dict[str, str] = {}
        for i, m in enumerate(modules[:10]):
            for kf in m["key_files"]:
                file_to_mod[kf] = f"mod_{i}"

        # Module edges
        mod_edges_seen: set[tuple] = set()
        mod_edges = []
        for src_fid, tgt_fid, etype, _ in all_edges[:500]:
            src_path = file_id_map.get(src_fid, "")
            tgt_path = file_id_map.get(tgt_fid, "")
            src_mod = file_to_mod.get(src_path)
            tgt_mod = file_to_mod.get(tgt_path)
            if src_mod and tgt_mod and src_mod != tgt_mod:
                key = (src_mod, tgt_mod)
                if key not in mod_edges_seen:
                    mod_edges_seen.add(key)
                    mod_edges.append({"source": src_mod, "target": tgt_mod, "type": etype})

        # File-level dependency diagram (top 15 files)
        top_files = scored[:15]
        top_fids = {f["id"] for f in top_files}
        file_nodes = [
            {"id": f["id"], "label": f["path"].split("/")[-1],
             "data": {"path": f["path"], "language": f["language"], "symbols": f["symbols"]}}
            for f in top_files
        ]
        file_edges = []
        for src, tgt, etype, _ in all_edges:
            if src in top_fids and tgt in top_fids:
                file_edges.append({"source": src, "target": tgt, "type": etype})

        # Service diagram
        api_nodes = [
            {"id": f"api_{i}", "label": a["method"] + " " + a["path"],
             "type": "api", "data": {"handler": a["handler"], "file": a["file"]}}
            for i, a in enumerate((intel.get("apis") or [])[:12])
        ]

        # Frontend–backend diagram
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
    # PHASE 13 — CONFIDENCE ENGINE                                        #
    # ================================================================== #

    def _compute_confidence(self, ctx: dict, intel: dict) -> dict:
        total_files = max(ctx["total_files"], 1)
        has_content = len(ctx["content_map"])
        content_ratio = has_content / total_files

        apis = intel.get("apis") or []
        models = intel.get("data_models") or []
        env_vars = intel.get("configuration") or []
        deps = intel.get("dependencies") or {}
        call_graph = intel.get("call_graph") or []
        db_schema = intel.get("database") or {}

        # Architecture confidence: archetype + edge density
        arch_conf = min(100, int(
            (1 if ctx["archetype_data"].get("primary_archetype") != "generic_codebase" else 0.5) * 50
            + min(ctx["edge_count"] / max(total_files, 1) * 30, 30)
            + content_ratio * 20
        ))

        # API confidence
        api_conf = min(100, int(
            (len(apis) / max(total_files * 0.1, 1)) * 60 + content_ratio * 40
        )) if apis else max(0, int(content_ratio * 30))

        # Schema confidence
        schema_conf = min(100, int(
            (len(models) / max(total_files * 0.1, 1)) * 60 + content_ratio * 40
        )) if models else max(0, int(content_ratio * 25))

        # Workflow confidence
        flow_conf = 0
        fd = ctx.get("flow_data") or {}
        if fd.get("paths"):
            fc = float(fd.get("summary", {}).get("estimated_confidence", 0) or 0)
            flow_conf = int(fc * 100)
        else:
            flow_conf = min(60, int(len(call_graph) * 4 + content_ratio * 30))

        # Database confidence
        db_tables = len((db_schema.get("tables") or []))
        db_conf = min(100, int(db_tables * 15 + content_ratio * 40)) if db_tables else max(0, int(content_ratio * 20))

        overall = int((arch_conf * 0.25 + api_conf * 0.20 + schema_conf * 0.20
                       + flow_conf * 0.20 + db_conf * 0.15))

        def label(v: int) -> str:
            if v >= 80: return "high"
            if v >= 55: return "medium"
            return "low"

        return {
            "architecture": arch_conf, "architecture_label": label(arch_conf),
            "api": api_conf, "api_label": label(api_conf),
            "schema": schema_conf, "schema_label": label(schema_conf),
            "workflow": flow_conf, "workflow_label": label(flow_conf),
            "database": db_conf, "database_label": label(db_conf),
            "overall": overall, "overall_label": label(overall),
            "content_coverage": int(content_ratio * 100),
            "note": "Confidence based on indexed content, symbols, and dependency graph.",
        }

    # ================================================================== #
    # PHASE 14 — RISK DETECTION                                           #
    # ================================================================== #

    def _analyze_risks(self, ctx: dict) -> list[dict]:
        risks: list[dict] = []
        scored = ctx["scored_files"]
        all_edges = ctx["all_edges"]
        content_map = ctx["content_map"]

        # Missing tests
        test_ratio = ctx["test_ratio"]
        if test_ratio < 0.05:
            risks.append({
                "type": "missing_tests",
                "severity": "high",
                "title": "Insufficient Test Coverage",
                "detail": f"Test coverage is {int(test_ratio*100)}%. Target ≥20% for production stability.",
                "files": [],
            })

        # Large files
        large = [f for f in scored if f["line_count"] > 500 and not f["is_test"]][:5]
        for f in large:
            risks.append({
                "type": "large_file",
                "severity": "medium",
                "title": f"Large File: {f['path'].split('/')[-1]}",
                "detail": f"{f['line_count']} lines — consider splitting into smaller modules.",
                "files": [f["path"]],
            })

        # Circular dependencies (simple cycle detection on top files)
        fid_to_path = {f["id"]: f["path"] for f in scored}
        adj: dict[str, list[str]] = defaultdict(list)
        for src, tgt, _, _ in all_edges[:_CIRCULAR_CHECK_LIMIT]:
            if src and tgt:
                adj[src].append(tgt)

        def has_cycle(start: str, visited: set, stack: set) -> bool:
            visited.add(start)
            stack.add(start)
            for nb in adj.get(start, [])[:5]:
                if nb not in visited:
                    if has_cycle(nb, visited, stack):
                        return True
                elif nb in stack:
                    return True
            stack.discard(start)
            return False

        visited_all: set[str] = set()
        circular_detected = 0
        for fid in list(adj.keys())[:30]:
            if fid not in visited_all:
                if has_cycle(fid, set(), set()):
                    circular_detected += 1
                visited_all.add(fid)

        if circular_detected > 0:
            risks.append({
                "type": "circular_dependency",
                "severity": "high",
                "title": f"Circular Dependencies Detected",
                "detail": f"Detected {circular_detected} potential circular dependency cycle(s) in the top files.",
                "files": [],
            })

        # High coupling (files with many inbound + outbound edges)
        high_coupling = [f for f in scored if (f["inbound"] + f["outbound"]) > 15 and not f["is_test"]][:3]
        for f in high_coupling:
            risks.append({
                "type": "tight_coupling",
                "severity": "medium",
                "title": f"Highly Coupled: {f['path'].split('/')[-1]}",
                "detail": f"{f['inbound']} inbound + {f['outbound']} outbound dependencies. Consider refactoring.",
                "files": [f["path"]],
            })

        # Missing error handling patterns
        no_err_handling = []
        for fid, content in list(content_map.items())[:20]:
            finfo = next((f for f in scored if f["id"] == fid), None)
            if not finfo or finfo["is_test"]:
                continue
            if finfo["language"] == "python" and "try" not in content and "except" not in content and len(content) > 200:
                no_err_handling.append(finfo["path"])
        if no_err_handling:
            risks.append({
                "type": "missing_error_handling",
                "severity": "medium",
                "title": "Files Without Error Handling",
                "detail": f"{len(no_err_handling)} file(s) appear to lack try/except blocks.",
                "files": no_err_handling[:4],
            })

        return risks

    # ================================================================== #
    # PHASE 15 — GAP ANALYSIS                                             #
    # ================================================================== #

    def _analyze_gaps(self, ctx: dict, intel: dict) -> list[dict]:
        gaps: list[dict] = []

        # Missing documentation
        doc_files = [r for r in ctx["file_rows"] if r[2] in ("markdown","rst") or "readme" in r[1].lower()]
        if not doc_files:
            gaps.append({
                "category": "documentation",
                "severity": "high",
                "title": "No README or Documentation Files Found",
                "recommendation": "Add README.md, API docs, and architecture decision records.",
            })

        # Missing API documentation
        apis = intel.get("apis") or []
        apis_without_docs = [a for a in apis if not a.get("request_model") and not a.get("response_model")]
        if len(apis_without_docs) > len(apis) * 0.5 and apis:
            gaps.append({
                "category": "api",
                "severity": "medium",
                "title": "API Endpoints Missing Schema Documentation",
                "recommendation": f"{len(apis_without_docs)}/{len(apis)} endpoints lack request/response model annotations.",
            })

        # Missing configuration documentation
        env_vars = intel.get("configuration") or []
        secrets = [e for e in env_vars if e.get("category") == "secret"]
        if secrets and not any(".env.example" in r[1].lower() for r in ctx["file_rows"]):
            gaps.append({
                "category": "configuration",
                "severity": "high",
                "title": "Missing .env.example File",
                "recommendation": f"Create .env.example documenting {len(secrets)} secret variables.",
            })

        # Missing monitoring / health checks
        health_present = any(
            "health" in f["path"].lower() or "metrics" in f["path"].lower()
            for f in ctx["scored_files"]
        )
        if not health_present:
            gaps.append({
                "category": "observability",
                "severity": "medium",
                "title": "No Health Check Endpoints Detected",
                "recommendation": "Implement /health and /metrics endpoints for production monitoring.",
            })

        # Missing CI/CD
        ci_present = any(
            ".github" in r[1] or "ci" in r[1].lower() or "pipeline" in r[1].lower()
            for r in ctx["file_rows"]
        )
        if not ci_present:
            gaps.append({
                "category": "deployment",
                "severity": "medium",
                "title": "No CI/CD Configuration Found",
                "recommendation": "Add GitHub Actions or equivalent CI pipeline.",
            })

        # Missing validation on API inputs
        apis_no_validation = [a for a in apis if not a.get("request_model") and a["method"] in ("POST","PUT","PATCH")]
        if apis_no_validation:
            gaps.append({
                "category": "validation",
                "severity": "medium",
                "title": "Mutating Endpoints Without Input Validation Models",
                "recommendation": f"{len(apis_no_validation)} POST/PUT/PATCH endpoint(s) have no documented input model.",
            })

        return gaps

    # ================================================================== #
    # PHASE 12 — AI REBUILD PROMPT GENERATOR                             #
    # ================================================================== #

    def _generate_rebuild_prompt(self, repository: Repository, ctx: dict, intel: dict) -> dict:
        """Generate AI coding agent prompts (Cursor, Kiro, Claude, OpenAI)."""
        # Build the comprehensive prompt body
        repo_name = repository.name or repository.repo_url.split("/")[-1]
        tech_stack = ctx["tech_stack"]
        arch_style = ctx["arch_style"]
        modules = ctx["modules"]
        apis = intel.get("apis") or []
        models = intel.get("data_models") or []
        env_vars = intel.get("configuration") or []
        db_schema = intel.get("database") or {}
        dep_info = intel.get("dependencies") or {}
        workflows = intel.get("workflows_detailed") or []

        be = ", ".join(tech_stack.get("backend", ["Python"])[:3]) or "Python"
        fe = ", ".join(tech_stack.get("frontend", [])[:2])
        db = ", ".join(tech_stack.get("database", [])[:2]) or "PostgreSQL"
        ai_libs = ", ".join(tech_stack.get("ai", [])[:2])
        infra = ", ".join(tech_stack.get("infrastructure", [])[:2])

        lang_list = [k for k, _ in ctx["lang_counts"].most_common(4)]
        top_modules = "\n".join(
            f"  - {m['name']}/  # {m['purpose']}"
            for m in modules[:8]
        )
        api_spec = "\n".join(
            f"  {a['method']:6} {a['path']:<35} → {a['handler'] or '(handler)'}"
            for a in apis[:20]
        )
        model_spec = "\n".join(
            f"  class {m['name']} ({m['type']}):\n"
            + "\n".join(f"    {f['name']}: {f['type']}" for f in m.get("fields",[])[:5])
            for m in models[:10]
        )
        env_spec = "\n".join(
            f"  {e['name']}=<{e.get('category','config')}>"
            for e in env_vars[:15]
        )
        db_spec = "\n".join(
            f"  Table: {t['name']} ({', '.join(c['name'] for c in t.get('columns',[])[:5])})"
            for t in (db_schema.get("tables") or [])[:8]
        )
        ext_pkgs = ", ".join(p["package"] for p in dep_info.get("top_external_packages",[])[:10])
        workflow_spec = "\n".join(
            f"  [{wf['name']}] trigger={wf.get('trigger','')} → "
            + " → ".join(wf.get("steps",[])[:4])
            for wf in workflows[:5]
        )

        folder_struct = f"""project-root/
├── backend/
│   ├── app/
{chr(10).join("│   │   ├── " + m["name"] + "/" for m in modules[:6] if not m.get("has_frontend"))}
│   ├── tests/
│   └── requirements.txt
""" + (f"""├── frontend/
│   ├── app/
│   ├── components/
│   └── package.json
""" if fe else "") + """├── .env.example
├── docker-compose.yml
└── README.md"""

        PROMPT_BODY = f"""# Rebuild Prompt: {repo_name}

## Project Type
{ctx['archetype_data'].get('primary_archetype','backend_api').replace('_',' ').title()}
Architecture: {arch_style}

## Tech Stack
- Backend: {be}
- Languages: {', '.join(lang_list)}
{f'- Frontend: {fe}' if fe else ''}
- Database: {db}
{f'- AI/ML: {ai_libs}' if ai_libs else ''}
{f'- Infrastructure: {infra}' if infra else ''}
- External Packages: {ext_pkgs or '(see requirements.txt)'}

## Folder Structure
```
{folder_struct}
```

## API Endpoints to Implement
```
{api_spec or '  (No routes detected — check route files manually)'}
```

## Data Models
```python
{model_spec or '  (No Pydantic/ORM models detected — define based on DB schema)'}
```

## Database Schema
```sql
{db_spec or '  (No tables detected — define based on data models)'}
```

## Environment Variables
```env
{env_spec or '  (No env vars detected — add as needed)'}
```

## Core Workflows
```
{workflow_spec or '  (Infer workflows from API endpoints and service layer)'}
```

## Implementation Instructions

### Step 1: Project Setup
Initialize a new project with {be} as the backend framework.
Set up the folder structure shown above exactly.
Configure environment variable loading from .env file.

### Step 2: Database Layer
Create the database schema with the tables listed above.
Set up ORM models (SQLAlchemy/Prisma) matching the data models.
Implement database migrations.
{"Create the following tables: " + ", ".join(t["name"] for t in (db_schema.get("tables") or [])[:5]) if db_schema.get("tables") else "Define tables based on the data models."}

### Step 3: Service Layer
Create a service class for each module listed in the folder structure.
Each service should handle one domain of business logic.
Services should depend on repositories/DAOs, not directly on the HTTP layer.
Modules to implement: {', '.join(m['name'] for m in modules[:6])}

### Step 4: API Layer
Implement all {len(apis)} detected API endpoints.
Every endpoint should:
- Validate input using the data models
- Call the appropriate service
- Return properly typed responses
- Handle errors with appropriate HTTP status codes

### Step 5: Authentication & Authorization
{('Implement JWT or session-based authentication.' if any('auth' in m['name'].lower() for m in modules) else 'Add authentication if needed.')}

### Step 6: Configuration
Create .env.example with all required environment variables.
Load configuration at startup and validate required values.

### Step 7: Testing
Write unit tests for each service class.
Write integration tests for each API endpoint.
Target test coverage: {max(int(ctx['test_ratio'] * 100), 20)}%

### Step 8: Observability
Add structured JSON logging.
Implement /health and /metrics endpoints.
Add request tracing with correlation IDs.
{f'''
### Step 9: Frontend
Initialize {fe} frontend project.
Implement these components matching the API endpoints.
Set up API client with proper error handling and loading states.
''' if fe else ''}

## Acceptance Criteria
- All {len(apis)} API endpoints return correct status codes
- Database migrations run without errors
- All data model validations are enforced
- Test coverage ≥ {max(int(ctx['test_ratio'] * 100), 20)}%
- Application starts with `docker-compose up`
- Health check endpoint returns 200
{f'- Frontend builds without TypeScript errors' if fe else ''}
{f'- Frontend successfully calls all API endpoints' if fe else ''}

## Important Notes
- Repository URL: {repository.repo_url}
- Total indexed files: {ctx['total_files']}
- This blueprint was generated by RepoBrain with {int(len(ctx['content_map']) / max(ctx['total_files'],1) * 100)}% content coverage
- Confidence: {intel.get('confidence',{}).get('overall',0)}%
"""

        # Variant prompts for different tools
        cursor_prompt = f"@workspace\n\nUsing the following architecture blueprint, rebuild the {repo_name} project:\n\n" + PROMPT_BODY

        kiro_prompt = f"Build the following system from scratch using the provided specifications:\n\n" + PROMPT_BODY

        claude_prompt = f"""<task>
Rebuild the {repo_name} application from scratch based on this reverse-engineered blueprint.
</task>

<blueprint>
{PROMPT_BODY}
</blueprint>

<instructions>
Implement each component step by step. After each step, confirm it works before proceeding.
Do not deviate from the specified tech stack or architecture without explaining why.
</instructions>"""

        openai_prompt = f"""You are a senior software engineer. Your task is to rebuild the {repo_name} application.

Here is the complete architecture blueprint extracted from the original codebase:

{PROMPT_BODY}

Begin with the project structure, then implement each layer in order.
Test each layer before moving to the next."""

        return {
            "base_prompt": PROMPT_BODY,
            "cursor_prompt": cursor_prompt,
            "kiro_prompt": kiro_prompt,
            "claude_prompt": claude_prompt,
            "openai_prompt": openai_prompt,
            "prompt_length": len(PROMPT_BODY),
        }

    # ================================================================== #
    # ORCHESTRATION — run all analyzers                                   #
    # ================================================================== #

    def _run_analyzers(self, repository: Repository, ctx: dict) -> dict:
        apis          = self._analyze_apis(ctx)
        data_models   = self._analyze_data_models(ctx)
        configuration = self._analyze_configuration(ctx)
        dependencies  = self._analyze_dependencies(ctx)
        call_graph    = self._analyze_call_graph(ctx)
        database      = self._analyze_database(ctx)
        integration   = self._analyze_integration(ctx)
        risks         = self._analyze_risks(ctx)

        intel: dict = {
            "apis": apis,
            "data_models": data_models,
            "configuration": configuration,
            "dependencies": dependencies,
            "call_graph": call_graph,
            "database": database,
            "integration": integration,
            "risks": risks,
            "gaps": [],  # filled after confidence
            "confidence": {},
            "diagrams": {},
            "rebuild_prompt": {},
            "workflows_detailed": [],
        }

        intel["confidence"] = self._compute_confidence(ctx, intel)
        intel["gaps"]       = self._analyze_gaps(ctx, intel)
        intel["diagrams"]   = self._build_diagram_data(ctx, intel)
        intel["rebuild_prompt"] = self._generate_rebuild_prompt(repository, ctx, intel)

        return intel

    # ================================================================== #
    # FINAL ASSEMBLY                                                       #
    # ================================================================== #

    def _assemble(self, repository: Repository, ctx: dict, intel: dict) -> dict:
        repo_id = repository.id

        # LLM context (compact — no raw code)
        llm_ctx = self._build_llm_context(repository, ctx, intel)

        provider = get_chat_provider()
        llm_sections: dict = {}
        generation_mode = "deterministic"
        llm_model = None
        if provider:
            try:
                llm_sections = self._call_llm(provider, llm_ctx)
                generation_mode = "llm_enhanced"
                llm_model = provider.model_name
            except Exception as e:
                logger.warning("LLM blueprint generation failed: %s", e)

        # Core sections (same as v1, enriched)
        project_overview     = self._build_project_overview(repository, ctx, llm_sections)
        technology_stack     = self._build_technology_stack(ctx["tech_stack"], ctx)
        architecture_overview = self._build_architecture_overview(ctx, ctx["arch_style"], llm_sections)
        major_modules        = self._build_major_modules(ctx["modules"], ctx["scored_files"], intel, llm_sections)
        core_workflows       = self._build_workflows(repository, ctx, ctx["flow_data"], intel, llm_sections)
        system_components    = self._build_system_components(ctx, ctx["tech_stack"])
        onboarding_guide     = self._build_onboarding_guide(ctx["scored_files"], ctx, llm_sections)
        build_plan           = self._build_build_plan_v2(ctx, ctx["tech_stack"], ctx["arch_style"], intel, llm_sections)

        return {
            "repo_id": repo_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generation_mode": generation_mode,
            "llm_model": llm_model,
            # Original 9 sections (backward-compatible)
            "project_overview": project_overview,
            "technology_stack": technology_stack,
            "architecture_overview": architecture_overview,
            "major_modules": major_modules,
            "core_workflows": core_workflows,
            "system_components": system_components,
            "onboarding_guide": onboarding_guide,
            "build_plan": build_plan,
            "coding_prompt": intel["rebuild_prompt"]["base_prompt"],
            # New sections 10-20
            "api_specification": intel["apis"],
            "data_models": intel["data_models"],
            "configuration_map": intel["configuration"],
            "dependency_graph": intel["dependencies"],
            "function_call_graph": intel["call_graph"],
            "database_schema": intel["database"],
            "frontend_backend_map": intel["integration"],
            "architecture_diagrams": intel["diagrams"],
            "rebuild_prompts": intel["rebuild_prompt"],
            "confidence_report": intel["confidence"],
            "repository_risks": intel["risks"],
            "gap_analysis": intel["gaps"],
            "metadata": {
                "total_files": ctx["total_files"],
                "total_edges": ctx["edge_count"],
                "test_ratio": ctx["test_ratio"],
                "languages": [k for k, _ in ctx["lang_counts"].most_common(5)],
                "architecture_style": ctx["arch_style"],
                "project_type": ctx["archetype_data"].get("primary_archetype","generic_codebase"),
                "apis_detected": len(intel["apis"]),
                "models_detected": len(intel["data_models"]),
                "tables_detected": len((intel["database"].get("tables") or [])),
                "env_vars_detected": len(intel["configuration"]),
                "risks_detected": len(intel["risks"]),
                "gaps_detected": len(intel["gaps"]),
                "content_coverage_pct": int(len(ctx["content_map"]) / max(ctx["total_files"],1) * 100),
                "overall_confidence": intel["confidence"].get("overall", 0),
            },
        }

    # ================================================================== #
    # LLM CONTEXT + CALL (enhanced)                                       #
    # ================================================================== #

    def _build_llm_context(self, repository: Repository, ctx: dict, intel: dict) -> str:
        scored = ctx["scored_files"]
        tech_stack = ctx["tech_stack"]
        modules = ctx["modules"]
        apis = intel.get("apis") or []
        models = intel.get("data_models") or []
        db = intel.get("database") or {}

        top_files = "\n".join(
            f"  {f['path']} | {f['language']} | {f['line_count']} lines | "
            f"symbols={f['symbols']} in={f['inbound']} out={f['outbound']}"
            for f in scored[:20]
        )
        stack_text = "\n".join(f"  {cat}: {', '.join(items)}" for cat, items in tech_stack.items() if items)
        api_summary = "\n".join(f"  {a['method']} {a['path']} → {a['handler']}" for a in apis[:12]) or "  None detected"
        model_summary = "\n".join(f"  {m['name']} ({m['type']}): {', '.join(f['name'] for f in m.get('fields',[])[:4])}" for m in models[:8]) or "  None detected"
        table_summary = "\n".join(f"  {t['name']}" for t in (db.get("tables") or [])[:8]) or "  None detected"
        mod_summary = "\n".join(f"  {m['name']}: {m['purpose']}" for m in modules[:8])
        arch_primary = ctx["archetype_data"].get("primary_archetype","generic_codebase")
        lang_str = ", ".join(f"{k}({v})" for k, v in ctx["lang_counts"].most_common(4))

        return f"""Repository: {repository.repo_url}
Name: {repository.name or repository.repo_url.split("/")[-1]}
Archetype: {arch_primary} | Architecture: {ctx['arch_style']}
Total Files: {ctx['total_files']} | Edges: {ctx['edge_count']} | Test Ratio: {int(ctx['test_ratio']*100)}%
Languages: {lang_str}

Tech Stack:
{stack_text}

Top 20 Files:
{top_files}

Modules:
{mod_summary}

Detected APIs ({len(apis)}):
{api_summary}

Data Models ({len(models)}):
{model_summary}

DB Tables ({len(db.get("tables",[]))}):
{table_summary}
"""

    def _call_llm(self, provider, context: str) -> dict:
        system_prompt = (
            "You are RepoBrain Blueprint Engine. "
            "Given ONLY the structured repository intelligence — never raw code — "
            "generate a precise reconstruction blueprint. "
            "Be technical and specific. Do not invent anything not in the context. "
            "Return valid JSON only — no markdown fences."
        )
        user_prompt = context + """

Return JSON with keys:
{
  "project_overview_description": "3-4 sentences: purpose, approach, key capabilities",
  "architecture_overview_explanation": "2-3 paragraphs: layers, interactions, responsibilities",
  "workflows": [{"name":"","trigger":"","steps":[""],"output":"","failure_points":[""]}],
  "onboarding_reading_order": ["file1","file2"],
  "onboarding_notes": "practical advice for new developer",
  "build_plan_steps": [{"step":1,"title":"","description":"","files_to_create":[""]}],
  "module_intelligence": [{"name":"","responsibilities":[""],"risk_level":"low|medium|high","complexity_score":1}]
}
Workflows: top 5. Build plan: 10 steps. Be concrete, reference actual files."""

        raw = provider.answer(system_prompt, user_prompt).strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-z]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)
        return json.loads(raw)

    # ================================================================== #
    # SECTION BUILDERS (v2 — enriched)                                    #
    # ================================================================== #

    def _build_project_overview(self, repository: Repository, ctx: dict, llm: dict) -> dict:
        arch = ctx["archetype_data"]
        primary = arch.get("primary_archetype","generic_codebase")
        archetypes = arch.get("archetypes",[])
        conf = archetypes[0].get("confidence","low") if archetypes else "low"
        langs = [k for k, _ in ctx["lang_counts"].most_common(3)]
        _TYPE_LABELS = {
            "backend_api":"Backend Service","fullstack_web":"Full Stack Application",
            "frontend_app":"Web App","cli_tool":"CLI Tool","ml_ai_project":"AI Platform",
            "data_pipeline":"Data Pipeline","library_sdk":"Library / SDK",
            "config_infra_repo":"Infrastructure","generic_codebase":"Software Project",
        }
        project_type = _TYPE_LABELS.get(primary,"Software Project")
        if llm.get("project_overview_description"):
            description = llm["project_overview_description"]
        else:
            repo_name = repository.name or repository.repo_url.split("/")[-1]
            lang_str = " and ".join(langs[:2]) if langs else "multiple languages"
            description = (
                f"{repo_name} is a {project_type.lower()} built with {lang_str}. "
                f"It follows a {ctx['arch_style']} architecture spanning {ctx['total_files']} files "
                f"with {ctx['edge_count']} tracked dependencies and "
                f"{int(ctx['test_ratio']*100)}% test coverage."
            )
        return {
            "project_type": project_type,
            "architecture_style": ctx["arch_style"],
            "primary_language": langs[0] if langs else "unknown",
            "description": description,
            "repository_url": repository.repo_url,
            "detection_confidence": conf,
        }

    def _build_technology_stack(self, tech_stack: dict, ctx: dict) -> dict:
        result = {cat: items for cat, items in tech_stack.items() if items}
        if not result:
            top_langs = [k for k, _ in ctx["lang_counts"].most_common(3)]
            result["backend"] = [l.capitalize() for l in top_langs[:2]]
        return result

    def _build_architecture_overview(self, ctx: dict, arch_style: str, llm: dict) -> dict:
        modules = ctx["modules"]
        explanation = llm.get("architecture_overview_explanation") or (
            f"The system follows a {arch_style} architecture. "
            f"Major structural layers include: {', '.join(m['name'] for m in modules[:6])}. "
            f"Dependencies between modules are tracked via {ctx['edge_count']} graph edges. "
            f"The codebase spans {ctx['total_files']} files with {int(ctx['test_ratio']*100)}% test coverage."
        )
        layers = [{"name":m["name"],"responsibility":m["purpose"],"file_count":m["file_count"]} for m in modules[:8]]
        return {"style": arch_style, "explanation": explanation, "layers": layers}

    def _build_major_modules(self, modules: list, scored: list, intel: dict, llm: dict) -> list[dict]:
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
                "complexity_score": li.get("complexity_score", 0),
            })
        return result

    def _build_workflows(self, repository: Repository, ctx: dict, flow_data: dict,
                          intel: dict, llm: dict) -> list[dict]:
        if llm.get("workflows"):
            wfs = []
            for wf in llm["workflows"][:5]:
                wfs.append({
                    "name": wf.get("name",""),
                    "trigger": wf.get("trigger",""),
                    "steps": wf.get("steps",[]),
                    "output": wf.get("output",""),
                    "failure_points": wf.get("failure_points",[]),
                    "services": [],
                })
            intel["workflows_detailed"] = wfs
            return wfs

        # Deterministic workflow detection
        scored = ctx["scored_files"]
        workflows = []
        _WF_PATTERNS = [
            ("ingest","index","import","parse"),   # ingestion
            ("search","query","retrieval","semantic"),   # search
            ("api","route","endpoint","handler"),   # API
            ("graph","dependency","edge"),   # graph
            ("worker","task","celery","job"),   # workers
            ("auth","login","token","session"),   # auth
        ]
        _WF_CONFIGS = [
            ("Repository / Data Ingestion","New data submitted","Indexed, queryable data store"),
            ("Semantic Search / Retrieval","User query submitted","Ranked search results"),
            ("API Request Handling","Incoming HTTP request","HTTP response to client"),
            ("Dependency Graph Analysis","Graph query requested","Impact report with affected files"),
            ("Background Task Processing","Task enqueued","Completed task stored"),
            ("Authentication / Authorization","Login attempt","Session token or JWT"),
        ]
        for keywords, (name, trigger, output) in zip(_WF_PATTERNS, _WF_CONFIGS):
            files = [f["path"] for f in scored if any(k in f["path"].lower() for k in keywords)]
            if files:
                steps = _WF_STEP_MAP.get(name, ["Process request","Execute logic","Return result"])
                workflows.append({
                    "name": name, "trigger": trigger,
                    "steps": steps, "output": output,
                    "failure_points": ["Database unavailable","Timeout","Invalid input"],
                    "services": [f.split("/")[-1] for f in files[:3]],
                })
        if not workflows:
            workflows.append({
                "name":"Core Application Flow","trigger":"User or system action",
                "steps":["Accept input","Process with business logic","Persist results","Return output"],
                "output":"Result delivered to caller","failure_points":[],"services":[],
            })

        intel["workflows_detailed"] = workflows[:5]
        return workflows[:5]

    def _build_system_components(self, ctx: dict, tech_stack: dict) -> dict:
        scored = ctx["scored_files"]
        services, apis_list, databases, storage, background_jobs = [], [], [], [], []
        for m in ctx["modules"][:6]:
            if any(k in m["name"].lower() for k in ("service","engine","processor","manager")):
                services.append({"name": m["name"], "purpose": m["purpose"]})
        for f in scored[:30]:
            if any(k in f["path"].lower() for k in ("api/v","routes/","endpoints/","controllers/")):
                api_name = f["path"].split("/")[-2] if "/" in f["path"] else f["path"]
                if api_name not in [a["name"] for a in apis_list]:
                    apis_list.append({"name": api_name, "path": f["path"]})
        for db_tech in tech_stack.get("database",[]):
            databases.append({"name": db_tech, "type": "database"})
        for f in scored[:50]:
            if any(k in f["path"].lower() for k in ("storage","s3","minio","blob","upload","media")):
                storage.append({"name": "File Storage", "path": f["path"]})
                break
        for f in scored[:30]:
            if any(k in f["path"].lower() for k in ("worker","task","celery","job")):
                background_jobs.append({"name": f["path"].split("/")[-1], "path": f["path"]})
        return {
            "services": services[:5], "apis": apis_list[:8],
            "databases": databases[:5], "storage": storage[:3],
            "background_jobs": background_jobs[:5],
        }

    def _build_onboarding_guide(self, scored: list, ctx: dict, llm: dict) -> dict:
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
            "Start with config files to understand the project setup. "
            "Follow entrypoints to trace the main execution flow. "
            "Study the service layer before diving into individual modules."
        )
        return {
            "recommended_reading_order": reading_order[:10],
            "recommended_modules": [m["name"] for m in ctx["modules"][:5]],
            "high_attention_files": [h["path"] for h in ctx["hotspots"][:3]],
            "notes": notes,
        }

    def _build_build_plan_v2(self, ctx: dict, tech_stack: dict, arch_style: str,
                              intel: dict, llm: dict) -> list[dict]:
        if llm.get("build_plan_steps"):
            return [{"step": s.get("step",i+1), "title": s.get("title",""),
                     "description": s.get("description",""),
                     "files_to_create": s.get("files_to_create",[])}
                    for i, s in enumerate(llm["build_plan_steps"][:10])]

        # Deterministic - reference actual repo findings
        modules     = ctx["modules"]
        apis        = intel.get("apis") or []
        db          = intel.get("database") or {}
        be          = tech_stack.get("backend",["Python"])
        fe          = tech_stack.get("frontend",[])
        dbs         = tech_stack.get("database",[])
        ai_libs     = tech_stack.get("ai",[])
        repo_name   = ctx["archetype_data"].get("primary_archetype","project")

        steps = []
        n = 1

        steps.append({"step":n,"title":"Project Scaffolding",
            "description":f"Initialize repository. Create folder structure with: {', '.join(m['name'] for m in modules[:5])}. Configure linting and formatting.",
            "files_to_create":["README.md","docker-compose.yml",".env.example","pyproject.toml"]})
        n+=1

        if be:
            steps.append({"step":n,"title":f"Backend Setup ({', '.join(be[:2])})",
                "description":f"Initialize {', '.join(be[:2])} application. Add CORS middleware, health check endpoint, request logging, and error handlers.",
                "files_to_create":["app/main.py","app/core/config.py","app/core/exceptions.py"]})
            n+=1

        if dbs:
            tables = ", ".join(t["name"] for t in (db.get("tables") or [])[:5]) or "core domain tables"
            steps.append({"step":n,"title":f"Database Layer ({', '.join(dbs[:2])})",
                "description":f"Set up {', '.join(dbs[:2])}. Create ORM models. Write migrations for: {tables}.",
                "files_to_create":["app/db/models.py","app/db/session.py","alembic.ini"]})
            n+=1

        if modules:
            service_mods = [m for m in modules if "service" in m["name"].lower() or "engine" in m["name"].lower()][:3]
            if service_mods:
                steps.append({"step":n,"title":"Service Layer",
                    "description":f"Implement business logic services: {', '.join(m['name'] for m in service_mods)}. Each service handles one domain.",
                    "files_to_create":[f"app/services/{m['name']}.py" for m in service_mods]})
                n+=1

        if apis:
            steps.append({"step":n,"title":f"API Layer ({len(apis)} endpoints)",
                "description":f"Implement all {len(apis)} detected endpoints. Add input validation, response models, and proper HTTP status codes.",
                "files_to_create":["app/api/router.py"]+[f"app/api/v1/{m['name']}.py" for m in modules[:3] if "api" in m.get("purpose","").lower()]})
            n+=1

        if ai_libs:
            steps.append({"step":n,"title":f"AI / Embedding Layer ({', '.join(ai_libs[:2])})",
                "description":f"Integrate {', '.join(ai_libs[:2])}. Implement embedding pipeline, vector store, and retrieval.",
                "files_to_create":["app/services/embedding_service.py","app/services/rag_service.py"]})
            n+=1

        if any("worker" in f["path"].lower() or "celery" in f["path"].lower() for f in ctx["scored_files"][:30]):
            steps.append({"step":n,"title":"Background Jobs",
                "description":"Set up task queue workers. Implement async pipelines for long-running operations.",
                "files_to_create":["app/workers/celery_app.py","app/workers/tasks.py"]})
            n+=1

        if fe:
            steps.append({"step":n,"title":f"Frontend ({', '.join(fe[:2])})",
                "description":f"Initialize {', '.join(fe[:2])} project. Set up routing, API client, and core components.",
                "files_to_create":["package.json","app/layout.tsx","lib/api.ts"]})
            n+=1
            steps.append({"step":n,"title":"Frontend–Backend Integration",
                "description":"Connect frontend to API. Implement loading states, error boundaries, and data fetching.",
                "files_to_create":["hooks/useApi.ts","components/ErrorBoundary.tsx"]})
            n+=1

        steps.append({"step":n,"title":"Testing & Observability",
            "description":f"Write tests targeting {max(int(ctx['test_ratio']*100),20)}% coverage. Add structured logging and /metrics endpoint.",
            "files_to_create":["tests/conftest.py","tests/test_api.py"]})

        return steps

    # ================================================================== #
    # TECH STACK DETECTION (unchanged from v1)                            #
    # ================================================================== #

    def _detect_tech_stack(self, repository: Repository, paths_blob: str, lang_counts: Counter) -> dict:
        stack: dict[str,list[str]] = {"frontend":[],"backend":[],"database":[],"ai":[],"infrastructure":[]}
        existing_fw: list[str] = []
        try:
            fw_str = repository.detected_frameworks or ""
            existing_fw = [f.strip() for f in fw_str.split(",") if f.strip()]
        except Exception:
            pass
        for keyword, label in _FRAMEWORK_PATTERNS.items():
            if keyword in paths_blob or any(keyword in fw.lower() for fw in existing_fw):
                cat = self._categorize_tech(keyword)
                if label not in stack[cat]:
                    stack[cat].append(label)
        _FRONTEND_LANGS = {"javascript","typescript","css","scss","html"}
        _BACKEND_LANGS  = {"python","java","go","rust","ruby","php","scala","kotlin"}
        for lang, _ in lang_counts.most_common(5):
            l = lang.lower()
            if l in _BACKEND_LANGS and lang not in stack["backend"]:
                stack["backend"].append(lang.capitalize())
            elif l in _FRONTEND_LANGS and l not in ("css","scss","html"):
                if lang not in stack["frontend"]:
                    stack["frontend"].append(lang.capitalize())
        for cat in stack:
            stack[cat] = list(dict.fromkeys(stack[cat]))[:5]
        return stack

    def _categorize_tech(self, keyword: str) -> str:
        _FRONTEND = {"react","next","vue","nuxt","angular","svelte","gatsby","vite","tailwind","chakra"}
        _BACKEND  = {"fastapi","flask","django","express","nestjs","spring","rails","gin","fiber","actix","axum","celery","alembic","sqlalchemy","pydantic"}
        _DATABASE = {"postgres","postgresql","mysql","sqlite","mongodb","redis","neo4j","cassandra","elasticsearch"}
        _AI       = {"openai","anthropic","gemini","langchain","llamaindex","huggingface","sentence-transformers","transformers","chroma","pinecone","weaviate","qdrant","milvus","faiss"}
        _INFRA    = {"docker","kubernetes","terraform"}
        if keyword in _FRONTEND: return "frontend"
        if keyword in _BACKEND:  return "backend"
        if keyword in _DATABASE: return "database"
        if keyword in _AI:       return "ai"
        if keyword in _INFRA:    return "infrastructure"
        return "backend"

    def _detect_architecture_style(self, paths_blob: str, tech_stack: dict) -> str:
        scores: dict[str,int] = {k: 0 for k in _ARCH_KEYWORDS}
        for style, keywords in _ARCH_KEYWORDS.items():
            for kw in keywords:
                if kw in paths_blob:
                    scores[style] += 1
        if tech_stack.get("infrastructure"): scores["microservices"] += 2
        if tech_stack.get("ai"):             scores["layered"] += 1
        best = max(scores, key=lambda k: scores[k])
        if scores[best] == 0: return "Layered"
        return {"microservices":"Microservices","event_driven":"Event-Driven","layered":"Layered",
                "modular_monolith":"Modular Monolith","service_oriented":"Service-Oriented"}.get(best,"Layered")

    def _detect_modules(self, scored_files: list[dict], file_rows: list) -> list[dict]:
        dir_files: dict[str,list[dict]] = defaultdict(list)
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

    def _infer_module_purpose(self, name: str, files: list[dict]) -> str:
        n = name.lower()
        _PURPOSES = {
            "api":"API layer — HTTP routing and request/response",
            "services":"Service layer — business logic and orchestration",
            "models":"Data models — ORM/schema definitions",
            "db":"Database layer — sessions, migrations, models",
            "routes":"Route handlers — URL mapping and controllers",
            "auth":"Authentication and authorization",
            "graph":"Graph engine — dependency and knowledge graph",
            "embeddings":"Embedding generation and vector operations",
            "search":"Search and retrieval",
            "workers":"Background workers and async task processing",
            "agents":"AI agent orchestration",
            "parsers":"Code parsing and AST extraction",
            "components":"UI components","pages":"Frontend pages",
            "hooks":"React hooks and state management",
            "utils":"Shared utilities and helpers",
            "config":"Configuration management",
            "tests":"Test suite","scripts":"Build/dev scripts",
            "lib":"Shared library code","core":"Core infrastructure",
            "schemas":"Pydantic/validation schemas",
        }
        for key, purpose in _PURPOSES.items():
            if key in n: return purpose
        langs = [f["language"] for f in files]
        if "typescript" in langs or "javascript" in langs: return "Frontend module"
        if "python" in langs: return "Backend module"
        return f"Module: {name}"

    def _is_entrypoint(self, path: str) -> bool:
        n = path.lower()
        keywords = ["main.py","__main__.py","app.py","server.py","index.js",
                    "index.ts","main.ts","main.js","cli.py","manage.py",
                    "run.py","wsgi.py","asgi.py"]
        if any(n.endswith(k) for k in keywords): return True
        if "/cmd/" in n or "/bin/" in n: return True
        return False


# ---------------------------------------------------------------------------
# Workflow step library
# ---------------------------------------------------------------------------
_WF_STEP_MAP: dict[str, list[str]] = {
    "Repository / Data Ingestion": [
        "Clone or receive data source",
        "Parse files and extract symbols",
        "Build dependency graph",
        "Generate embeddings",
        "Index into database",
        "Update status to ready",
    ],
    "Semantic Search / Retrieval": [
        "Receive search query",
        "Encode query into embedding vector",
        "Run vector similarity search",
        "Apply graph-based re-ranking",
        "Return top-K results with context",
    ],
    "API Request Handling": [
        "Route request to handler",
        "Validate input with schema",
        "Execute service layer logic",
        "Persist or query database",
        "Serialize and return response",
    ],
    "Dependency Graph Analysis": [
        "Load dependency edges from database",
        "Traverse graph (BFS/DFS)",
        "Score nodes by centrality and risk",
        "Identify affected downstream files",
        "Return impact report",
    ],
    "Background Task Processing": [
        "Task enqueued in Redis/broker",
        "Worker picks up task",
        "Execute long-running operation",
        "Update task status in database",
        "Emit completion event",
    ],
    "Authentication / Authorization": [
        "Receive credentials",
        "Validate against user store",
        "Issue JWT or session token",
        "Attach user context to request",
        "Enforce role-based access",
    ],
}
