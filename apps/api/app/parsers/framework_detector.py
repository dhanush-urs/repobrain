"""
framework_detector.py — Confidence-based framework and architecture detection.

Extracts real framework signals from manifests. Never surfaces:
- CLI flags (--flag)
- Version strings (1.2.3, 0-20150410...)
- Hash strings
- Raw regex tokens from non-JSON manifests
- Scoped CI packages (@actions/*, @types/*)
"""
import json
import logging
import re
from pathlib import Path
from collections import Counter

logger = logging.getLogger(__name__)

_IGNORED_DIRS = {
    "node_modules", ".git", "venv", ".venv", "dist", "build", ".next",
    "__pycache__", "docs", "documentation", "examples", "samples", "demo",
    "fixtures", "tests", "vendor", "generated", "coverage", "assets",
    "static", "public", "website", "notebooks", "mock", "benchmark",
}

# Packages that are CI/tooling, not frameworks — never surface these
_CI_AND_TOOLING: frozenset = frozenset({
    "@actions/core", "@actions/cache", "@actions/artifact", "@actions/checkout",
    "@actions/exec", "@actions/glob", "@actions/io", "@actions/tool-cache",
    "@actions/github", "codecov", "snyk", "husky", "lint-staged",
    "prettier", "eslint", "eslint-config-prettier", "typescript", "ts-node",
    "@typescript-eslint/parser", "@typescript-eslint/eslint-plugin",
    "jest", "vitest", "mocha", "chai", "sinon", "nyc", "c8",
    "webpack", "rollup", "esbuild", "vite", "parcel", "turbopack",
    "babel", "@babel/core", "@babel/cli", "@babel/preset-env",
    "@babel/preset-typescript", "@babel/preset-react",
    "cross-env", "rimraf", "mkdirp", "glob", "minimist", "yargs",
    "commander", "dotenv", "nodemon", "concurrently", "wait-on",
    "npm-run-all", "cpx", "shx", "fs-extra", "chalk", "ora",
    "lodash", "underscore", "ramda", "immutable", "rxjs",
    "moment", "dayjs", "date-fns", "luxon",
    "axios", "node-fetch", "got", "superagent", "ky",
    "uuid", "nanoid", "cuid", "shortid",
    "zod", "yup", "joi", "ajv", "class-validator",
    "tslib", "core-js", "regenerator-runtime",
})

# Known real frameworks — only these are eligible as primary_framework
_REAL_FRAMEWORKS: dict = {
    # Python
    "flask": "Flask", "django": "Django", "fastapi": "FastAPI",
    "tornado": "Tornado", "sanic": "Sanic", "aiohttp": "aiohttp",
    "starlette": "Starlette", "falcon": "Falcon", "bottle": "Bottle",
    "pyramid": "Pyramid", "cherrypy": "CherryPy",
    "click": "Click", "typer": "Typer", "requests": "Requests", "httpx": "HTTPX",
    # JS/TS
    "react": "React", "next": "Next.js", "nextjs": "Next.js",
    "vue": "Vue.js", "nuxt": "Nuxt.js", "angular": "@angular/core",
    "svelte": "Svelte", "sveltekit": "SvelteKit", "remix": "Remix",
    "gatsby": "Gatsby", "astro": "Astro", "qwik": "Qwik",
    "express": "Express", "fastify": "Fastify", "koa": "Koa",
    "nestjs": "NestJS", "@nestjs/core": "NestJS",
    "hapi": "Hapi", "hono": "Hono", "elysia": "Elysia",
    # Mobile
    "react-native": "React Native", "expo": "Expo",
    "flutter": "Flutter", "ionic": "Ionic",
    # Go
    "gin": "Gin", "fiber": "Fiber", "echo": "Echo",
    "chi": "Chi", "gorilla": "Gorilla", "beego": "Beego",
    # Java
    "spring": "Spring", "spring-boot": "Spring Boot",
    "quarkus": "Quarkus", "micronaut": "Micronaut",
    "jakarta": "Jakarta EE", "dropwizard": "Dropwizard",
    # Ruby
    "rails": "Ruby on Rails", "sinatra": "Sinatra",
    "hanami": "Hanami", "roda": "Roda",
    # PHP
    "laravel": "Laravel", "symfony": "Symfony",
    "slim": "Slim", "lumen": "Lumen", "yii": "Yii",
    "codeigniter": "CodeIgniter", "cakephp": "CakePHP",
    # Rust
    "actix": "Actix", "actix-web": "Actix Web",
    "axum": "Axum", "rocket": "Rocket", "warp": "Warp",
    # AI/ML
    "langchain": "LangChain", "langgraph": "LangGraph",
    "langchain-core": "LangChain", "langchain-openai": "LangChain",
    "openai": "OpenAI SDK", "anthropic": "Anthropic SDK",
    "transformers": "HuggingFace Transformers",
    "torch": "PyTorch", "pytorch": "PyTorch",
    "tensorflow": "TensorFlow", "keras": "Keras",
    "scikit-learn": "scikit-learn", "sklearn": "scikit-learn",
    "autogen": "AutoGen", "pyautogen": "AutoGen",
    "crewai": "CrewAI", "llamaindex": "LlamaIndex",
    "llama-index": "LlamaIndex", "haystack": "Haystack",
    # Desktop
    "electron": "Electron", "tauri": "Tauri",
    "tkinter": "Tkinter", "pyqt5": "PyQt5", "wx": "wxPython",
    # Databases
    "sqlalchemy": "SQLAlchemy", "prisma": "Prisma",
    "mongoose": "Mongoose", "sequelize": "Sequelize",
    "typeorm": "TypeORM", "drizzle": "Drizzle ORM",
    "django.db": "Django ORM",
    # CSS Frameworks
    "tailwindcss": "Tailwind CSS", "@tailwindcss/forms": "Tailwind CSS",
    "bootstrap": "Bootstrap", "bulma": "Bulma",
    "chakra-ui": "@chakra-ui/react", "@chakra-ui/react": "Chakra UI",
    "material-ui": "Material UI", "@mui/material": "Material UI",
    "antd": "Ant Design", "ant-design": "Ant Design",
    "shadcn": "shadcn/ui",
    # Infrastructure
    "celery": "Celery", "dramatiq": "Dramatiq",
    "rq": "RQ (Redis Queue)", "kafka": "Kafka",
    "pydantic": "Pydantic", "alembic": "Alembic",
    "firebase": "Firebase", "supabase": "Supabase",
    "aws-cdk": "AWS CDK", "pulumi": "Pulumi",
    "temporal": "Temporal",
    # Testing
    "pytest": "pytest", "unittest": "unittest",
}

