"""
repo_classifier.py — Repository type and domain module classification.

Reads from: File table (paths, content for README), Symbol table (class names),
DependencyEdge (structure). No LLM — fully deterministic, no hallucination risk.

Evidence-tiered classification:
- Tier 1: Direct structural evidence (application code, decorators, entrypoints)
- Tier 2: Config/dependency evidence (manifests, configs)
- Tier 3: Weak/indirect evidence (README, comments, test-only usage)
"""
from __future__ import annotations
import re
import logging
from pathlib import PurePosixPath
from collections import Counter, defaultdict
from enum import Enum
from sqlalchemy.orm import Session
from sqlalchemy import select, func

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.schemas.repository_brain import EvidenceRef

logger = logging.getLogger(__name__)

# ── File Source Role Classification ──────────────────────────────────────────────
# Each file is classified by its role before pattern matching
SOURCE_ROLE_PRODUCTION = "production_source"
SOURCE_ROLE_TEST = "test"
SOURCE_ROLE_EXAMPLE = "example"
SOURCE_ROLE_FIXTURE = "fixture"
SOURCE_ROLE_DOCUMENTATION = "documentation"
SOURCE_ROLE_CONFIGURATION = "configuration"
SOURCE_ROLE_RUNTIME_ENTRYPOINT = "runtime_entrypoint"

# ── Evidence Kinds (replacing Tier 1/2/3) ────────────────────────────────────────
# Evidence strength hierarchy:
# VERIFIED: RUNTIME_ENTRYPOINT + ACTUAL_USAGE + DEPLOYMENT_CONFIG
# VERIFIED: FRAMEWORK_IMPLEMENTATION + ACTUAL_USAGE + PACKAGE_METADATA
# VERIFIED: DECLARED_DEPENDENCY + DIRECT_IMPORT + ACTUAL_USAGE
# INFERRED: DECLARED_DEPENDENCY + DIRECT_IMPORT
# INFERRED: DECLARED_DEPENDENCY only
# WEAK: ACTUAL_USAGE in test/example only
# WEAK/UNKNOWN: README / docs / comments only

EVIDENCE_DECLARED_DEPENDENCY = "declared_dependency"
EVIDENCE_DIRECT_IMPORT = "direct_import"
EVIDENCE_ACTUAL_USAGE = "actual_usage"
EVIDENCE_CONFIGURATION = "configuration"
EVIDENCE_ADAPTER = "adapter"
EVIDENCE_RUNTIME_ENTRYPOINT = "runtime_entrypoint"
EVIDENCE_FRAMEWORK_IMPLEMENTATION = "framework_implementation"

# Generic directory names to exclude from domain signals
_GENERIC_DIRS = frozenset({
    "src", "lib", "bin", "build", "dist", "out", "target", "obj",
    "test", "tests", "spec", "specs", "example", "examples", "demo", "demos",
    "doc", "docs", "documentation", "readme", "license", "licenses",
    "vendor", "node_modules", "bower_components", "packages", "deps",
    "config", "conf", "cfg", "settings", "setup", "scripts", "tools",
    "util", "utils", "helper", "helpers", "common", "shared", "core",
    "internal", "private", "public", "assets", "static", "media", "images",
    "styles", "css", "scss", "less", "fonts", "icons", "components",
    "containers", "pages", "views", "layouts", "templates", "partials",
    "migrations", "seeds", "fixtures", "factories", "mocks", "stubs",
    "bench", "benchmark", "perf", "profile", "debug", "tmp", "temp",
    "cache", "logs", "log", "coverage", "reports", "artifacts",
    "docker", "k8s", "kubernetes", "helm", "terraform", "ansible",
    "ci", "cd", "github", "gitlab", "bitbucket", "jenkins", "circleci",
    ".git", ".github", ".gitlab", ".vscode", ".idea", ".vs",
})

# ── Framework Tier 1 Structural Evidence ────────────────────────────────────────
# These patterns are DIRECT evidence of an application framework
# If found, the framework is the APPLICATION_FRAMEWORK (not just a dependency)

TIER_1_PYTHON = {
    "fastapi": [
        r"FastAPI\s*\(",
        r"APIRouter\s*\(",
        r"@app\.(get|post|put|delete|patch|head|options|trace)\s*\(",
        r"include_router\s*\(",
    ],
    "flask": [
        r"Flask\s*\(",
        r"@app\.route\s*\(",
        r"Blueprint\s*\(",
    ],
    "django": [
        r"manage\.py",
        r"django\.conf\.settings",
        r"django\.urls",
        r"urlpatterns\s*=",
        r"django\.db\.models",
        r"django\.views",
        r"django\.middleware",
        r"django\.apps\.AppConfig",
    ],
    "starlette": [
        r"Starlette\s*\(",
        r"Router\s*\(",
        r"@router\.(get|post|put|delete|patch)\s*\(",
    ],
    "tornado": [
        r"tornado\.web\.Application",
        r"tornado\.web\.RequestHandler",
    ],
    "bottle": [
        r"bottle\.run\s*\(",
        r"@route\s*\(",
    ],
    "falcon": [
        r"falcon\.API\s*\(",
        r"falcon\.App\s*\(",
    ],
    "aiohttp": [
        r"aiohttp\.web\.Application",
        r"web\.Application\s*\(",
    ],
    "sanic": [
        r"Sanic\s*\(",
        r"@app\.(get|post|put|delete)\s*\(",
    ],
    "quart": [
        r"Quart\s*\(",
        r"@app\.(get|post|put|delete)\s*\(",
    ],
}

TIER_1_TYPESCRIPT = {
    "express": [
        r"express\s*\(",
        r"app\.(get|post|put|delete|patch|use)\s*\(",
        r"express\.Router\s*\(",
        r"Router\s*\(",
    ],
    "fastify": [
        r"fastify\s*\(",
        r"fastify\s*=\s*require\(['\"]fastify['\"]\)",
    ],
    "koa": [
        r"new\s+Koa\s*\(",
        r"require\(['\"]koa['\"]\)",
    ],
    "nestjs": [
        r"@nestjs/core",
        r"NestFactory",
        r"@Module\s*\(",
        r"@Controller\s*\(",
    ],
    "hapi": [
        r"@hapi/hapi",
        r"Hapi\.server\s*\(",
    ],
    "next": [
        r"next\.config\.(js|ts)",
        r"next\/app",
    ],
    "nuxt": [
        r"nuxt\.config\.(js|ts)",
    ],
}

TIER_1_GO = {
    "gin": [
        r"gin\.Default\s*\(",
        r"gin\.New\s*\(",
        r"gin\.Engine",
    ],
    "chi": [
        r"chi\.NewRouter",
        r"chi\.Mux",
        r"github\.com/go-chi/chi",
    ],
    "echo": [
        r"echo\.New\s*\(",
        r"echo\.Instance",
    ],
    "fiber": [
        r"fiber\.New\s*\(",
        r"github\.com/gofiber/fiber",
    ],
    "gorilla/mux": [
        r"gorilla/mux",
        r"mux\.NewRouter",
    ],
    "httprouter": [
        r"httprouter\.New\s*\(",
    ],
}

TIER_1_JAVA = {
    "spring": [
        r"@SpringBootApplication",
        r"@RestController",
        r"@RequestMapping",
        r"@GetMapping",
        r"@PostMapping",
        r"@Autowired",
        r"@Service",
        r"@Repository",
        r"@Entity",
    ],
    "spring-boot": [
        r"spring-boot-starter",
        r"SpringApplication\.run",
    ],
    "quarkus": [
        r"io\.quarkus",
        r"@QuarkusMain",
    ],
    "micronaut": [
        r"io\.micronaut",
        r"@Controller\s*\(",
    ],
    "play": [
        r"play\.api",
        r"play\.mvc",
    ],
}

