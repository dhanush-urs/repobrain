"""
BlueprintService — Reverse-engineering system that generates a complete
software architecture blueprint from an indexed repository.

Strategy:
  1. Gather structured intelligence from existing DB tables and services
  2. Build a compact context package (no raw code sent to LLM)
  3. Use Gemini to generate rich narrative sections
  4. Fall back to deterministic generation if LLM unavailable
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func as sqlfunc, select, text as sql_text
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
    # Frontend
    "react": "React", "next": "Next.js", "vue": "Vue.js", "nuxt": "Nuxt.js",
    "angular": "Angular", "svelte": "Svelte", "gatsby": "Gatsby",
    "vite": "Vite", "tailwind": "Tailwind CSS", "chakra": "Chakra UI",
    # Backend
    "fastapi": "FastAPI", "flask": "Flask", "django": "Django",
    "express": "Express.js", "nestjs": "NestJS", "spring": "Spring Boot",
    "rails": "Ruby on Rails", "gin": "Gin", "fiber": "Fiber",
    "actix": "Actix Web", "axum": "Axum",
    # Databases
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "mysql": "MySQL",
    "sqlite": "SQLite", "mongodb": "MongoDB", "redis": "Redis",
    "neo4j": "Neo4j", "cassandra": "Cassandra", "elasticsearch": "Elasticsearch",
    # Vector DBs
    "chroma": "ChromaDB", "pinecone": "Pinecone", "weaviate": "Weaviate",
    "qdrant": "Qdrant", "milvus": "Milvus", "faiss": "FAISS",
    # AI
    "openai": "OpenAI", "anthropic": "Anthropic", "gemini": "Google Gemini",
    "langchain": "LangChain", "llamaindex": "LlamaIndex", "huggingface": "HuggingFace",
    "sentence-transformers": "Sentence Transformers", "transformers": "Transformers",
    "celery": "Celery", "alembic": "Alembic", "sqlalchemy": "SQLAlchemy",
    "pydantic": "Pydantic", "pytest": "pytest", "docker": "Docker",
    "kubernetes": "Kubernetes", "terraform": "Terraform",
}

_ARCH_KEYWORDS = {
    "microservices": ["docker-compose", "kubernetes", "k8s", "service-mesh", "envoy"],
    "event_driven": ["kafka", "rabbitmq", "pubsub", "event", "queue", "celery", "worker"],
    "layered": ["controller", "service", "repository", "model", "api", "route", "handler"],
    "modular_monolith": ["module", "domain", "feature", "package", "internal"],
    "service_oriented": ["service", "client", "provider", "gateway", "proxy"],
}


class BlueprintService:
    def __init__(self, db: Session):
        self.db = db
        self.risk_service = RiskService(db)

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def generate(self, repository: Repository) -> dict:
        """Build a full blueprint for the given repository."""
        ctx = self._gather_context(repository)
        blueprint = self._build_blueprint(repository, ctx)
        return blueprint

    # ------------------------------------------------------------------ #
    # Context Gathering — structured intelligence, no raw code            #
    # ------------------------------------------------------------------ #

    def _gather_context(self, repository: Repository) -> dict:
        repo_id = repository.id

        file_rows = list(self.db.execute(
            select(File.id, File.path, File.language, File.file_kind,
                   File.line_count, File.is_generated, File.is_vendor, File.is_test)
            .where(File.repository_id == repo_id)
        ).all())

        file_ids = [r[0] for r in file_rows]
        total_files = len(file_rows)

        # Symbol counts per file
        sym_counts: dict[str, int] = {}
        in_counts: dict[str, int] = {}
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

        # Score each file for importance
        scored_files = []
        for row in file_rows:
            fid, path, lang, kind, lc, is_gen, is_vendor, is_test = row
            if is_gen or is_vendor:
                continue
            # Infer is_frontend from path/language
            is_frontend = bool(lang and lang.lower() in ("javascript", "typescript", "css", "scss", "html")) \
                or any(k in path.lower() for k in ("/app/", "/pages/", "/components/", "/hooks/", "/src/"))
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
                "is_test": bool(is_test),
                "is_frontend": is_frontend,
                "score": round(score, 2),
                "is_entrypoint": self._is_entrypoint(path),
            })
        scored_files.sort(key=lambda x: -x["score"])

        # Language stats
        lang_counts: Counter = Counter(r[2] for r in file_rows if r[2])
        loc_by_lang: Counter = Counter()
        for r in file_rows:
            if r[2] and r[4]:
                loc_by_lang[r[2]] += r[4]

        # Detect tech stack from file paths and repo metadata
        all_paths_blob = " ".join(r[1].lower() for r in file_rows)
        tech_stack = self._detect_tech_stack(repository, all_paths_blob, lang_counts)

        # Detect architecture style
        arch_style = self._detect_architecture_style(all_paths_blob, tech_stack)

        # Detect modules from directory structure
        modules = self._detect_modules(scored_files, file_rows)

        # Get hotspots / risk data
        hotspots = []
        try:
            hotspots = self.risk_service.get_hotspots(repo_id, limit=10)
        except Exception as e:
            logger.debug("hotspot fetch failed: %s", e)

        # Get archetype data
        archetype_data: dict = {}
        try:
            from app.services.archetype_service import ArchetypeService
            archetype_data = ArchetypeService(self.db).detect_archetypes(repo_id)
        except Exception as e:
            logger.debug("archetype detection failed: %s", e)

        # Get flow data
        flow_data: dict = {}
        try:
            from app.services.flow_service import RepoTopology, _flow_primary
            topo = RepoTopology(self.db, repo_id)
            topo.load()
            flow_data = _flow_primary(topo, "", 4)
        except Exception as e:
            logger.debug("flow data fetch failed: %s", e)

        # Get entrypoint data
        entrypoint_data: dict = {}
        try:
            from app.services.entrypoint_service import EntrypointService
            entrypoint_data = EntrypointService(self.db).detect_entrypoints(
                repo_id, archetype=archetype_data.get("primary_archetype", "generic_codebase")
            )
        except Exception as e:
            logger.debug("entrypoint detection failed: %s", e)

        # Graph metrics
        edge_count = 0
        try:
            edge_count = self.db.scalar(
                select(sqlfunc.count(DependencyEdge.id))
                .where(DependencyEdge.repository_id == repo_id)
            ) or 0
        except Exception:
            pass

        test_files = [r for r in file_rows if r[7]]
        source_files = [r for r in file_rows if not r[5] and not r[6] and not r[7]]
        test_ratio = len(test_files) / max(len(test_files) + len(source_files), 1)

        return {
            "file_rows": file_rows,
            "scored_files": scored_files,
            "hotspots": hotspots,
            "archetype_data": archetype_data,
            "entrypoint_data": entrypoint_data,
            "flow_data": flow_data,
            "lang_counts": lang_counts,
            "loc_by_lang": loc_by_lang,
            "tech_stack": tech_stack,
            "arch_style": arch_style,
            "modules": modules,
            "total_files": total_files,
            "edge_count": edge_count,
            "test_files": test_files,
            "source_files": source_files,
            "test_ratio": round(test_ratio, 3),
            "all_paths_blob": all_paths_blob,
        }

    # ------------------------------------------------------------------ #
    # Tech Stack Detection                                                 #
    # ------------------------------------------------------------------ #

    def _detect_tech_stack(self, repository: Repository, paths_blob: str, lang_counts: Counter) -> dict:
        stack: dict[str, list[str]] = {
            "frontend": [], "backend": [], "database": [], "ai": [], "infrastructure": [],
        }

        # From detected_frameworks field
        existing_fw: list[str] = []
        try:
            fw_str = repository.detected_frameworks or ""
            existing_fw = [f.strip() for f in fw_str.split(",") if f.strip()]
        except Exception:
            pass

        # Pattern match against all paths
        for keyword, label in _FRAMEWORK_PATTERNS.items():
            if keyword in paths_blob or any(keyword in fw.lower() for fw in existing_fw):
                cat = self._categorize_tech(keyword)
                if label not in stack[cat]:
                    stack[cat].append(label)

        # Add languages as backend/frontend indicators
        top_langs = [k for k, _ in lang_counts.most_common(5)]
        _FRONTEND_LANGS = {"javascript", "typescript", "css", "scss", "html"}
        _BACKEND_LANGS = {"python", "java", "go", "rust", "ruby", "php", "scala", "kotlin"}

        for lang in top_langs:
            l = lang.lower()
            if l in _BACKEND_LANGS and lang not in stack["backend"]:
                stack["backend"].append(lang.capitalize())
            elif l in _FRONTEND_LANGS and l not in ("css", "scss", "html"):
                if lang not in stack["frontend"]:
                    stack["frontend"].append(lang.capitalize())

        # Deduplicate
        for cat in stack:
            stack[cat] = list(dict.fromkeys(stack[cat]))[:5]

        return stack

    def _categorize_tech(self, keyword: str) -> str:
        _FRONTEND = {"react", "next", "vue", "nuxt", "angular", "svelte", "gatsby", "vite", "tailwind", "chakra"}
        _BACKEND = {"fastapi", "flask", "django", "express", "nestjs", "spring", "rails", "gin", "fiber", "actix", "axum",
                    "celery", "alembic", "sqlalchemy", "pydantic"}
        _DATABASE = {"postgres", "postgresql", "mysql", "sqlite", "mongodb", "redis", "neo4j", "cassandra", "elasticsearch"}
        _AI = {"openai", "anthropic", "gemini", "langchain", "llamaindex", "huggingface", "sentence-transformers",
               "transformers", "chroma", "pinecone", "weaviate", "qdrant", "milvus", "faiss"}
        _INFRA = {"docker", "kubernetes", "terraform"}
        if keyword in _FRONTEND: return "frontend"
        if keyword in _BACKEND: return "backend"
        if keyword in _DATABASE: return "database"
        if keyword in _AI: return "ai"
        if keyword in _INFRA: return "infrastructure"
        return "backend"

    def _detect_architecture_style(self, paths_blob: str, tech_stack: dict) -> str:
        scores: dict[str, int] = {k: 0 for k in _ARCH_KEYWORDS}
        for style, keywords in _ARCH_KEYWORDS.items():
            for kw in keywords:
                if kw in paths_blob:
                    scores[style] += 1
        # Microservices signals from infra
        if tech_stack.get("infrastructure"):
            scores["microservices"] += 2
        if tech_stack.get("ai"):
            # AI platforms lean toward layered/service-oriented
            scores["layered"] += 1
        best = max(scores, key=lambda k: scores[k])
        if scores[best] == 0:
            return "Layered"
        labels = {
            "microservices": "Microservices",
            "event_driven": "Event-Driven",
            "layered": "Layered",
            "modular_monolith": "Modular Monolith",
            "service_oriented": "Service-Oriented",
        }
        return labels.get(best, "Layered")

    # ------------------------------------------------------------------ #
    # Module Detection from Directory Structure                           #
    # ------------------------------------------------------------------ #

    def _detect_modules(self, scored_files: list[dict], file_rows: list) -> list[dict]:
        """Group files into logical modules by directory."""
        dir_files: dict[str, list[dict]] = defaultdict(list)
        for f in scored_files:
            parts = f["path"].split("/")
            # Use top-2 directory levels as module key
            if len(parts) >= 3:
                mod_dir = "/".join(parts[:3])
            elif len(parts) >= 2:
                mod_dir = "/".join(parts[:2])
            else:
                mod_dir = parts[0]
            dir_files[mod_dir].append(f)

        # Score modules by aggregate importance
        modules = []
        for dir_path, files in dir_files.items():
            if len(files) < 1:
                continue
            dir_name = dir_path.split("/")[-1]
            total_score = sum(f["score"] for f in files)
            langs = list({f["language"] for f in files if f["language"] != "unknown"})
            key_files = sorted(files, key=lambda x: -x["score"])[:3]
            deps = list({d for f in files for d in [] })  # placeholder
            purpose = self._infer_module_purpose(dir_name, files)
            modules.append({
                "name": dir_name,
                "directory": dir_path,
                "purpose": purpose,
                "file_count": len(files),
                "languages": langs[:3],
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
            "api": "API layer — handles HTTP routing and request/response",
            "services": "Service layer — business logic and orchestration",
            "models": "Data models — ORM/schema definitions",
            "db": "Database layer — sessions, migrations, and models",
            "routes": "Route handlers — URL mapping and controllers",
            "auth": "Authentication and authorization",
            "graph": "Graph engine — dependency and knowledge graph",
            "embeddings": "Embedding generation and vector operations",
            "search": "Search and retrieval",
            "workers": "Background workers and async task processing",
            "agents": "AI agent orchestration",
            "parsers": "Code parsing and AST extraction",
            "components": "UI components",
            "pages": "Frontend pages and views",
            "hooks": "React hooks and state management",
            "utils": "Shared utilities and helpers",
            "config": "Configuration management",
            "tests": "Test suite",
            "scripts": "Build/dev scripts and tooling",
            "lib": "Shared library code",
            "core": "Core application infrastructure",
            "schemas": "Pydantic/validation schemas",
        }
        for key, purpose in _PURPOSES.items():
            if key in n:
                return purpose
        # Infer from files
        langs = [f["language"] for f in files]
        if "typescript" in langs or "javascript" in langs:
            return "Frontend module"
        if "python" in langs:
            return "Backend module"
        return f"Module: {name}"

    # ------------------------------------------------------------------ #
    # Blueprint Assembly                                                   #
    # ------------------------------------------------------------------ #

    def _build_blueprint(self, repository: Repository, ctx: dict) -> dict:
        repo_id = repository.id
        scored = ctx["scored_files"]
        tech_stack = ctx["tech_stack"]
        arch_style = ctx["arch_style"]
        modules = ctx["modules"]
        flow_data = ctx["flow_data"]
        entrypoint_data = ctx["entrypoint_data"]
        archetype_data = ctx["archetype_data"]
        hotspots = ctx["hotspots"]
        lang_counts = ctx["lang_counts"]

        # Build structured context package for LLM
        llm_context = self._build_llm_context(repository, ctx)

        # Try LLM enhancement
        provider = get_chat_provider()
        llm_sections: dict = {}
        generation_mode = "deterministic"
        llm_model = None

        if provider:
            try:
                llm_sections = self._call_llm(provider, llm_context)
                generation_mode = "llm_enhanced"
                llm_model = provider.model_name
            except Exception as e:
                logger.warning("LLM blueprint generation failed, using deterministic: %s", e)

        # Build each section (LLM or deterministic fallback)
        project_overview = self._build_project_overview(repository, ctx, llm_sections)
        technology_stack = self._build_technology_stack(tech_stack, ctx)
        architecture_overview = self._build_architecture_overview(ctx, arch_style, llm_sections)
        major_modules = self._build_major_modules(modules, scored, llm_sections)
        core_workflows = self._build_workflows(repository, ctx, flow_data, llm_sections)
        system_components = self._build_system_components(ctx, tech_stack)
        onboarding_guide = self._build_onboarding_guide(scored, ctx, llm_sections)
        build_plan = self._build_build_plan(ctx, tech_stack, arch_style, llm_sections)
        coding_prompt = self._build_coding_prompt(repository, ctx, tech_stack, arch_style, llm_sections)

        return {
            "repo_id": repo_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generation_mode": generation_mode,
            "llm_model": llm_model,
            "project_overview": project_overview,
            "technology_stack": technology_stack,
            "architecture_overview": architecture_overview,
            "major_modules": major_modules,
            "core_workflows": core_workflows,
            "system_components": system_components,
            "onboarding_guide": onboarding_guide,
            "build_plan": build_plan,
            "coding_prompt": coding_prompt,
            "metadata": {
                "total_files": ctx["total_files"],
                "total_edges": ctx["edge_count"],
                "test_ratio": ctx["test_ratio"],
                "languages": [k for k, _ in lang_counts.most_common(5)],
                "architecture_style": arch_style,
                "project_type": archetype_data.get("primary_archetype", "generic_codebase"),
            },
        }

    # ------------------------------------------------------------------ #
    # LLM Context Package                                                  #
    # ------------------------------------------------------------------ #

    def _build_llm_context(self, repository: Repository, ctx: dict) -> str:
        """Build a compact, structured context package. Never sends raw code."""
        scored = ctx["scored_files"]
        tech_stack = ctx["tech_stack"]
        modules = ctx["modules"]
        flow_data = ctx["flow_data"]
        hotspots = ctx["hotspots"]
        lang_counts = ctx["lang_counts"]
        arch_style = ctx["arch_style"]
        archetype_data = ctx["archetype_data"]

        top_files = "\n".join(
            f"  - {f['path']} | lang={f['language']} | kind={f['file_kind']} "
            f"| lines={f['line_count']} | symbols={f['symbols']} "
            f"| inbound={f['inbound']} | outbound={f['outbound']} "
            f"| entrypoint={f['is_entrypoint']}"
            for f in scored[:25]
        )

        modules_text = "\n".join(
            f"  - {m['name']} ({m['directory']}) | {m['file_count']} files | purpose: {m['purpose']}"
            for m in modules[:10]
        )

        hotspot_text = "\n".join(
            f"  - {h['path']} | risk={h['risk_score']} | level={h['risk_level']}"
            for h in hotspots[:5]
        ) or "  None"

        stack_text = "\n".join(
            f"  {cat}: {', '.join(items)}" for cat, items in tech_stack.items() if items
        )

        flow_summary = ""
        if flow_data and flow_data.get("paths"):
            nodes = flow_data["paths"][0].get("nodes", [])
            if nodes:
                flow_summary = " → ".join(n.get("label", "") for n in nodes[:6])

        top_langs = ", ".join(f"{k}({v})" for k, v in lang_counts.most_common(5))
        arch_primary = archetype_data.get("primary_archetype", "generic_codebase")

        return f"""Repository: {repository.repo_url}