_SEMVER_RE = re.compile(r'^[\d\.\-]+[a-f0-9]*$')
_HASH_RE = re.compile(r'^[a-f0-9]{7,}$')
_CLI_FLAG_RE = re.compile(r'^--?[a-z]')
_PURE_NUMBER_RE = re.compile(r'^\d+$')


def _is_junk_token(token: str) -> bool:
    """Return True if this token should never appear as a framework name."""
    t = token.strip()
    if not t or len(t) < 2:
        return True
    if _CLI_FLAG_RE.match(t):
        return True   # --flag
    if _SEMVER_RE.match(t):
        return True   # 1.2.3, 0-20150410...
    if _HASH_RE.match(t):
        return True   # abc123def
    if _PURE_NUMBER_RE.match(t):
        return True   # 13711
    if t.lower() in _CI_AND_TOOLING:
        return True
    return False


def _scan_files(repo_root: Path) -> list:
    found = []
    if not repo_root.exists():
        return found

    def _walk(current_path: Path, depth: int):
        if depth > 5:
            return
        try:
            for p in current_path.iterdir():
                if p.name.lower() in _IGNORED_DIRS:
                    continue
                if p.is_file():
                    found.append(p)
                elif p.is_dir():
                    _walk(p, depth + 1)
        except Exception:
            pass

    _walk(repo_root, 1)
    return found


def _extract_from_package_json(content: str) -> list:
    """Extract real framework names from package.json deps."""
    try:
        data = json.loads(content)
    except Exception:
        return []
    deps = {
        **data.get("dependencies", {}),
        **data.get("devDependencies", {}),
        **data.get("peerDependencies", {}),
    }
    results = []
    # Recognize the repository's own package name if it is a known framework/library
    pkg_name = str(data.get("name", "")).strip().lower()
    if pkg_name in _REAL_FRAMEWORKS:
        results.append(_REAL_FRAMEWORKS[pkg_name])
    for pkg in deps:
        if _is_junk_token(pkg):
            continue
        if pkg.lower() in _CI_AND_TOOLING:
            continue
        canonical = _REAL_FRAMEWORKS.get(pkg.lower()) or _REAL_FRAMEWORKS.get(pkg)
        if canonical:
            results.append(canonical)
    return results


def _extract_from_requirements_txt(content: str) -> list:
    """Extract real framework names from requirements.txt — skip CLI flags and extras."""
    results = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        # Skip CLI flags passed via requirements files (e.g. --config-file, --cov)
        if _CLI_FLAG_RE.match(line):
            continue
        # Strip version specifiers: flask>=2.0 → flask
        pkg = re.split(r'[>=<!\[\s;]', line)[0].strip().lower()
        if not pkg or _is_junk_token(pkg):
            continue
        canonical = _REAL_FRAMEWORKS.get(pkg)
        if canonical:
            results.append(canonical)
    return results


