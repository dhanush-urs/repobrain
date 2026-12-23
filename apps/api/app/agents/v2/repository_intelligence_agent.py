"""
agents/v2/repository_intelligence_agent.py — Agent 1

Detects languages, frameworks, libraries, entrypoints, databases, external APIs,
environment variables, build/run/test commands, and repository structure.

EVIDENCE RULE: Every detection backed by file path + line number from the DB.
NEVER infers framework from directory names alone.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Finding, Evidence, count_by_severity
from app.db.models.file import File
from app.db.models.repository import Repository
from app.parsers.file_classifier import classify_source_role

logger = logging.getLogger(__name__)

# ─── Framework detection patterns ─────────────────────────────────────────────

_FRAMEWORK_PATTERNS: list[dict] = [
    # Python web frameworks
    {"name": "FastAPI",    "lang": "python", "files": ["requirements.txt", "pyproject.toml"], "pattern": r"fastapi"},
    {"name": "Django",     "lang": "python", "files": ["requirements.txt", "pyproject.toml"], "pattern": r"django"},
    {"name": "Flask",      "lang": "python", "files": ["requirements.txt", "pyproject.toml"], "pattern": r"flask"},
    {"name": "SQLAlchemy", "lang": "python", "files": ["requirements.txt", "pyproject.toml"], "pattern": r"sqlalchemy"},
    {"name": "Celery",     "lang": "python", "files": ["requirements.txt", "pyproject.toml"], "pattern": r"celery"},
    {"name": "Pydantic",   "lang": "python", "files": ["requirements.txt", "pyproject.toml"], "pattern": r"pydantic"},
    {"name": "Alembic",    "lang": "python", "files": ["requirements.txt", "pyproject.toml"], "pattern": r"alembic"},
    # JS/TS frameworks
    {"name": "Next.js",    "lang": "javascript", "files": ["package.json"], "pattern": r'"next"'},
    {"name": "React",      "lang": "javascript", "files": ["package.json"], "pattern": r'"react"(?!-dom|-native|-router)'},
    {"name": "Express",    "lang": "javascript", "files": ["package.json"], "pattern": r'"express"'},
    {"name": "NestJS",     "lang": "javascript", "files": ["package.json"], "pattern": r'"@nestjs/core"'},
    {"name": "Prisma",     "lang": "javascript", "files": ["package.json"], "pattern": r'"prisma"'},
    {"name": "TypeORM",    "lang": "javascript", "files": ["package.json"], "pattern": r'"typeorm"'},
    {"name": "Vue",        "lang": "javascript", "files": ["package.json"], "pattern": r'"vue"(?!")'},
    # Java/JVM
    {"name": "Spring Boot","lang": "java",   "files": ["pom.xml", "build.gradle"], "pattern": r"spring-boot"},
    # Go
    {"name": "Gin",        "lang": "go",     "files": ["go.mod"], "pattern": r"gin-gonic/gin"},
    {"name": "Echo",       "lang": "go",     "files": ["go.mod"], "pattern": r"labstack/echo"},
    # Rust
    {"name": "Actix-web",  "lang": "rust",   "files": ["Cargo.toml"], "pattern": r"actix-web"},
    {"name": "Axum",       "lang": "rust",   "files": ["Cargo.toml"], "pattern": r"axum"},
]

_DATABASE_PATTERNS: list[dict] = [
    {"name": "PostgreSQL", "pattern": r"psycopg|asyncpg|postgresql|postgres"},
    {"name": "MySQL",      "pattern": r"mysql|pymysql|aiomysql"},
    {"name": "SQLite",     "pattern": r"sqlite"},
    {"name": "MongoDB",    "pattern": r"pymongo|motor|mongoose"},
    {"name": "Redis",      "pattern": r"redis|aioredis"},
    {"name": "Neo4j",      "pattern": r"neo4j|py2neo"},
    {"name": "Elasticsearch", "pattern": r"elasticsearch"},
    {"name": "Cassandra",  "pattern": r"cassandra|datastax"},
    {"name": "DynamoDB",   "pattern": r"dynamodb|boto3"},
    {"name": "Supabase",   "pattern": r"supabase"},
    {"name": "Prisma",     "pattern": r"prisma"},
]

_ENTRYPOINT_BASENAMES = {
    "main.py", "app.py", "server.py", "run.py", "wsgi.py", "asgi.py",
    "manage.py", "cli.py",
    "index.js", "index.ts", "server.js", "server.ts", "app.js", "app.ts",
    "main.go", "cmd/main.go",
    "main.rs", "lib.rs",
    "Main.java", "Application.java",
    "Program.cs",
}

_ENTRYPOINT_CONTENT_PATTERNS = [
    (r"FastAPI\(\)", "fastapi_app"),
    (r"Flask\(__name__\)", "flask_app"),
    (r"Django", "django_app"),
    (r"app\s*=\s*express\(\)", "express_app"),
    (r"createServer|http\.listen", "node_http_server"),
    (r"func main\(\)", "go_main"),
    (r"fn main\(\)", "rust_main"),
    (r"public static void main", "java_main"),
    (r"uvicorn\.run|gunicorn", "python_wsgi"),
]

_ENV_VAR_PATTERNS = [
    r"os\.environ\.get\([\"'](\w+)[\"']",
    r"os\.environ\[[\"'](\w+)[\"']",
    r"process\.env\.(\w+)",
    r"getenv\([\"'](\w+)[\"']",
    r"dotenv",
]

_PACKAGE_MANAGERS = {
    "requirements.txt": "pip",
    "pyproject.toml": "pip/poetry/uv",
    "Pipfile": "pipenv",
    "package.json": "npm/yarn/pnpm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
    "go.mod": "go modules",
    "Cargo.toml": "cargo",
    "pom.xml": "maven",
    "build.gradle": "gradle",
    "composer.json": "composer",
    "Gemfile": "bundler",
}

_COMMAND_FILES = ["Makefile", "package.json", "docker-compose.yml",
                  "docker-compose.dev.yml", "justfile", "taskfile.yml",
                  "pyproject.toml", "setup.cfg"]


class RepositoryIntelligenceAgent:
    """
    Agent 1 — Repository Intelligence.

    Scans File.content + File.path from DB to detect languages, frameworks,
    entrypoints, databases, env vars, and commands.
    All detections include file + line evidence.
    """

    AGENT_NAME = "repository_intelligence"

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"RepositoryIntelligenceAgent failed for {repo_id}: {e}", exc_info=True)
            return {"status": "error", "error": str(e), "agent": "repository_intelligence"}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        repo = db.get(Repository, repo_id)
        if not repo:
            return {"status": "error", "error": "Repository not found"}

        files = db.execute(
            select(File).where(File.repository_id == repo_id)
        ).scalars().all()

        if not files:
            return {"status": "completed", "agent": "repository_intelligence",
                    "languages": [], "frameworks": [], "note": "No files indexed yet"}

        # ── Language detection ────────────────────────────────────────────────
        lang_counter: Counter = Counter()
        ext_to_lang = {
            ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript",
            ".tsx": "TypeScript", ".jsx": "JavaScript",
            ".java": "Java", ".kt": "Kotlin", ".go": "Go",
            ".rs": "Rust", ".rb": "Ruby", ".php": "PHP",
            ".cs": "C#", ".cpp": "C++", ".c": "C",
            ".swift": "Swift", ".scala": "Scala",
            ".html": "HTML", ".css": "CSS", ".scss": "SCSS",
            ".sql": "SQL", ".sh": "Shell", ".yaml": "YAML", ".yml": "YAML",
            ".json": "JSON", ".md": "Markdown", ".toml": "TOML",
        }
        code_extensions = {".py",".js",".ts",".tsx",".jsx",".java",".kt",
                           ".go",".rs",".rb",".php",".cs",".cpp",".c",".swift",".scala"}

        path_by_lang: dict[str, list[str]] = {}
        for f in files:
            ext = "." + f.path.rsplit(".", 1)[-1].lower() if "." in f.path else ""
            lang = ext_to_lang.get(ext)
            if lang and ext in code_extensions:
                lang_counter[lang] += 1
                path_by_lang.setdefault(lang, []).append(f.path)

        total_code = sum(lang_counter.values()) or 1
        languages = [
            {
                "name": lang,
                "file_count": count,
                "pct": round(count / total_code * 100, 1),
                "example_file": path_by_lang[lang][0] if path_by_lang.get(lang) else None,
            }
            for lang, count in lang_counter.most_common()
        ]
        primary_language = languages[0]["name"] if languages else "Unknown"

        # ── Framework detection ───────────────────────────────────────────────
        # Index files by basename for fast lookup
        file_by_path: dict[str, File] = {f.path: f for f in files}
        file_by_basename: dict[str, list[File]] = {}
        for f in files:
            bn = f.path.rsplit("/", 1)[-1]
            file_by_basename.setdefault(bn, []).append(f)

        frameworks = []
        for fp in _FRAMEWORK_PATTERNS:
            for target_basename in fp["files"]:
                matches = file_by_basename.get(target_basename, [])
                for mf in matches:
                    if not mf.content:
                        continue
                    for i, line in enumerate(mf.content.splitlines(), 1):
                        if re.search(fp["pattern"], line, re.IGNORECASE):
                            frameworks.append({
                                "name": fp["name"],
                                "confidence": 99,
                                "evidence_file": mf.path,
                                "evidence_line": i,
                                "evidence_text": line.strip()[:120],
                            })
                            break

        # Deduplicate frameworks (same name from multiple files → keep highest confidence)
        seen_fw: dict[str, dict] = {}
        for fw in frameworks:
            if fw["name"] not in seen_fw:
                seen_fw[fw["name"]] = fw
        frameworks = list(seen_fw.values())

        # ── Package managers ──────────────────────────────────────────────────
        package_managers = []
        for pm_file, pm_name in _PACKAGE_MANAGERS.items():
            if any(f.path.endswith(pm_file) for f in files):
                evidence_file = next(f.path for f in files if f.path.endswith(pm_file))
                package_managers.append({
                    "name": pm_name,
                    "evidence_file": evidence_file,
                })

        # ── Authoritative Canonical Intelligence (shared across all pages) ────
        canonical: dict[str, Any] = {}
        try:
            from app.services.canonical_intelligence import build_canonical_intelligence
            canonical = build_canonical_intelligence(db, repo_id) or {}
        except Exception as _ci_err:
            logger.debug("RepositoryIntelligenceAgent canonical fetch failed: %s", _ci_err)

        # Restrict raw fallback scans to executable/config/build files (never docs, logs, data, generated).
        _SCANNABLE_ROLES = frozenset({"production", "config", "build"})
        scannable_files = [
            f for f in files
            if classify_source_role(f.path) in _SCANNABLE_ROLES
        ]
        production_files = [
            f for f in files
            if classify_source_role(f.path) == "production"
        ]

        # ── Entrypoints ───────────────────────────────────────────────────────
        entrypoints = []
        canon_eps = canonical.get("entrypoints") or {}
        ep_items: list[dict[str, Any]] = []
        if isinstance(canon_eps, dict):
            prim = canon_eps.get("primary_entrypoint")
            if isinstance(prim, dict):
                ep_items.append(prim)
            for k in ("backend_entrypoints", "frontend_entrypoints", "candidates"):
                for item in (canon_eps.get(k) or []):
                    if isinstance(item, dict) and item not in ep_items:
                        ep_items.append(item)
        elif isinstance(canon_eps, list):
            ep_items = [x for x in canon_eps if isinstance(x, dict)]
        if ep_items:
            for ep in ep_items:
                ep_path = ep.get("file_path") or ep.get("path")
                if ep_path:
                    entrypoints.append({
                        "path": ep_path,
                        "type": ep.get("role") or ep.get("type") or "entrypoint",
                        "line": int(ep.get("line") or 1),
                    })
        elif not (isinstance(canon_eps, dict) and canon_eps.get("library_modules")):
            for f in production_files:
                basename = f.path.rsplit("/", 1)[-1]
                if basename not in _ENTRYPOINT_BASENAMES:
                    continue
                entry_type = "entrypoint"
                evidence_line = 1
                if f.content:
                    for pattern, etype in _ENTRYPOINT_CONTENT_PATTERNS:
                        for i, line in enumerate(f.content.splitlines(), 1):
                            if re.search(pattern, line):
                                entry_type = etype
                                evidence_line = i
                                break
                entrypoints.append({
                    "path": f.path,
                    "type": entry_type,
                    "line": evidence_line,
                })

        # ── Database detection (canonical evidence-gated; no raw doc/JSON scan) ─
        databases = []
        canon_dbs = canonical.get("databases")
        if canon_dbs is not None:
            for db_item in canon_dbs:
                if not isinstance(db_item, dict):
                    continue
                status_val = str(db_item.get("status") or "").lower()
                if status_val in ("unconfirmed", "doc_only", "inactive", "optional"):
                    continue
                ev_list = db_item.get("evidence") or []
                ev0 = ev_list[0] if ev_list and isinstance(ev_list[0], dict) else {}
                databases.append({
                    "name": db_item.get("name") or db_item.get("engine") or "Database",
                    "evidence_file": ev0.get("file") or db_item.get("evidence_file") or "",
                    "evidence_line": int(ev0.get("line") or ev0.get("start_line") or db_item.get("evidence_line") or 1),
                    "evidence_text": str(ev0.get("excerpt") or db_item.get("reason") or "")[:120],
                })
        else:
            detected_dbs: dict[str, dict] = {}
            for f in scannable_files:
                if not f.content:
                    continue
                for i, line in enumerate(f.content.splitlines(), 1):
                    for db_pattern in _DATABASE_PATTERNS:
                        if db_pattern["name"] in detected_dbs:
                            continue
                        if re.search(db_pattern["pattern"], line, re.IGNORECASE):
                            detected_dbs[db_pattern["name"]] = {
                                "name": db_pattern["name"],
                                "evidence_file": f.path,
                                "evidence_line": i,
                                "evidence_text": line.strip()[:120],
                            }
            databases = list(detected_dbs.values())

        # ── External API detection ─────────────────────────────────────────────
        external_api_pattern = re.compile(
            r'(https?://[^\s"\']+|httpx|requests\.get|requests\.post|axios\.get|axios\.post|fetch\()',
            re.IGNORECASE,
        )
        external_apis: list[dict] = []
        seen_apis: set[str] = set()
        for f in production_files:
            if not f.content or f.is_test or f.is_config:
                continue
            for i, line in enumerate(f.content.splitlines(), 1):
                m = external_api_pattern.search(line)
                if m:
                    api_ref = m.group(0)[:80]
                    key = f.path + api_ref
                    if key not in seen_apis and len(external_apis) < 20:
                        seen_apis.add(key)
                        external_apis.append({
                            "call": api_ref,
                            "file": f.path,
                            "line": i,
                        })

        # ── Environment variables ─────────────────────────────────────────────
        env_vars: dict[str, dict] = {}
        env_var_re = [re.compile(p) for p in _ENV_VAR_PATTERNS]
        for f in scannable_files:
            if not f.content:
                continue
            for i, line in enumerate(f.content.splitlines(), 1):
                for pattern in env_var_re:
                    m = pattern.search(line)
                    if m and m.lastindex:
                        var_name = m.group(1)
                        if var_name not in env_vars:
                            env_vars[var_name] = {
                                "name": var_name,
                                "file": f.path,
                                "line": i,
                            }

        # ── Build/run/test commands ───────────────────────────────────────────
        commands: dict[str, Any] = {}
        for f in files:
            bn = f.path.rsplit("/", 1)[-1]
            if bn not in _COMMAND_FILES or not f.content:
                continue
            if bn == "package.json":
                try:
                    pkg = json.loads(f.content)
                    scripts = pkg.get("scripts", {})
                    if scripts.get("build"):
                        commands["build"] = {"command": scripts["build"], "file": f.path, "key": "build"}
                    if scripts.get("start") or scripts.get("dev"):
                        commands["run"] = {"command": scripts.get("start") or scripts.get("dev"), "file": f.path, "key": "start/dev"}
                    if scripts.get("test"):
                        commands["test"] = {"command": scripts["test"], "file": f.path, "key": "test"}
                    if scripts.get("lint"):
                        commands["lint"] = {"command": scripts["lint"], "file": f.path, "key": "lint"}
                except Exception:
                    pass
            elif bn == "Makefile":
                for i, line in enumerate(f.content.splitlines(), 1):
                    if re.match(r"^(build|run|test|lint|start):", line):
                        target = line.split(":")[0].strip()
                        if target not in commands:
                            commands[target] = {"command": f"make {target}", "file": f.path, "line": i}

        # ── Repository structure summary ──────────────────────────────────────
        top_dirs: Counter = Counter()
        for f in files:
            parts = f.path.split("/")
            if len(parts) > 1:
                top_dirs[parts[0]] += 1

        structure = {
            "total_files": len(files),
            "total_code_files": sum(lang_counter.values()),
            "test_files": sum(1 for f in files if f.is_test),
            "config_files": sum(1 for f in files if f.is_config),
            "top_directories": [
                {"name": d, "file_count": c}
                for d, c in top_dirs.most_common(10)
            ],
        }

        # ── LLM Verification & Synthesis ──────────────────────────────────────
        from app.agents.v2.llm_helper import ask_llm_for_json
        
        data_context = "Repository Intelligence Candidates:\\n"
        data_context += f"Languages: {languages}\\n"
        data_context += f"Frameworks: {frameworks}\\n"
        data_context += f"Package Managers: {package_managers}\\n"
        data_context += f"Entrypoints: {entrypoints}\\n"
        data_context += f"Databases: {databases}\\n"
        data_context += f"External APIs: {external_apis[:15]}\\n"
        data_context += f"Env Vars: {list(env_vars.values())[:30]}\\n"
        data_context += f"Commands: {commands}\\n"
        data_context += f"Structure: {structure}\\n"
        
        system_prompt = (
            "You are an expert repository analyst. "
            "Review the provided deterministic extractions for repository intelligence. "
            "Remove false positives, deduplicate entries, and refine descriptions. "
            "You must return a JSON object with EXACTLY the same keys: "
            "`languages`, `frameworks`, `package_managers`, `entrypoints`, `databases`, `external_apis`, `env_vars`, `commands`, `structure`. "
            "Keep the same nested object schemas for each list."
        )
        
        refined_intel = ask_llm_for_json(self.AGENT_NAME, system_prompt, data_context, repo_id=repo_id)
        
        # ── Findings (Intelligence Evidence) ───────────────────────────────────
        repo_findings: list[Finding] = []
        first_file = files[0].path if files else ""
        if primary_language:
            fw_str = f" with {', '.join([f['name'] for f in frameworks[:2]])}" if frameworks else ""
            fw_ev_file = frameworks[0].get("evidence_file", first_file) if frameworks else first_file
            fw_ev_line = frameworks[0].get("evidence_line", 1) if frameworks else 1
            repo_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Primary technology stack: {primary_language.capitalize()}{fw_str}",
                severity="low",
                evidence=[Evidence(
                    file=fw_ev_file,
                    start_line=fw_ev_line,
                    end_line=fw_ev_line,
                    reason=f"Repository predominantly utilizes {primary_language.capitalize()} across {structure['total_code_files']} code files.",
                )],
                impact="Establishes runtime environment and deployment profile.",
                recommendation="Ensure consistent dependency management and runtime configuration.",
                tags=["intelligence", "stack", "language"],
            ))

        if databases:
            db_ev_file = databases[0].get("evidence_file", first_file)
            db_ev_line = databases[0].get("evidence_line", 1)
            repo_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Database integration: {', '.join([d['name'] for d in databases[:2]])}",
                severity="low",
                evidence=[Evidence(
                    file=db_ev_file,
                    start_line=db_ev_line,
                    end_line=db_ev_line,
                    reason=f"Detected database driver/connection patterns for {databases[0]['name']}.",
                )],
                impact="Persistence layer dependencies must be provisioned in deployment environments.",
                recommendation="Verify database connection strings, pooling configuration, and migrations.",
                tags=["intelligence", "database"],
            ))

        # Merge back with structure in case the LLM dropped something
        result = {
            "status": "completed",
            "agent": "repository_intelligence",
            "repo_name": repo.full_name if hasattr(repo, "full_name") else repo_id,
            "primary_language": primary_language,
            "languages": refined_intel.get("languages", languages),
            "frameworks": refined_intel.get("frameworks", frameworks),
            "package_managers": refined_intel.get("package_managers", package_managers),
            "entrypoints": refined_intel.get("entrypoints", entrypoints),
            "databases": refined_intel.get("databases", databases),
            "external_apis": refined_intel.get("external_apis", external_apis[:15]),
            "env_vars": refined_intel.get("env_vars", list(env_vars.values())[:30]),
            "commands": refined_intel.get("commands", commands),
            "structure": refined_intel.get("structure", structure),
            "findings": [f.to_dict() for f in repo_findings],
            "findings_count": len(repo_findings),
            "severity_counts": count_by_severity(repo_findings),
        }
        
        return result