TIER_1_RUST = {
    "actix-web": [
        r"actix_web",
        r"HttpServer::new",
        r"App::new",
    ],
    "axum": [
        r"axum",
        r"Router::new",
    ],
    "warp": [
        r"warp",
        r"Filter::",
    ],
    "rocket": [
        r"rocket",
        r"#[get\(|post\(|put\(|delete\(",
    ],
}

TIER_1_CSHARP = {
    "aspnet": [
        r"Microsoft\.AspNetCore",
        r"ControllerBase",
        r"\[ApiController\]",
        r"MapControllers",
    ],
    "minimal-api": [
        r"WebApplication\.Create",
        r"MapGet|MapPost|MapPut|MapDelete",
    ],
}

# ── Framework Implementation Patterns (Provider-side) ───────────────────────────
# These patterns indicate the repo IMPLEMENTS the framework (provider)
# Found in PRODUCTION_SOURCE with package exports

FRAMEWORK_IMPL_PYTHON = {
    "fastapi": [
        r"class\s+FastAPI\b",
        r"def\s+FastAPI\s*\(",
    ],
    "flask": [
        r"class\s+Flask\b",
        r"def\s+Flask\s*\(",
    ],
    "django": [
        r"class\s+AppConfig\b",
        r"django\.apps",
    ],
    "starlette": [
        r"class\s+Starlette\b",
        r"class\s+Router\b",
    ],
    "tornado": [
        r"class\s+Application\b",
        r"tornado\.web\.Application",
    ],
    "falcon": [
        r"class\s+(?:API|App)\b",
    ],
    "aiohttp": [
        r"class\s+Application\b",
    ],
    "sanic": [
        r"class\s+Sanic\b",
    ],
    "quart": [
        r"class\s+Quart\b",
    ],
}

FRAMEWORK_IMPL_TYPESCRIPT = {
    "express": [
        r"function\s+express\s*\(",
        r"express\s*=\s*require\(['\"]express['\"]\)",
    ],
    "fastify": [
        r"function\s+fastify\s*\(",
    ],
    "koa": [
        r"function\s+Koa\s*\(",
        r"class\s+Koa\b",
    ],
    "nestjs": [
        r"class\s+NestFactory\b",
        r"@nestjs/core",
    ],
    "hapi": [
        r"function\s+server\s*\(",
    ],
    "next": [
        r"next\.config\.(js|ts)",
    ],
    "nuxt": [
        r"nuxt\.config\.(js|ts)",
    ],
}

FRAMEWORK_IMPL_GO = {
    "gin": [
        r"func\s+New\s*\(",
        r"gin\.Engine",
    ],
    "chi": [
        r"func\s+NewRouter\s*\(",
        r"chi\.Mux",
    ],
    "echo": [
        r"func\s+New\s*\(",
    ],
    "fiber": [
        r"func\s+New\s*\(",
    ],
}

FRAMEWORK_IMPL_JAVA = {
    "spring": [
        r"class\s+SpringBootApplication\b",
        r"@SpringBootApplication",
    ],
    "spring-boot": [
        r"SpringApplication\.run",
    ],
    "quarkus": [
        r"@QuarkusMain",
    ],
    "micronaut": [
        r"@Controller\s*\(",
    ],
}

FRAMEWORK_IMPL_RUST = {
    "actix-web": [
        r"struct\s+App\b",
        r"HttpServer::new",
    ],
    "axum": [
        r"struct\s+Router\b",
        r"Router::new",
    ],
}

FRAMEWORK_IMPL_CSHARP = {
    "aspnet": [
        r"WebApplication\.Create",
        r"class\s+Program\b",
    ],
}

# ── Testing Frameworks (NEVER application framework) ──────────────────────────
TESTING_FRAMEWORKS = frozenset({
    # Python
    "pytest", "unittest", "nose", "nose2", "tox", "coverage", "hypothesis",
    "mock", "unittest.mock", "pytest-mock", "factory_boy", "faker",
    # JavaScript/TypeScript
    "jest", "vitest", "mocha", "chai", "cypress", "playwright",
    "testing-library", "supertest", "karma", "jasmine", "ava",
    # Java
    "junit", "testng", "mockito", "assertj", "hamcrest",
    # Go
    "testify", "ginkgo", "gomock",
    # Rust
    "proptest", "mockall",
    # C#
    "xunit", "nunit", "mstest", "moq",
    # Generic
    "test", "testing", "spec", "specs",
})

# ── Tier 2 Framework Evidence (Config/Dependency) ─────────────────────────────
# These are package names that indicate framework PRESENCE but not necessarily
# that the repo IS an application built with that framework

TIER_2_PYTHON = {
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "starlette": "Starlette",
    "tornado": "Tornado",
    "bottle": "Bottle",
    "falcon": "Falcon",
    "aiohttp": "aiohttp",
    "sanic": "Sanic",
    "quart": "Quart",
    "tornado": "Tornado",
    "bottle": "Bottle",
    "falcon": "Falcon",
}

TIER_2_TYPESCRIPT = {
    "express": "Express",
    "fastify": "Fastify",
    "koa": "Koa",
    "nestjs": "NestJS",
    "hapi": "Hapi",
    "next": "Next.js",
    "nuxt": "Nuxt.js",
    "sveltekit": "SvelteKit",
    "remix": "Remix",
    "astro": "Astro",
    "gatsby": "Gatsby",
}

TIER_2_GO = {
    "gin": "Gin",
    "chi": "Chi",
    "echo": "Echo",
    "fiber": "Fiber",
    "gorilla/mux": "Gorilla Mux",
    "httprouter": "HttpRouter",
    "fiber": "Fiber",
}

TIER_2_JAVA = {
    "spring-boot": "Spring Boot",
    "spring-web": "Spring Web",
    "spring-mvc": "Spring MVC",
    "quarkus": "Quarkus",
    "micronaut": "Micronaut",
    "play": "Play",
    "vertx": "Vert.x",
}

TIER_2_RUST = {
    "actix-web": "Actix Web",
    "axum": "Axum",
    "warp": "Warp",
    "rocket": "Rocket",
    "tide": "Tide",
}

TIER_2_CSHARP = {
    "aspnetcore": "ASP.NET Core",
    "microsoft.aspnetcore": "ASP.NET Core",
}

# ── Testing Framework Package Names ───────────────────────────────────────────
TESTING_PACKAGES = frozenset({
    # Python
    "pytest", "unittest", "nose", "nose2", "tox", "coverage", "hypothesis",
    "mock", "pytest-mock", "factory_boy", "faker", "freezegun",
    # JavaScript/TypeScript
    "jest", "vitest", "mocha", "chai", "cypress", "playwright",
    "@testing-library", "supertest", "karma", "jasmine", "ava",
    # Java
    "junit", "testng", "mockito", "assertj", "hamcrest",
    # Go
    "testify", "ginkgo", "gomock",
    # Rust
    "proptest", "mockall",
    # C#
    "xunit", "nunit", "mstest", "moq",
    # Generic
    "test", "testing", "spec", "specs",
})

# ── Library Indicators (packages that suggest LIBRARY repo type) ──────────────
LIBRARY_INDICATORS = frozenset({
    # Python
    "setuptools", "wheel", "twine", "build", "pyproject.toml",
    # JS/TS
    "tsc", "typescript", "rollup", "webpack", "vite", "esbuild",
    # Go
    "go.mod",
    # Rust
    "cargo.toml",
    # C#
    ".csproj",
})