def _extract_from_pyproject_toml(content: str) -> list:
    """Extract framework names from pyproject.toml (Poetry + PEP 621 [project])."""
    results = []
    try:
        import tomllib
        data = tomllib.loads(content)
        proj = data.get("project") or {}
        proj_name = str(proj.get("name", "")).strip().lower()
        if proj_name in _REAL_FRAMEWORKS:
            results.append(_REAL_FRAMEWORKS[proj_name])
        for dep in proj.get("dependencies") or []:
            if isinstance(dep, str):
                pkg = re.split(r'[>=<!\[\s;]', dep.strip())[0].strip().lower()
                if pkg and not _is_junk_token(pkg) and pkg in _REAL_FRAMEWORKS:
                    results.append(_REAL_FRAMEWORKS[pkg])
        poetry = (data.get("tool") or {}).get("poetry") or {}
        p_name = str(poetry.get("name", "")).strip().lower()
        if p_name in _REAL_FRAMEWORKS:
            results.append(_REAL_FRAMEWORKS[p_name])
        for pkg in (poetry.get("dependencies") or {}).keys():
            pl = str(pkg).strip().lower()
            if pl in _REAL_FRAMEWORKS:
                results.append(_REAL_FRAMEWORKS[pl])
        if results:
            return results
    except Exception:
        pass
    in_deps = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped in ('[tool.poetry.dependencies]', '[project.dependencies]', '[dependencies]'):
            in_deps = True
            continue
        if stripped.startswith('[') and in_deps:
            in_deps = False
        if in_deps and '=' in stripped:
            pkg = stripped.split('=')[0].strip().strip('"').lower()
            if not _is_junk_token(pkg):
                canonical = _REAL_FRAMEWORKS.get(pkg)
                if canonical:
                    results.append(canonical)
    return results


def _extract_from_go_mod(content: str) -> list:
    """Extract framework names from go.mod — only known frameworks."""
    results = []
    for line in content.splitlines():
        parts = line.strip().split()
        if len(parts) >= 1:
            pkg_path = parts[0].lower()
            # Map known Go framework import paths
            for key, name in _REAL_FRAMEWORKS.items():
                if key in pkg_path and not _is_junk_token(pkg_path):
                    results.append(name)
                    break
    return results


def _extract_from_cargo_toml(content: str) -> list:
    """Extract framework names from Cargo.toml."""
    results = []
    in_deps = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped in ('[dependencies]', '[dev-dependencies]'):
            in_deps = True
            continue
        if stripped.startswith('[') and in_deps:
            in_deps = False
        if in_deps and '=' in stripped:
            pkg = stripped.split('=')[0].strip().lower()
            canonical = _REAL_FRAMEWORKS.get(pkg)
            if canonical:
                results.append(canonical)
    return results


_DETECTOR_VERSION = "2026.12.v6"