Name: {repository.name or repository.repo_url.split("/")[-1]}
Branch: {repository.default_branch}
Total Files: {ctx['total_files']}
Total Edges (dependency graph): {ctx['edge_count']}
Test Coverage: {int(ctx['test_ratio'] * 100)}%

Languages (files): {top_langs}
Detected Archetype: {arch_primary}
Detected Architecture Style: {arch_style}

Technology Stack:
{stack_text}

Top 25 Most Important Files:
{top_files}

Detected Modules:
{modules_text}

Risk Hotspots:
{hotspot_text}

Primary Execution Flow: {flow_summary or "Not detected"}
"""

    # ------------------------------------------------------------------ #
    # LLM Call                                                             #
    # ------------------------------------------------------------------ #

    def _call_llm(self, provider, context: str) -> dict:
        system_prompt = (
            "You are RepoBrain Blueprint Generator. "
            "Given ONLY the structured repository intelligence below (no raw source code), "
            "generate a precise software architecture blueprint. "
            "Be technical and specific. Do not invent technologies not present in the context. "
            "Respond with valid JSON only — no markdown fences, no explanation outside JSON."
        )

        user_prompt = f"""{context}

Generate a JSON object with these exact keys:
{{
  "project_overview_description": "3-4 sentences describing what this system does, its purpose, and architectural approach",
  "architecture_overview_explanation": "2-3 paragraphs explaining the layered structure, how layers interact, and key responsibilities",
  "workflows": [
    {{
      "name": "workflow name",
      "trigger": "what triggers this workflow",
      "steps": ["step 1", "step 2", "step 3"],
      "output": "what this workflow produces"
    }}
  ],
  "onboarding_reading_order": ["file_or_concept_1", "file_or_concept_2"],
  "onboarding_notes": "paragraph of advice for a new developer joining this project",
  "build_plan_steps": [
    {{"step": 1, "title": "Setup X", "description": "What to do and why"}}
  ],
  "coding_prompt": "A complete prompt for an AI coding assistant (Cursor/Kiro/Copilot) to recreate this type of system from scratch. Should include the tech stack, architecture decisions, key modules to build, and acceptance criteria."
}}