# ── CLI Indicators ────────────────────────────────────────────────────────────
CLI_INDICATORS = frozenset({
    # Python
    "click", "typer", "argparse", "fire", "cliff", "cement", "cliff",
    "argcomplete", "prompt_toolkit",
    # JS/TS
    "commander", "yargs", "vorpal", "oclif", "meow", "caporal",
    # Go
    "cobra", "pflag", "kingpin",
    # Rust
    "clap", "structopt", "argh",
    # C#
    "system.commandline", "commandlineparser",
})

# ── Service/Infrastructure Indicators ────────────────────────────────────────
SERVICE_INDICATORS = frozenset({
    "dockerfile", "docker-compose", "kubernetes", "k8s", "helm",
    "terraform", "ansible", "prometheus", "grafana", "jaeger",
    "zipkin", "opentelemetry", "consul", "vault", "nomad",
})


def _classify_file_role(path: str, file_kind: str, content: str) -> str:
    """Classify file role before pattern matching."""
    path_lower = (path or "").lower()
    
    if file_kind == "test" or "test" in path_lower or "spec" in path_lower:
        return SOURCE_ROLE_TEST
    if "example" in path_lower or "demo" in path_lower:
        return SOURCE_ROLE_EXAMPLE
    if path_lower.endswith((".md", ".rst", ".txt")) or "doc" in path_lower or "readme" in path_lower:
        return SOURCE_ROLE_DOCUMENTATION
    if any(path_lower.endswith(ext) for ext in [".toml", ".json", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".config", ".properties"]):
        return SOURCE_ROLE_CONFIGURATION
    if path_lower in {"main.py", "app.py", "index.js", "index.ts", "main.go", "cmd/main.go", "manage.py", "program.cs", "program.java", "main.rs", "src/main.rs", "bin/main.rs"}:
        return SOURCE_ROLE_RUNTIME_ENTRYPOINT
    return SOURCE_ROLE_PRODUCTION


def _get_evidence_tier(source_type: str) -> int:
    """Map evidence source type to tier (1=strongest, 3=weakest)."""
    tier_1 = {
        "ast", "flow_trace", "flow_tracer", "graph_service",
        "architecture_detector", "entrypoint_service", "api_detection",
        "impact_analysis", "symbol_graph", "graph_service"
    }
    tier_2 = {
        "manifest", "manifest_file", "metadata", "config", "config_file",
        "config_analysis", "database", "repo_classifier",
        "archetype_service", "overview_insights", "stack_classification",
        "file_kind_config", "file_kind_docs", "import", "docker_file"
    }
    tier_3 = {"structure", "readme", "metadata_chunk", "test"}
    
    if source_type in tier_1:
        return 1
    if source_type in tier_2:
        return 2
    if source_type in tier_3:
        return 3
    return 3


def _determine_evidence_kind(file_role: str, pattern_type: str, framework_name: str, 
                              is_provider_pattern: bool = False) -> tuple[str, str]:
    """
    Determine evidence kind and category based on file role and pattern context.
    Returns (evidence_kind, category).
    """
    # Provider patterns in production source = framework implementation
    if is_provider_pattern and file_role == SOURCE_ROLE_PRODUCTION:
        return EVIDENCE_FRAMEWORK_IMPLEMENTATION, "framework_implementation"
    
    # Consumer patterns in production source/runtime entrypoint = actual usage
    if file_role in (SOURCE_ROLE_PRODUCTION, SOURCE_ROLE_RUNTIME_ENTRYPOINT):
        if pattern_type == "structural":
            return EVIDENCE_ACTUAL_USAGE, "application_framework"
        return EVIDENCE_ACTUAL_USAGE, "application_framework"
    
    # Config files
    if file_role == SOURCE_ROLE_CONFIGURATION:
        return EVIDENCE_CONFIGURATION, "framework_support"
    
    # Test/example files
    if file_role in (SOURCE_ROLE_TEST, SOURCE_ROLE_EXAMPLE, SOURCE_ROLE_FIXTURE):
        return EVIDENCE_ACTUAL_USAGE, "testing_framework"
    
    # Documentation
    if file_role == SOURCE_ROLE_DOCUMENTATION:
        return None, None  # Will be handled separately as README evidence
    
    return None, None


class FrameworkDetectionResult:
    """Result of framework detection with evidence kind and category."""
    def __init__(self, name: str, category: str, evidence_kind: str, status: str, 
                 evidence: list, confidence: int, version: str = None):
        self.name = name
        self.category = category  # "application_framework", "testing_framework", "library_support", "integration", "build_tool", "runtime", "infrastructure", "framework_implementation"
        self.evidence_kind = evidence_kind  # "declared_dependency", "direct_import", "actual_usage", "configuration", "adapter", "runtime_entrypoint", "framework_implementation"
        self.status = status
        self.evidence = evidence
        self.confidence = confidence
        self.version = version