def detect_frameworks(repo_root: Path, current_state: dict = None) -> tuple:
    """
    Confidence-based framework detection.
    Only surfaces named frameworks from _REAL_FRAMEWORKS — never raw tokens,
    CLI flags, version strings, hashes, or CI tooling.
    """
    if (
        current_state
        and current_state.get("locked")
        and current_state.get("detector_version") == _DETECTOR_VERSION
    ):
        return [current_state.get("candidate")], current_state

    try:
        all_files = _scan_files(repo_root)
    except Exception:
        return [], {}

    file_names = {p.name for p in all_files}
    extensions = {p.suffix.lower() for p in all_files}

    # Extract real framework signals from manifests
    framework_hits: list = []

    for manifest_path in all_files:
        try:
            if manifest_path.name == "package.json":
                framework_hits.extend(_extract_from_package_json(manifest_path.read_text(errors="ignore")))
            elif manifest_path.name == "requirements.txt":
                framework_hits.extend(_extract_from_requirements_txt(manifest_path.read_text(errors="ignore")))
            elif manifest_path.name in ("pyproject.toml", "Pipfile"):
                framework_hits.extend(_extract_from_pyproject_toml(manifest_path.read_text(errors="ignore")))
            elif manifest_path.name == "setup.cfg":
                text = manifest_path.read_text(errors="ignore")
                m = re.search(r'(?m)^name\s*=\s*([A-Za-z0-9_.\-]+)', text)
                if m and m.group(1).lower() in _REAL_FRAMEWORKS:
                    framework_hits.append(_REAL_FRAMEWORKS[m.group(1).lower()])
            elif manifest_path.name == "setup.py":
                text = manifest_path.read_text(errors="ignore")
                m = re.search(r'\bname\s*=\s*["\']([A-Za-z0-9_.\-]+)["\']', text)
                if m and m.group(1).lower() in _REAL_FRAMEWORKS:
                    framework_hits.append(_REAL_FRAMEWORKS[m.group(1).lower()])
            elif manifest_path.name == "__version__.py":
                text = manifest_path.read_text(errors="ignore")
                m = re.search(r'(?m)^__title__\s*=\s*["\']([A-Za-z0-9_.\-]+)["\']', text)
                if m and m.group(1).lower() in _REAL_FRAMEWORKS:
                    framework_hits.append(_REAL_FRAMEWORKS[m.group(1).lower()])
            elif manifest_path.name == "go.mod":
                framework_hits.extend(_extract_from_go_mod(manifest_path.read_text(errors="ignore")))
            elif manifest_path.name == "Cargo.toml":
                framework_hits.extend(_extract_from_cargo_toml(manifest_path.read_text(errors="ignore")))
        except Exception:
            pass

    # Deduplicate preserving insertion order, most-repeated first
    fw_counts = Counter(framework_hits)
    tech_stack = [fw for fw, _ in fw_counts.most_common(8)]

    # Architecture detection from file signals
    arch_scores: dict = {
        "Fullstack Web Application": 0.0,
        "Backend Platform": 0.0,
        "Web Framework": 0.0,
        "HTTP Client Library": 0.0,
        "CLI / Tooling": 0.0,
        "Frontend SPA": 0.0,
        "Kernel / System Software": 0.0,
        "Distributed System": 0.0,
    }

    has_backend_fw = any(
        fw in tech_stack for fw in [
            "Flask", "Django", "FastAPI", "Express", "Spring Boot",
            "Ruby on Rails", "Laravel", "Gin", "Fiber", "NestJS",
        ]
    )
    has_frontend_fw = any(
        fw in tech_stack for fw in [
            "React", "Next.js", "Vue.js", "Svelte", "Angular",
            "Gatsby", "Astro", "Remix", "Nuxt.js",
        ]
    )
    has_frontend_dir = any("frontend" in str(p).lower().split("/") for p in all_files)
    has_backend_dir = any("backend" in str(p).lower().split("/") for p in all_files)

    if any(ext in extensions for ext in {".go", ".java", ".py", ".rb", ".php"}):
        arch_scores["Backend Platform"] += 0.3
    if has_backend_fw:
        arch_scores["Web Framework"] += 0.9

    if any(fw in tech_stack for fw in ["Requests", "HTTPX"]):
        arch_scores["HTTP Client Library"] += 0.9

    if any(fw in tech_stack for fw in ["Typer", "Click"]):
        arch_scores["CLI / Tooling"] += 0.9

    if any(ext in extensions for ext in {".tsx", ".jsx", ".vue", ".svelte", ".astro"}):
        arch_scores["Frontend SPA"] += 0.6
    if has_frontend_fw:
        arch_scores["Frontend SPA"] += 0.5

    if (has_frontend_fw or has_frontend_dir) and (has_backend_fw or has_backend_dir) and any(
        ext in extensions for ext in {".py", ".go", ".java", ".rb", ".php"}
    ):
        arch_scores["Fullstack Web Application"] += 1.4

    sys_exts = {".c", ".cpp", ".h", ".hpp", ".rs", ".S", ".asm"}
    web_exts = {".html", ".css", ".js", ".ts"}
    sys_count = sum(1 for p in all_files if p.suffix.lower() in sys_exts)
    web_count = sum(1 for p in all_files if p.suffix.lower() in web_exts)
    if sys_count > web_count and sys_count > 0:
        arch_scores["Kernel / System Software"] += 0.6
        if any(f in file_names for f in {"Makefile", "CMakeLists.txt", "Kconfig"}):
            arch_scores["Kernel / System Software"] += 0.4

    if any(fw in tech_stack for fw in ["Celery", "Temporal", "Kafka"]):
        arch_scores["Distributed System"] += 0.6
        if any(f in file_names for f in {"Dockerfile", "docker-compose.yml", "docker-compose.yaml"}):
            arch_scores["Distributed System"] += 0.3

    best_candidate = max(arch_scores, key=arch_scores.get)
    max_conf = arch_scores[best_candidate]

    if max_conf >= 0.4:
        return [best_candidate] + tech_stack[:6], {
            "candidate": best_candidate,
            "confidence": round(min(max_conf, 1.0), 2),
            "evidence_sources": ["Manifest Analysis"],
            "locked": max_conf >= 1.0,
            "detector_version": _DETECTOR_VERSION,
        }

    return tech_stack[:6], {}