Limit workflows to the 5 most important. Limit build_plan_steps to 10 steps. Be concrete."""

        raw = provider.answer(system_prompt, user_prompt)

        # Strip markdown fences if present
        raw = raw.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-z]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)

        return json.loads(raw)

    # ------------------------------------------------------------------ #
    # Section Builders                                                     #
    # ------------------------------------------------------------------ #

    def _build_project_overview(self, repository: Repository, ctx: dict, llm: dict) -> dict:
        arch = ctx["archetype_data"]
        primary = arch.get("primary_archetype", "generic_codebase")
        archetypes = arch.get("archetypes", [])
        conf = archetypes[0].get("confidence", "low") if archetypes else "low"
        langs = [k for k, _ in ctx["lang_counts"].most_common(3)]

        _TYPE_LABELS = {
            "backend_api": "Backend Service",
            "fullstack_web": "Full Stack Application",
            "frontend_app": "Web App",
            "cli_tool": "CLI Tool",
            "ml_ai_project": "AI Platform",
            "data_pipeline": "Data Pipeline",
            "library_sdk": "Library / SDK",
            "config_infra_repo": "Infrastructure",
            "generic_codebase": "Software Project",
        }
        project_type = _TYPE_LABELS.get(primary, "Software Project")

        if llm.get("project_overview_description"):
            description = llm["project_overview_description"]
        else:
            repo_name = repository.name or repository.repo_url.split("/")[-1]
            lang_str = " and ".join(langs[:2]) if langs else "multiple languages"
            description = (
                f"{repo_name} is a {project_type.lower()} built primarily with {lang_str}. "
                f"It follows a {ctx['arch_style']} architecture with "
                f"{ctx['total_files']} indexed files and {ctx['edge_count']} tracked dependencies. "
                f"The system has {int(ctx['test_ratio'] * 100)}% test coverage."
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
        result = {}
        for cat, items in tech_stack.items():
            if items:
                result[cat] = items
        if not result:
            top_langs = [k for k, _ in ctx["lang_counts"].most_common(3)]
            result["backend"] = [l.capitalize() for l in top_langs[:2]]
        return result

    def _build_architecture_overview(self, ctx: dict, arch_style: str, llm: dict) -> dict:
        modules = ctx["modules"]
        if llm.get("architecture_overview_explanation"):
            explanation = llm["architecture_overview_explanation"]
        else:
            module_names = ", ".join(m["name"] for m in modules[:6])
            explanation = (
                f"The system follows a {arch_style} architecture. "
                f"Major structural layers include: {module_names}. "
                f"Dependencies between modules are tracked via {ctx['edge_count']} graph edges, "
                f"providing visibility into the system's structural coupling. "
                f"The codebase spans {ctx['total_files']} files with "
                f"{int(ctx['test_ratio'] * 100)}% test coverage."
            )
        layers = [
            {"name": m["name"], "responsibility": m["purpose"], "file_count": m["file_count"]}
            for m in modules[:8]
        ]
        return {
            "style": arch_style,
            "explanation": explanation,
            "layers": layers,
        }

    def _build_major_modules(self, modules: list[dict], scored: list[dict], llm: dict) -> list[dict]:
        result = []
        for m in modules[:8]:
            key_file_paths = m["key_files"]
            # Find dependencies by looking at what imports from these files
            result.append({
                "name": m["name"],
                "purpose": m["purpose"],
                "directory": m["directory"],
                "file_count": m["file_count"],
                "key_files": key_file_paths,
                "languages": m["languages"],
                "has_tests": m["has_tests"],
            })
        return result

    def _build_workflows(self, repository: Repository, ctx: dict,
                         flow_data: dict, llm: dict) -> list[dict]:
        workflows = []

        # Use LLM workflows if available and valid
        if llm.get("workflows") and isinstance(llm["workflows"], list):
            for wf in llm["workflows"][:5]:
                workflows.append({
                    "name": wf.get("name", "Workflow"),
                    "trigger": wf.get("trigger", ""),
                    "steps": wf.get("steps", []),
                    "output": wf.get("output", ""),
                })
            if workflows:
                return workflows

        # Deterministic fallback — infer workflows from context
        arch = ctx["archetype_data"].get("primary_archetype", "generic_codebase")
        scored = ctx["scored_files"]
        tech_stack = ctx["tech_stack"]

        # Detect indexing/ingestion workflow
        ingest_files = [f["path"] for f in scored if any(
            k in f["path"].lower() for k in ("ingest", "index", "import", "load", "parse")
        )]
        if ingest_files:
            workflows.append({
                "name": "Repository / Data Ingestion",
                "trigger": "New data submitted or import triggered",
                "steps": [
                    "Clone or receive data source",
                    "Parse files and extract symbols",
                    "Build dependency graph",
                    "Generate embeddings",
                    "Index into database",
                ],
                "output": "Indexed, searchable data store with graph",
            })

        # Detect search workflow
        search_files = [f["path"] for f in scored if any(
            k in f["path"].lower() for k in ("search", "query", "retrieval", "semantic")
        )]
        if search_files:
            workflows.append({
                "name": "Semantic Search / Retrieval",
                "trigger": "User submits a search query",
                "steps": [
                    "Encode query into embedding vector",
                    "Run vector similarity search",
                    "Re-rank results",
                    "Return top-K results with context",
                ],
                "output": "Ranked list of relevant files or code chunks",
            })

        # Detect API request workflow
        api_files = [f["path"] for f in scored if any(
            k in f["path"].lower() for k in ("api", "route", "endpoint", "handler", "controller")
        )]
        if api_files:
            workflows.append({
                "name": "API Request Handling",
                "trigger": "Incoming HTTP request",
                "steps": [
                    "Route request to handler",
                    "Validate inputs",
                    "Execute service logic",
                    "Persist or query database",
                    "Return response",
                ],
                "output": "HTTP response to client",
            })

        # Detect graph/analysis workflow
        graph_files = [f["path"] for f in scored if any(
            k in f["path"].lower() for k in ("graph", "dependency", "edge", "node")
        )]
        if graph_files:
            workflows.append({
                "name": "Dependency Graph Analysis",
                "trigger": "Graph query or impact analysis request",
                "steps": [
                    "Load dependency graph from store",
                    "Traverse edges (BFS/DFS)",
                    "Score nodes by centrality/risk",
                    "Return affected paths and modules",
                ],
                "output": "Impact report with affected files and risk scores",
            })

        # Detect background job workflow
        worker_files = [f["path"] for f in scored if any(
            k in f["path"].lower() for k in ("worker", "task", "celery", "job", "queue", "background")
        )]
        if worker_files:
            workflows.append({
                "name": "Background Task Processing",
                "trigger": "Task enqueued by API or scheduler",
                "steps": [
                    "Task picked up from queue",
                    "Execute long-running operation",
                    "Update status in database",
                    "Notify completion",
                ],
                "output": "Completed task result stored and status updated",
            })

        # Always have at least one generic workflow
        if not workflows:
            workflows.append({
                "name": "Core Application Flow",
                "trigger": "User or system action",
                "steps": [
                    "Accept input",
                    "Process with business logic",
                    "Persist results",
                    "Return output",
                ],
                "output": "Result delivered to caller",
            })

        return workflows[:5]

    def _build_system_components(self, ctx: dict, tech_stack: dict) -> dict:
        scored = ctx["scored_files"]
        all_paths = ctx["all_paths_blob"]

        services, apis, databases, storage, background_jobs = [], [], [], [], []

        # Services — from modules
        for m in ctx["modules"][:6]:
            n = m["name"].lower()
            if any(k in n for k in ("service", "engine", "processor", "manager")):
                services.append({"name": m["name"], "purpose": m["purpose"]})

        # APIs — from api/route files
        for f in scored[:30]:
            if any(k in f["path"].lower() for k in ("api/v", "routes/", "endpoints/", "controllers/")):
                api_name = f["path"].split("/")[-2] if "/" in f["path"] else f["path"]
                if api_name not in [a["name"] for a in apis]:
                    apis.append({"name": api_name, "path": f["path"]})

        # Databases from tech stack
        for db_tech in tech_stack.get("database", []):
            databases.append({"name": db_tech, "type": "database"})

        # Storage — look for storage/files/data dirs
        for f in scored[:50]:
            if any(k in f["path"].lower() for k in ("storage", "s3", "minio", "blob", "upload", "media")):
                storage.append({"name": "File Storage", "path": f["path"]})
                break

        # Background jobs
        for f in scored[:30]:
            if any(k in f["path"].lower() for k in ("worker", "task", "celery", "job")):
                background_jobs.append({"name": f["path"].split("/")[-1], "path": f["path"]})

        return {
            "services": services[:5],
            "apis": apis[:8],
            "databases": databases[:5],
            "storage": storage[:3],
            "background_jobs": background_jobs[:5],
        }

    def _build_onboarding_guide(self, scored: list[dict], ctx: dict, llm: dict) -> dict:
        entrypoints = [f for f in scored if f["is_entrypoint"]][:5]
        config_files = [f for f in scored if f["file_kind"] in ("config", "build")][:5]
        top_source = [f for f in scored if not f["is_test"] and not f["is_frontend"]][:8]

        reading_order = []
        # 1. Config/build files first
        reading_order.extend(f["path"] for f in config_files[:2])
        # 2. Entrypoints
        reading_order.extend(f["path"] for f in entrypoints[:3])
        # 3. Top source files
        reading_order.extend(f["path"] for f in top_source[:5] if f["path"] not in reading_order)

        if llm.get("onboarding_reading_order"):
            reading_order = llm["onboarding_reading_order"][:10]

        notes = llm.get("onboarding_notes") or (
            "Start by reading the top-level configuration files to understand the project setup. "
            "Then follow the entrypoints to trace the main execution flow. "
            "Check the service layer to understand business logic before diving into individual modules."
        )

        hotspot_names = [h["path"] for h in ctx["hotspots"][:3]]

        return {
            "recommended_reading_order": reading_order[:10],
            "recommended_modules": [m["name"] for m in ctx["modules"][:5]],
            "high_attention_files": hotspot_names,
            "notes": notes,
        }

    def _build_build_plan(self, ctx: dict, tech_stack: dict, arch_style: str, llm: dict) -> list[dict]:
        if llm.get("build_plan_steps") and isinstance(llm["build_plan_steps"], list):
            steps = []
            for i, s in enumerate(llm["build_plan_steps"][:10], 1):
                steps.append({
                    "step": s.get("step", i),
                    "title": s.get("title", f"Step {i}"),
                    "description": s.get("description", ""),
                })
            if steps:
                return steps

        # Deterministic build plan based on detected stack
        steps = []
        step = 1
        has_frontend = bool(tech_stack.get("frontend"))
        has_backend = bool(tech_stack.get("backend"))
        has_db = bool(tech_stack.get("database"))
        has_ai = bool(tech_stack.get("ai"))
        has_workers = any(
            "celery" in f["path"].lower() or "worker" in f["path"].lower()
            for f in ctx["scored_files"][:50]
        )

        backend_tech = tech_stack.get("backend", ["the backend framework"])
        frontend_tech = tech_stack.get("frontend", ["the frontend framework"])
        db_tech = tech_stack.get("database", ["the database"])
        ai_tech = tech_stack.get("ai", ["AI libraries"])

        steps.append({"step": step, "title": "Project Scaffolding",
                       "description": f"Initialize repository, set up monorepo or multi-service structure, configure linting and formatting."})
        step += 1

        if has_backend:
            steps.append({"step": step, "title": f"Backend Setup ({', '.join(backend_tech[:2])})",
                           "description": f"Initialize {', '.join(backend_tech[:2])} project. Configure CORS, middleware, and health check endpoints."})
            step += 1

        if has_db:
            steps.append({"step": step, "title": f"Database Layer ({', '.join(db_tech[:2])})",
                           "description": f"Set up {', '.join(db_tech[:2])} connection. Define ORM models or schemas. Configure migrations."})
            step += 1

        if has_ai:
            steps.append({"step": step, "title": f"AI / Embedding Layer ({', '.join(ai_tech[:2])})",
                           "description": f"Integrate {', '.join(ai_tech[:2])}. Implement embedding generation pipeline. Configure vector store."})
            step += 1

        # Add graph/indexing if detected
        if ctx["edge_count"] > 10:
            steps.append({"step": step, "title": "Ingestion & Indexing Pipeline",
                           "description": "Build the data ingestion pipeline. Parse inputs, extract metadata, build dependency graph, generate and store embeddings."})
            step += 1

        # Add retrieval if search detected
        search_present = any("search" in f["path"].lower() for f in ctx["scored_files"][:30])
        if search_present:
            steps.append({"step": step, "title": "Search & Retrieval Layer",
                           "description": "Implement semantic search using vector embeddings. Build query normalization, re-ranking, and result formatting."})
            step += 1

        if has_workers:
            steps.append({"step": step, "title": "Background Task Processing",
                           "description": "Set up Celery workers (or equivalent). Implement long-running tasks: indexing, embedding, analysis. Configure task routing."})
            step += 1

        steps.append({"step": step, "title": "Core API Endpoints",
                       "description": "Implement all primary API endpoints. Add request validation, error handling, and pagination."})
        step += 1

        if has_frontend:
            steps.append({"step": step, "title": f"Frontend Setup ({', '.join(frontend_tech[:2])})",
                           "description": f"Initialize {', '.join(frontend_tech[:2])} project. Set up routing, state management, and API client."})
            step += 1

            steps.append({"step": step, "title": "Frontend-Backend Integration",
                           "description": "Connect frontend to backend APIs. Implement loading states, error boundaries, and data fetching hooks."})
            step += 1

        steps.append({"step": step, "title": "Testing & Observability",
                       "description": "Write unit and integration tests. Add logging, metrics, and health check endpoints. Configure CI pipeline."})

        return steps

    def _build_coding_prompt(self, repository: Repository, ctx: dict,
                              tech_stack: dict, arch_style: str, llm: dict) -> str:
        if llm.get("coding_prompt") and len(llm["coding_prompt"]) > 100:
            return llm["coding_prompt"]

        # Deterministic fallback
        repo_name = repository.name or repository.repo_url.split("/")[-1]
        backend = ", ".join(tech_stack.get("backend", ["Python"])[:3]) or "Python"
        frontend = ", ".join(tech_stack.get("frontend", [])[:2])
        db = ", ".join(tech_stack.get("database", [])[:2]) or "PostgreSQL"
        ai = ", ".join(tech_stack.get("ai", [])[:2])
        arch = ctx["archetype_data"].get("primary_archetype", "backend_api")
        modules_text = ", ".join(m["name"] for m in ctx["modules"][:6])

        prompt_parts = [
            f"Build a production-grade {arch.replace('_', ' ')} similar to {repo_name}.",
            f"\n\n## Tech Stack",
            f"- Backend: {backend}",
        ]
        if frontend:
            prompt_parts.append(f"- Frontend: {frontend}")
        prompt_parts.append(f"- Database: {db}")
        if ai:
            prompt_parts.append(f"- AI/ML: {ai}")
        prompt_parts.append(f"\n## Architecture")
        prompt_parts.append(f"Follow a {arch_style} architecture.")
        prompt_parts.append(f"\n## Core Modules to Build")
        prompt_parts.append(f"Implement these modules: {modules_text}")
        prompt_parts.append(f"\n## Key Requirements")
        prompt_parts.append("- RESTful API with proper error handling and validation")
        if ctx["edge_count"] > 0:
            prompt_parts.append("- Dependency graph tracking for code/data relationships")
        if any(tech_stack.get("ai", [])):
            prompt_parts.append("- Vector embedding pipeline for semantic search")
            prompt_parts.append("- RAG (Retrieval-Augmented Generation) for AI-powered queries")
        if ctx["test_ratio"] > 0:
            prompt_parts.append(f"- Test coverage targeting {max(int(ctx['test_ratio'] * 100), 20)}%")
        prompt_parts.append("- Structured logging and health check endpoints")
        prompt_parts.append("- Docker-based deployment with environment variable configuration")
        prompt_parts.append(f"\n## Acceptance Criteria")
        prompt_parts.append(f"- All core API endpoints respond correctly")
        prompt_parts.append(f"- Database migrations run cleanly")
        if frontend:
            prompt_parts.append(f"- Frontend communicates with backend without CORS issues")
        prompt_parts.append(f"- Background tasks process without blocking the API")

        return "\n".join(prompt_parts)

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    def _is_entrypoint(self, path: str) -> bool:
        n = path.lower()
        keywords = ["main.py", "__main__.py", "app.py", "server.py", "index.js",
                    "index.ts", "main.ts", "main.js", "cli.py", "manage.py",
                    "run.py", "wsgi.py", "asgi.py"]
        if any(n.endswith(k) for k in keywords):
            return True
        if "/cmd/" in n or "/bin/" in n:
            return True
        return False