class RepoClassifier:
    def __init__(self, db: Session):
        self.db = db

    def classify(self, repository_id: str) -> dict:
        """
        Classify repository type and extract domain modules.
        Returns confidence-scored results derived purely from indexed data.
        """
        try:
            return self._run(repository_id)
        except Exception as e:
            logger.error("[RepoClassifier] failed repo=%s: %s", repository_id, e)
            return {
                "repo_type": "UNKNOWN",
                "repo_type_confidence": 0,
                "domain_modules": [],
                "architecture_pattern": "unknown",
                "circular_deps": [],
                "god_modules": [],
                "repo_category": "UNKNOWN",
            }

    def _run(self, repository_id: str) -> dict:
        # ── Collect data from DB ──────────────────────────────────────────────
        files = self.db.execute(
            select(File.path, File.language, File.file_kind, File.content, File.line_count,
                   File.is_generated, File.is_vendor, File.imports_list)
            .where(File.repository_id == repository_id)
        ).all()

        if not files:
            return {
                "repo_type": "UNKNOWN",
                "repo_type_confidence": 0,
                "domain_modules": [],
                "architecture_pattern": "unknown",
                "circular_deps": [],
                "god_modules": [],
                "repo_category": "UNKNOWN",
            }

        all_paths = [f[0] or "" for f in files]
        folder_names = set()
        for p in all_paths:
            parts = PurePosixPath(p).parts
            if len(parts) > 1:
                folder_names.add(parts[0].lower())
                if len(parts) > 2:
                    folder_names.add(parts[1].lower())

        # Read README content
        readme_content = ""
        for path, _, _, content, _, _, _, _ in files:
            if path and PurePosixPath(path).name.lower().startswith("readme"):
                readme_content = (content or "").lower()
                break

        # Read manifest files for package detection
        manifest_packages: set[str] = set()
        for path, _, _, content, _, _, _, imports_list in files:
            if imports_list:
                for imp in imports_list.split(','):
                    imp = imp.strip().lower()
                    if imp:
                        manifest_packages.add(imp)

            p_lower = (path or "").lower()
            if not content:
                continue
            if p_lower.endswith("requirements.txt"):
                for line in content.splitlines():
                    pkg = re.split(r"[>=<!;\[\s]", line.strip())[0].strip().lower()
                    if pkg and not pkg.startswith("#"):
                        manifest_packages.add(pkg)
            elif p_lower.endswith("package.json"):
                import json as _json
                try:
                    data = _json.loads(content)
                    for dep_dict in [data.get("dependencies", {}), data.get("devDependencies", {})]:
                        manifest_packages.update(k.lower() for k in dep_dict)
                except Exception:
                    pass
            elif p_lower.endswith("go.mod"):
                for line in content.splitlines():
                    if line.startswith("require") or ("\t" in line and "/" in line):
                        parts = line.strip().split()
                        if parts:
                            manifest_packages.add(parts[0].lower())
            elif p_lower.endswith("cargo.toml"):
                for line in content.splitlines():
                    if "=" in line and not line.strip().startswith("#"):
                        pkg = line.split("=")[0].strip().lower()
                        manifest_packages.add(pkg)

        # ── Detect frameworks with evidence kinds ─────────────────────────────
        framework_results = self._detect_frameworks_with_evidence(
            files, manifest_packages, readme_content, folder_names, all_paths
        )

        # ── Separate frameworks by category ──────────────────────────────────
        app_frameworks = [f for f in framework_results if f.category == "application_framework"]
        testing_frameworks = [f for f in framework_results if f.category == "testing_framework"]
        library_support = [f for f in framework_results if f.category == "framework_support"]
        integration = [f for f in framework_results if f.category == "integration"]
        build_tools = [f for f in framework_results if f.category == "build_tool"]
        runtime = [f for f in framework_results if f.category == "runtime"]
        infrastructure = [f for f in framework_results if f.category == "infrastructure"]

        # ── Build stack dict with categories ──────────────────────────────────
        stack_dict = defaultdict(list)
        for f in framework_results:
            cat = f.category.replace("_", " ").title()
            if cat not in stack_dict:
                stack_dict[cat] = []
            stack_dict[cat].append({
                "name": f.name,
                "confidence": f.confidence,
                "status": f.status,
                "evidence": [e.basis for e in f.evidence] if f.evidence else ["Detected"],
                "paths": [e.file for e in f.evidence if e.file] if f.evidence else [],
                "method": "Evidence-kind detection",
                "framework_category": f.category,
                "evidence_kind": f.evidence_kind,
            })

        # ── Repo type classification ──────────────────────────────────────────
        repo_category, repo_type_confidence = self._classify_repo_type(
            folder_names, all_paths, manifest_packages, readme_content,
            app_frameworks, testing_frameworks, library_support, files
        )

        # ── Domain module extraction ──────────────────────────────────────────
        domain_modules = self._extract_domain_modules(repository_id, files, repo_category)

        # ── Architecture pattern detection ────────────────────────────────────
        arch_pattern = self._detect_architecture_pattern(
            folder_names, all_paths, manifest_packages, repo_category
        )

        # ── Graph analysis: circular deps + god modules ───────────────────────
        circular_deps = self._detect_circular_deps(repository_id)
        god_modules = self._detect_god_modules(repository_id, files)

        # ── Build final stack with categories ────────────────────────────────
        primary_fw = None
        best_conf = 0.0
        # Find primary framework from application frameworks
        for f in app_frameworks:
            if f.confidence > best_conf:
                best_conf = f.confidence
                primary_fw = f.name
        for cat, items in sorted(stack_dict.items()):
            sorted_stack = sorted(items, key=lambda x: x["name"])
            stack_dict[cat] = sorted_stack

        return {
            "repo_type": repo_category,
            "repo_type_confidence": int(repo_type_confidence),
            "repo_category": repo_category,
            "domain_modules": domain_modules,
            "architecture_pattern": arch_pattern["pattern"],
            "architecture_pattern_confidence": arch_pattern["confidence"],
            "architecture_evidence": arch_pattern["evidence"],
            "circular_deps": circular_deps[:5],
            "god_modules": god_modules[:5],
            "stack": dict(stack_dict),
            "primary_framework": primary_fw,
            "application_frameworks": [f.name for f in app_frameworks],
            "testing_frameworks": [f.name for f in testing_frameworks],
            "library_support": [f.name for f in library_support],
        }

    def _detect_frameworks_with_evidence(
        self, files: list, manifest_packages: set, readme_content: str,
        folder_names: set, all_paths: list
        ) -> list:
        """
        Detect frameworks with evidence kinds (replaces tier-based detection).
        Returns list of FrameworkDetectionResult.
        """
        results = []
    
        # Track evidence by framework and kind
        framework_evidence = defaultdict(lambda: {
            "declared_dependency": [],
            "direct_import": [],
            "actual_usage": [],
            "configuration": [],
            "adapter": [],
            "runtime_entrypoint": [],
            "framework_implementation": [],
            "test_usage": [],
            "readme_mention": [],
        })
    
        # Build import lookup for direct import detection
        imports_by_file = {}
        for path, _, _, _, _, _, _, imports_list in files:
            if imports_list:
                imports_by_file[path] = [imp.strip().lower() for imp in imports_list.split(',') if imp.strip()]
    
        # Map package names to framework names for quick lookup
        pkg_to_framework = {}
        for fw, pkg in TIER_2_PYTHON.items():
            pkg_to_framework[pkg.lower()] = fw
        for fw, pkg in TIER_2_TYPESCRIPT.items():
            pkg_to_framework[pkg.lower()] = fw
        for fw, pkg in TIER_2_GO.items():
            pkg_to_framework[pkg.lower()] = fw
        for fw, pkg in TIER_2_JAVA.items():
            pkg_to_framework[pkg.lower()] = fw
        for fw, pkg in TIER_2_RUST.items():
            pkg_to_framework[pkg.lower()] = fw
        for fw, pkg in TIER_2_CSHARP.items():
            pkg_to_framework[pkg.lower()] = fw
    
        # Provider patterns for framework implementation detection
        provider_patterns = {
            "python": FRAMEWORK_IMPL_PYTHON,
            "typescript": FRAMEWORK_IMPL_TYPESCRIPT,
            "javascript": FRAMEWORK_IMPL_TYPESCRIPT,
            "go": FRAMEWORK_IMPL_GO,
            "java": FRAMEWORK_IMPL_JAVA,
            "rust": FRAMEWORK_IMPL_RUST,
            "csharp": FRAMEWORK_IMPL_CSHARP,
        }
    
        # Consumer patterns (existing TIER_1 patterns)
        consumer_patterns = {
            "python": TIER_1_PYTHON,
            "typescript": TIER_1_TYPESCRIPT,
            "javascript": TIER_1_TYPESCRIPT,
            "go": TIER_1_GO,
            "java": TIER_1_JAVA,
            "rust": TIER_1_RUST,
            "csharp": TIER_1_CSHARP,
        }
    
        # ── Scan source files for evidence ───────────────────────────────────
        for path, lang, file_kind, content, _, is_gen, is_vendor, _ in files:
            if is_gen or is_vendor or not content:
                continue
        
            file_role = _classify_file_role(path, file_kind, content)
            lang_lower = (lang or "").lower()
            content_lower = content.lower()
            path_lower = path.lower()
        
            # Get imports for this file
            file_imports = imports_by_file.get(path, [])
        
            # Check provider patterns (framework implementation)
            prov_patterns = provider_patterns.get(lang_lower, {})
            for fw, patterns in prov_patterns.items():
                for pattern in patterns:
                    if re.search(pattern, content, re.IGNORECASE):
                        framework_evidence[fw]["framework_implementation"].append(
                            f"{path}:provider_pattern:{pattern}"
                        )
        
            # Check consumer patterns (framework usage)
            consumer_patterns = consumer_patterns.get(lang_lower, {})
            for fw, patterns in consumer_patterns.items():
                for pattern in patterns:
                    if re.search(pattern, content, re.IGNORECASE):
                        framework_evidence[fw]["actual_usage"].append(
                            f"{path}:consumer_pattern:{pattern}"
                        )
        
            # Check direct imports
            for imp in file_imports:
                if imp in pkg_to_framework:
                    fw = pkg_to_framework[imp]
                    framework_evidence[fw]["direct_import"].append(
                        f"{path}:import:{imp}"
                    )
    
        # ── Manifest/Dependency evidence (declared dependency) ──────────────
        for fw, pkg_name in TIER_2_PYTHON.items():
            if pkg_name.lower() in manifest_packages:
                framework_evidence[fw]["declared_dependency"].append(f"requirements.txt:{pkg_name}")
    
        for fw, pkg_name in TIER_2_TYPESCRIPT.items():
            if pkg_name.lower() in manifest_packages:
                framework_evidence[fw]["declared_dependency"].append(f"package.json:{pkg_name}")
    
        for fw, pkg_name in TIER_2_GO.items():
            if pkg_name.lower() in manifest_packages:
                framework_evidence[fw]["declared_dependency"].append(f"go.mod:{pkg_name}")
    
        for fw, pkg_name in TIER_2_JAVA.items():
            if pkg_name.lower() in manifest_packages:
                framework_evidence[fw]["declared_dependency"].append(f"pom.xml/build.gradle:{pkg_name}")
    
        for fw, pkg_name in TIER_2_RUST.items():
            if pkg_name.lower() in manifest_packages:
                framework_evidence[fw]["declared_dependency"].append(f"Cargo.toml:{pkg_name}")
    
        for fw, pkg_name in TIER_2_CSHARP.items():
            if pkg_name.lower() in manifest_packages:
                framework_evidence[fw]["declared_dependency"].append(f".csproj:{pkg_name}")
    
        # ── Configuration evidence ──────────────────────────────────────────
        for path, lang, file_kind, content, _, is_gen, is_vendor, _ in files:
            if is_gen or is_vendor or not content:
                continue
            file_role = _classify_file_role(path, file_kind, content)
            if file_role == SOURCE_ROLE_CONFIGURATION:
                content_lower = content.lower()
                for fw, pkg_name in TIER_2_PYTHON.items():
                    if pkg_name.lower() in content_lower:
                        framework_evidence[fw]["configuration"].append(f"{path}:config")
                for fw, pkg_name in TIER_2_TYPESCRIPT.items():
                    if pkg_name.lower() in content_lower:
                        framework_evidence[fw]["configuration"].append(f"{path}:config")
                for fw, pkg_name in TIER_2_GO.items():
                    if pkg_name.lower() in content_lower:
                        framework_evidence[fw]["configuration"].append(f"{path}:config")
    
        # ── Runtime entrypoint evidence ────────────────────────────────────
        for path, lang, file_kind, content, _, is_gen, is_vendor, _ in files:
            if is_gen or is_vendor or not content:
                continue
            file_role = _classify_file_role(path, file_kind, content)
            if file_role == SOURCE_ROLE_RUNTIME_ENTRYPOINT:
                content_lower = content.lower()
                for fw, patterns in TIER_1_PYTHON.items():
                    for pattern in patterns:
                        if re.search(pattern, content_lower):
                            framework_evidence[fw]["runtime_entrypoint"].append(f"{path}:entrypoint")
                for fw, patterns in TIER_1_TYPESCRIPT.items():
                    for pattern in patterns:
                        if re.search(pattern, content_lower):
                            framework_evidence[fw]["runtime_entrypoint"].append(f"{path}:entrypoint")
    
        # ── README evidence (weak) ──────────────────────────────────────────
        if readme_content:
            for fw in pkg_to_framework.values():
                if fw.lower() in readme_content:
                    framework_evidence[fw]["readme_mention"].append("README")
    
        # ── Test/example usage (weak) ───────────────────────────────────────
        for path, lang, file_kind, content, _, is_gen, is_vendor, _ in files:
            if is_gen or is_vendor or not content:
                continue
            file_role = _classify_file_role(path, file_kind, content)
            if file_role in (SOURCE_ROLE_TEST, SOURCE_ROLE_EXAMPLE, SOURCE_ROLE_FIXTURE):
                content_lower = content.lower()
                for fw in pkg_to_framework.values():
                    if fw.lower() in content_lower:
                        framework_evidence[fw]["test_usage"].append(f"{path}:test")
    
        # ── Collect all frameworks detected ────────────────────────────────
        all_frameworks = set(framework_evidence.keys())
    
        # Add frameworks from manifest
        for fw, pkg in TIER_2_PYTHON.items():
            if pkg.lower() in manifest_packages:
                all_frameworks.add(fw)
        for fw, pkg in TIER_2_TYPESCRIPT.items():
            if pkg.lower() in manifest_packages:
                all_frameworks.add(fw)
        for fw, pkg in TIER_2_GO.items():
            if pkg.lower() in manifest_packages:
                all_frameworks.add(fw)
        for fw, pkg in TIER_2_JAVA.items():
            if pkg.lower() in manifest_packages:
                all_frameworks.add(fw)
        for fw, pkg in TIER_2_RUST.items():
            if pkg.lower() in manifest_packages:
                all_frameworks.add(fw)
        for fw, pkg in TIER_2_CSHARP.items():
            if pkg.lower() in manifest_packages:
                all_frameworks.add(fw)
    
        # ── Evaluate evidence for each framework ───────────────────────────
        for fw in all_frameworks:
            ev = framework_evidence[fw]
        
            # Count evidence by kind
            has_declared = len(ev["declared_dependency"]) > 0
            has_import = len(ev["direct_import"]) > 0
            has_usage = len(ev["actual_usage"]) > 0
            has_config = len(ev["configuration"]) > 0
            has_adapter = len(ev["adapter"]) > 0
            has_entrypoint = len(ev["runtime_entrypoint"]) > 0
            has_impl = len(ev["framework_implementation"]) > 0
            has_test = len(ev["test_usage"]) > 0
            has_readme = len(ev["readme_mention"]) > 0
        
            # Determine evidence kind, category, status, confidence
            evidence_kind = None
            category = None
            status = "UNKNOWN"
            confidence = 0
            evidence_list = []
        
            # Testing frameworks are always testing_framework
            if fw.lower() in TESTING_FRAMEWORKS:
                category = "testing_framework"
                if has_test:
                    evidence_kind = EVIDENCE_ACTUAL_USAGE
                    status = "WEAK"
                    confidence = 40
                elif has_readme:
                    evidence_kind = None
                    status = "WEAK"
                    confidence = 20
                else:
                    continue
        
            # Framework implementation (provider)
            elif has_impl and has_usage:
                category = "framework_implementation"
                evidence_kind = EVIDENCE_FRAMEWORK_IMPLEMENTATION
                status = "VERIFIED"
                confidence = 90
        
            # Framework implementation without usage (library/framework code)
            elif has_impl:
                category = "framework_implementation"
                evidence_kind = EVIDENCE_FRAMEWORK_IMPLEMENTATION
                status = "VERIFIED"
                confidence = 85
        
            # Runtime entrypoint + actual usage + declared dependency = VERIFIED application framework
            elif has_entrypoint and has_usage and has_declared:
                category = "application_framework"
                evidence_kind = EVIDENCE_RUNTIME_ENTRYPOINT
                status = "VERIFIED"
                confidence = 95
        
            # Declared dependency + direct import + actual usage = VERIFIED
            elif has_declared and has_import and has_usage:
                category = "application_framework"
                evidence_kind = EVIDENCE_ACTUAL_USAGE
                status = "VERIFIED"
                confidence = 85
        
            # Declared dependency + direct import = INFERRED
            elif has_declared and has_import:
                category = "application_framework"
                evidence_kind = EVIDENCE_DIRECT_IMPORT
                status = "INFERRED"
                confidence = 65
        
            # Declared dependency only = INFERRED (weak)
            elif has_declared:
                category = "integration"
                evidence_kind = EVIDENCE_DECLARED_DEPENDENCY
                status = "INFERRED"
                confidence = 45
        
            # Config only = framework_support
            elif has_config:
                category = "framework_support"
                evidence_kind = EVIDENCE_CONFIGURATION
                status = "INFERRED"
                confidence = 50
        
            # Test-only usage = testing_framework or WEAK
            elif has_test:
                if fw.lower() in TESTING_FRAMEWORKS:
                    category = "testing_framework"
                else:
                    category = "testing_framework"
                evidence_kind = EVIDENCE_ACTUAL_USAGE
                status = "WEAK"
                confidence = 30
        
            # README only = WEAK/UNKNOWN
            elif has_readme:
                category = "integration"
                evidence_kind = None
                status = "WEAK"
                confidence = 20
        
            else:
                continue  # No significant evidence
        
            # Build evidence list
            evidence = []
            for p in ev["framework_implementation"]:
                evidence.append(EvidenceRef(source_type="ast", file=p.split(":")[0] if ":" in p else "unknown", basis=f"Framework implementation: {p}"))
            for p in ev["actual_usage"]:
                evidence.append(EvidenceRef(source_type="ast", file=p.split(":")[0] if ":" in p else "unknown", basis=f"Actual usage: {p}"))
            for p in ev["direct_import"]:
                evidence.append(EvidenceRef(source_type="import", file=p.split(":")[0] if ":" in p else "unknown", basis=f"Direct import: {p}"))
            for p in ev["declared_dependency"]:
                evidence.append(EvidenceRef(source_type="manifest", file=p.split(":")[0] if ":" in p else "unknown", basis=f"Declared dependency: {p}"))
            for p in ev["configuration"]:
                evidence.append(EvidenceRef(source_type="config", file=p.split(":")[0] if ":" in p else "unknown", basis=f"Configuration: {p}"))
            for p in ev["runtime_entrypoint"]:
                evidence.append(EvidenceRef(source_type="structure", file=p.split(":")[0] if ":" in p else "unknown", basis=f"Runtime entrypoint: {p}"))
            for p in ev["test_usage"]:
                evidence.append(EvidenceRef(source_type="test", file=p.split(":")[0] if ":" in p else "unknown", basis=f"Test usage: {p}"))
            for p in ev["readme_mention"]:
                evidence.append(EvidenceRef(source_type="readme", file="README", basis="README mention"))
        
            # Normalize framework name
            name = fw
            if fw == "fastapi":
                name = "FastAPI"
            elif fw == "spring-boot":
                name = "Spring Boot"
            elif fw == "spring-web":
                name = "Spring Web"
            elif fw == "spring-mvc":
                name = "Spring MVC"
            elif fw == "gorilla/mux":
                name = "Gorilla Mux"
        
            results.append(FrameworkDetectionResult(
                name=name,
                category=category,
                evidence_kind=evidence_kind,
                status=status,
                evidence=evidence,
                confidence=min(confidence, 99),
                version=None
            ))
        pass
        
        return results
        
    def _classify_repo_type(self, folder_names: set, all_paths: list,
                            manifest_packages: set, readme_content: str,
                            app_frameworks: list, testing_frameworks: list,
                            library_support: list, files: list) -> tuple[str, int]:
        """
        Classify repository type based on evidence.
        Returns (repo_category, confidence).
        """
        signals = defaultdict(int)
        evidence = []
        
        # ── Signal: Entry points (strongest for APPLICATION) ────────────────
        entrypoint_patterns = [
            r"main\.py", r"__main__\.py", r"app\.py", r"server\.py",
            r"index\.js", r"index\.ts", r"main\.js", r"main\.ts",
            r"cmd\/main\.go", r"cmd\/.*\.go", r"main\.go",
            r"Program\.cs", r"Program\.java", r"Main\.java",
            r"main\.rs", r"src\/main\.rs", r"bin\/.*\.rs",
        ]
        _NON_APP_DIRS = {
            "tests", "test", "__tests__", "examples", "example",
            "docs", "doc", "docs_src", "fixtures", "fixture",
            ".github", "benchmarks", "benchmark",
        }
        prod_paths = [
            p for p in all_paths
            if not any(seg in _NON_APP_DIRS for seg in p.lower().replace("\\", "/").split("/")[:-1])
        ]
        
        entrypoint_count = 0
        for pattern in entrypoint_patterns:
            for path in prod_paths:
                if re.search(pattern, path, re.IGNORECASE):
                    entrypoint_count += 1
                    break
        
        if entrypoint_count >= 1:
            signals["APPLICATION"] += entrypoint_count * 3
            evidence.append(EvidenceRef(source_type="structure", basis=f"Entry points detected: {entrypoint_count}"))
        
        # ── Signal: CLI indicators ──────────────────────────────────────────
        cli_files = sum(1 for p in all_paths 
                       if any(cli in p.lower() for cli in CLI_INDICATORS))
        if cli_files:
            signals["CLI"] += cli_files * 2
            evidence.append(EvidenceRef(source_type="structure", basis=f"CLI indicators: {cli_files} files"))
        
        # ── Signal: Library indicators ──────────────────────────────────────
        lib_score = 0
        # Package config files
        for pkg_file in ["pyproject.toml", "setup.py", "setup.cfg", "package.json", "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "*.csproj"]:
            for path in all_paths:
                if path.lower().endswith(pkg_file.replace("*", "")):
                    lib_score += 2
                    break
        
        # Exports/__init__.py for Python libraries
        if any(p.endswith("__init__.py") and not p.startswith("test") for p in all_paths):
            lib_score += 3
        
        # Library exports in JS/TS
        if any("export " in (f[3] or "").lower() for f in files if f[3]):
            lib_score += 2
        
        # Go module
        if "go.mod" in [p.lower() for p in all_paths]:
            lib_score += 3
        
        # Cargo.toml with lib
        if "cargo.toml" in [p.lower() for p in all_paths]:
            lib_score += 2
        
        if lib_score >= 5:
            signals["LIBRARY"] += lib_score
            evidence.append(EvidenceRef(source_type="structure", basis=f"Library indicators score: {lib_score}"))
        
        # ── Signal: Monorepo ────────────────────────────────────────────────
        monorepo_dirs = {"packages", "apps", "libs", "services", "modules"}
        monorepo_hits = monorepo_dirs & folder_names
        multi_pkg_json = sum(1 for p in all_paths if p.endswith("package.json")) > 3
        
        if monorepo_hits and multi_pkg_json:
            signals["MONOREPO"] += len(monorepo_hits) * 3
            evidence.append(EvidenceRef(source_type="structure", basis=f"Monorepo dirs: {monorepo_hits} + {multi_pkg_json} package.json"))
        
        # ── Signal: Service/Infrastructure ──────────────────────────────────
        if any(s in folder_names for s in ["docker", "k8s", "kubernetes", "helm", "terraform"]):
            signals["SERVICE"] += 3
            evidence.append(EvidenceRef(source_type="structure", basis="Service/infra configs detected"))
        
        # ── Signal: Framework/Platform ──────────────────────────────────────
        if app_frameworks:
            signals["FRAMEWORK"] += len(app_frameworks) * 3
            evidence.append(EvidenceRef(source_type="ast", basis=f"Application frameworks: {[f.name for f in app_frameworks]}"))
        
        # ── Signal: SDK/Plugin/Tool ─────────────────────────────────────────
        if any("sdk" in f.name.lower() for f in library_support):
            signals["SDK"] += 3
            evidence.append(EvidenceRef(source_type="structure", basis="SDK patterns detected"))
        
        if any("plugin" in f.name.lower() for f in library_support):
            signals["PLUGIN"] += 2
            evidence.append(EvidenceRef(source_type="structure", basis="Plugin patterns detected"))
        
        # ── Determine best match ────────────────────────────────────────────
        if not signals:
            return "UNKNOWN", 0
        
        best = max(signals, key=signals.get)
        score = signals[best]
        confidence = min(round(score * 5), 95)
        
        # Override: if we have application frameworks but repo looks like library
        if best == "APPLICATION" and signals.get("LIBRARY", 0) > signals.get("APPLICATION", 0):
            best = "LIBRARY"
            confidence = min(round(signals["LIBRARY"] * 5), 95)
        
        return best, confidence

    # =========================================================================
    # DOMAIN MODULES EXTRACTION
    # =========================================================================

    def _extract_domain_modules(self, repository_id: str, files: list, repo_type: str) -> list[dict]:
        """
        Extract business domain modules by looking at:
        1. Route/API path segments (strongest signal)
        2. Service class names
        3. Non-generic top-level directories with meaningful names
        """
        domain_signals: Counter = Counter()

        # Signal 1: Route paths (e.g. /api/bookings → "Bookings")
        route_pattern = re.compile(
            r"""(?:router|app|Blueprint|APIRouter|Router)\s*\.\s*(?:get|post|put|delete|patch|route)\s*\(\s*['"/]([^'"]+)['"]""",
            re.IGNORECASE
        )
        for path, lang, file_kind, content, _, is_gen, is_vendor, _ in files:
            if is_gen or is_vendor or not content:
                continue
            if file_kind not in ("route", "controller", "service", "entrypoint", "source"):
                continue
            for m in route_pattern.finditer(content):
                route_parts = [
                    p for p in m.group(1).split("/")
                    if p and not p.startswith("{") and not p.startswith(":") and len(p) > 2
                ]
                for part in route_parts[:2]:
                    if part.lower() not in {"api", "v1", "v2", "v3", "health", "ping", "docs", "openapi"}:
                        domain_signals[part.title()] += 3  # routes are strong signal

        # Signal 2: Service class names (e.g. BookingService → "Booking")
        class_pattern = re.compile(
            r"class\s+([A-Z][a-zA-Z]+?)(?:Service|Manager|Controller|Handler|Repository|UseCase)\b"
        )
        for path, _, file_kind, content, _, is_gen, is_vendor, _ in files:
            if is_gen or is_vendor or not content:
                continue
            for m in class_pattern.finditer(content):
                name = m.group(1)
                if len(name) >= 3 and name not in {"Base", "Abstract", "Generic", "Default", "Common"}:
                    domain_signals[name] += 2

        # Signal 3: Meaningful folder names (not generic)
        for path, lang, kind, content, line_count, is_gen, is_vend, imports_list in files:
            if is_gen or is_vend:
                continue

            p = PurePosixPath(path or "")
            for part in p.parts[:-1]:
                if part.lower() not in _GENERIC_DIRS and len(part) >= 3 and part[0].islower():
                    # Title-case the folder name as a domain candidate
                    domain_signals[part.replace("-", " ").replace("_", " ").title()] += 1

        # Filter: keep only signals with score > 1, max 10 domains
        candidates = [
            (name, score) for name, score in domain_signals.most_common(20) if score >= 2
        ]

        # Deduplicate near-duplicates (e.g. "Booking" and "Bookings")
        seen: set[str] = set()
        domain_modules = []
        for name, score in candidates:
            name_lower = name.lower().rstrip("s")  # simple singular form
            if name_lower not in seen and len(domain_modules) < 10:
                seen.add(name_lower)
                confidence = min(round(score / 10 * 100), 95)
                domain_modules.append({
                    "name": name,
                    "confidence": confidence,
                    "signal_strength": score,
                })

        return domain_modules

    # =========================================================================
    # ARCHITECTURE PATTERN DETECTION
    # =========================================================================

    def _detect_architecture_pattern(
        self, folder_names: set, all_paths: list, packages: set, repo_type: str
    ) -> dict:
        """Detect architecture pattern from structural signals."""
        signals: dict[str, int] = defaultdict(int)
        evidence: dict[str, list] = defaultdict(list)

        # Monorepo: needs BOTH monorepo-style directories AND multiple package.json files
        # A single `apps/` or `packages/` dir alone is NOT a monorepo signal —
        # many fullstack apps use this structure without being a true monorepo.
        monorepo_dirs = {"packages", "apps", "libs", "services", "modules"}
        hits = monorepo_dirs & folder_names
        multi_pkg_json = sum(1 for p in all_paths if p.endswith("package.json")) > 3
        if hits and multi_pkg_json:
            signals["Monorepo"] += len(hits) * 3
            evidence["Monorepo"].append(f"Monorepo directories: {', '.join(hits)}")
        if multi_pkg_json:
            signals["Monorepo"] += 4
            evidence["Monorepo"].append("Multiple package.json files (monorepo packages)")

        # Fullstack Web Application: frontend + backend frameworks coexist
        _FRONTEND_FW = {"react", "vue", "angular", "svelte", "next", "nuxt", "remix"}
        _BACKEND_FW  = {"express", "fastapi", "flask", "django", "fastify", "nestjs", "spring", "rails", "gin"}
        has_frontend_fw = bool(_FRONTEND_FW & packages)
        has_backend_fw  = bool(_BACKEND_FW  & packages)
        if has_frontend_fw and has_backend_fw:
            signals["Fullstack Web Application"] += 6
            evidence["Fullstack Web Application"].append(
                f"Frontend framework ({(_FRONTEND_FW & packages).pop()}) + "
                f"Backend framework ({(_BACKEND_FW & packages).pop()})"
            )
        if has_frontend_fw and has_backend_fw and hits:
            # Has both frameworks AND a workspace dir — but fewer package.jsons
            signals["Fullstack Web Application"] += 2
            evidence["Fullstack Web Application"].append(f"Workspace dirs: {', '.join(hits)}")

        # Plugin-based: /plugins/ dir or many similar-structured subdirs
        if "plugins" in folder_names or "extensions" in folder_names or "addons" in folder_names:
            signals["Plugin-Based Architecture"] += 5
            evidence["Plugin-Based Architecture"].append("plugins/ or extensions/ directory detected")
        if repo_type == "Developer Portal":
            signals["Plugin-Based Architecture"] += 4
            evidence["Plugin-Based Architecture"].append("Developer portal typically uses plugin architecture")

        # Microservices: /services/ with multiple subdirs, each with their own config
        svc_paths = [p for p in all_paths if "/services/" in p]
        if len(svc_paths) > 20:
            signals["Microservices"] += 4
            evidence["Microservices"].append(f"{len(svc_paths)} files in services/ subdirectory")

        # Agent-oriented: agents + tasks + tools pattern
        agent_dirs = {"agents", "crew", "tools", "memory", "knowledge"}
        agent_hits = agent_dirs & folder_names
        if len(agent_hits) >= 2:
            signals["Agent-Oriented Architecture"] += len(agent_hits) * 2
            evidence["Agent-Oriented Architecture"].append(f"Agent directories: {', '.join(agent_hits)}")
        if repo_type == "AI Agent Framework":
            signals["Agent-Oriented Architecture"] += 4

        # Event-driven: require real event/queue/worker directories or non-library queue stack
        # (never classify a library/framework as event-driven solely due to example/callback mentions)
        event_dirs = {"events", "subscribers", "publishers", "queues", "workers", "consumers", "producers"}
        event_hits = event_dirs & folder_names
        if event_hits:
            signals["Event-Driven Architecture"] += len(event_hits) * 2
            evidence["Event-Driven Architecture"].append(f"Event dirs: {', '.join(sorted(event_hits))}")
        queue_hits = {"celery", "kafka", "rabbitmq", "bull", "bullmq"} & packages
        if queue_hits and repo_type not in ("LIBRARY", "FRAMEWORK", "CLI"):
            signals["Event-Driven Architecture"] += 3
            evidence["Event-Driven Architecture"].append(f"Queue deps: {', '.join(sorted(queue_hits))}")

        # Clean/Layered: domain, application, infrastructure, presentation layers
        clean_dirs = {"domain", "application", "infrastructure", "presentation", "usecases", "use_cases"}
        clean_hits = clean_dirs & folder_names
        if len(clean_hits) >= 2:
            signals["Clean Architecture"] += len(clean_hits) * 2
            evidence["Clean Architecture"].append(f"Clean arch layers: {', '.join(clean_hits)}")
            
        # Domain-Driven Design
        ddd_dirs = {"domain", "aggregates", "value_objects", "bounded_contexts"}
        ddd_hits = ddd_dirs & folder_names
        if len(ddd_hits) >= 2:
            signals["Domain-Driven Design"] += len(ddd_hits) * 3
            evidence["Domain-Driven Design"].append(f"DDD directories: {', '.join(ddd_hits)}")

        is_reusable = repo_type in ("LIBRARY", "FRAMEWORK", "CLI", "SDK", "PLUGIN")

        # Modular Monolith: feature-based modules under /modules/ or /features/
        if ("modules" in folder_names or "features" in folder_names) and not is_reusable:
            signals["Modular Monolith"] += 3
            evidence["Modular Monolith"].append("modules/ or features/ directory detected")

        # Monolith (deployable apps only; never reusable libraries/frameworks/CLIs or test/example fixtures)
        if not is_reusable:
            monolith_files = {"manage.py", "wsgi.py", "asgi.py", "application.properties"}
            non_fixture_paths = [
                p for p in all_paths
                if not any(
                    seg in ("tests", "test", "__tests__", "examples", "example", "docs", "doc", "fixtures", "fixture")
                    for seg in p.lower().replace("\\", "/").split("/")[:-1]
                )
            ]
            monolith_hits = sum(
                1 for p in non_fixture_paths
                if p.split("/")[-1].lower() in monolith_files
            )
            if monolith_hits > 0 and "Microservices" not in signals and "Monorepo" not in signals:
                signals["Monolith"] += 3
                evidence["Monolith"].append("Typical application entrypoints found in production source")
        else:
            label = "CLI Tool" if repo_type == "CLI" else "Library / Framework Core"
            signals[label] += 4
            evidence[label].append(f"Classified as reusable {repo_type.lower()} package rather than a deployed monolith")

        if not signals:
            return {
                "pattern": "Library / Framework Core" if is_reusable else "Layered Architecture",
                "confidence": 35 if is_reusable else 40,
                "evidence": [f"Classified as {repo_type.lower()} from structural evidence" if is_reusable else "Layer detection from directory names"],
            }

        best = max(signals, key=signals.get)
        max_possible = 12
        conf = min(round(signals[best] / max_possible * 100), 95)
        return {
            "pattern": best,
            "confidence": conf,
            "evidence": evidence[best][:3],
        }

    # =========================================================================
    # CIRCULAR DEPENDENCY DETECTION
    # =========================================================================

    def _detect_circular_deps(self, repository_id: str) -> list[dict]:
        """
        Detect circular dependency chains using edge data from DB.
        Uses a simple DFS cycle detector on file-level import graph.
        """
        edges = self.db.execute(
            select(DependencyEdge.source_file_id, DependencyEdge.target_file_id, File.path)
            .join(File, File.id == DependencyEdge.source_file_id)
            .where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type.in_(["import", "AST_IMPORT", "export"]),
            )
            .limit(2000)  # cap for performance
        ).all()

        if not edges:
            return []

        # Build adjacency list
        adj: dict[str, set[str]] = defaultdict(set)
        for src_id, tgt_id, src_path in edges:
            if src_id and tgt_id and src_id != tgt_id:
                adj[str(src_id)].add(str(tgt_id))

        # Get path map
        all_ids = set(adj.keys()) | {tid for tids in adj.values() for tid in tids}
        path_map: dict[str, str] = {}
        if all_ids:
            rows = self.db.execute(
                select(File.id, File.path)
                .where(File.id.in_(list(all_ids)[:500]))
            ).all()
            path_map = {str(fid): (fpath or str(fid)) for fid, fpath in rows}

        # DFS cycle detection (limited — just find first few cycles)
        visited: set[str] = set()
        rec_stack: set[str] = set()
        cycles: list[list[str]] = []
        MAX_CYCLES = 5

        def dfs(node: str, path: list[str]) -> None:
            if len(cycles) >= MAX_CYCLES:
                return
            visited.add(node)
            rec_stack.add(node)
            path.append(node)
            for neighbor in adj.get(node, set()):
                if neighbor not in visited:
                    dfs(neighbor, path)
                elif neighbor in rec_stack:
                    # Found cycle — extract cycle portion
                    cycle_start = path.index(neighbor) if neighbor in path else -1
                    if cycle_start >= 0:
                        cycle = path[cycle_start:]
                        cycles.append(cycle[:4])  # max 4 nodes per cycle shown
            path.pop()
            rec_stack.discard(node)

        for node in list(adj.keys())[:200]:  # limit DFS start points
            if node not in visited and len(cycles) < MAX_CYCLES:
                dfs(node, [])

        result = []
        for cycle in cycles:
            names = [PurePosixPath(path_map.get(n, n)).name for n in cycle]
            result.append({
                "cycle": " → ".join(names) + " → " + names[0],
                "length": len(cycle),
            })
        return result

    # =========================================================================
    # GOD MODULE DETECTION
    # =========================================================================

    def _detect_god_modules(self, repository_id: str, files: list) -> list[dict]:
        """
        Detect god modules: files with very high inbound dependency count AND many lines.
        """
        fan_in = self.db.execute(
            select(DependencyEdge.target_file_id, func.count(DependencyEdge.id).label("cnt"))
            .where(DependencyEdge.repository_id == repository_id)
            .group_by(DependencyEdge.target_file_id)
            .having(func.count(DependencyEdge.id) >= 10)
            .order_by(func.count(DependencyEdge.id).desc())
            .limit(10)
        ).all()

        all_file_ids = [row[0] for row in fan_in if row[0]]
        if not all_file_ids:
            return []

        path_rows = self.db.execute(
            select(File.id, File.path, File.line_count)
            .where(File.id.in_(all_file_ids))
        ).all()
        id_to_info = {str(fid): (fpath, lc or 0) for fid, fpath, lc in path_rows}

        god_modules = []
        for fid, cnt in fan_in:
            info = id_to_info.get(str(fid))
            if not info:
                continue
            fpath, lc = info
            # God module = high fan-in AND large file
            if cnt >= 10 and lc >= 200:
                god_modules.append({
                    "file": fpath,
                    "inbound_deps": cnt,
                    "line_count": lc,
                    "reason": f"Depended on by {cnt} modules with {lc} lines — potential God Module",
                })
        return god_modules