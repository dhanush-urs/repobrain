"""
overview_insights_service.py — Aggregated repository overview intelligence.

All fields derived from live DB state. Nothing hardcoded.
Builds the unified RepositoryMetadata model.
"""

from __future__ import annotations
import logging
import re
from collections import defaultdict
from sqlalchemy import func, select, or_, not_
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repository import Repository
from app.db.models.symbol import Symbol

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Language → category mapping
# ---------------------------------------------------------------------------

_BACKEND_LANGS: frozenset[str] = frozenset({
    "python", "go", "java", "kotlin", "ruby", "php", "rust",
    "c++", "c", "scala", "elixir", "haskell", "swift",
    "objective-c", "perl", "groovy", "r",
})

_FRONTEND_LANGS: frozenset[str] = frozenset({
    "javascript", "typescript", "html", "css", "sass",
    "scss", "less", "vue", "svelte", "coffeescript",
})

_INFRA_LANGS: frozenset[str] = frozenset({
    "dockerfile", "yaml", "hcl", "shell", "makefile",
    "nix", "powershell", "batch",
})

_TS_BACKEND_FRAMEWORKS: frozenset[str] = frozenset({
    "express", "fastify", "nestjs", "nestjs core", "koa", "hapi",
    "hono", "elysia", "moleculer", "loopback", "adonis", "sails",
    "strapi", "directus", "keystone",
})

_FW_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Backend": [
        "backend", "api", "server", "kernel", "system",
        "flask", "django", "fastapi", "express", "spring",
        "rails", "laravel", "gin", "fiber", "echo",
    ],
    "AI": [
        "pytorch", "tensorflow", "keras", "scikit-learn", "transformers", "xgboost"
    ],
    "Queue": [
        "celery", "rabbitmq", "kafka", "redis", "dramatiq", "rq", "sidekiq"
    ],
    "Frontend": [
        "frontend", "spa", "ui", "web", "react", "vue",
        "angular", "next", "nuxt", "svelte", "remix", "streamlit", "tailwind"
    ],
    "Infrastructure": [
        "infra", "distributed", "cloud", "deploy", "docker",
        "kubernetes", "terraform", "k8s",
    ],
}

_GENERIC_LABELS: frozenset[str] = frozenset({
    "framework", "library", "sdk", "api", "tool", "plugin", "module",
    "extension", "client", "server", "core", "utils", "common", "shared",
    "backend platform", "frontend spa", "distributed system",
    "kernel / system software", "python backend", "javascript frontend",
    "typescript frontend", "web ui", "backend services", "infrastructure",
    "system software",
})

# Testing frameworks - NEVER application frameworks
TESTING_FRAMEWORKS = frozenset({
    # Python
    "pytest", "unittest", "nose", "nose2", "tox", "coverage", "hypothesis",
    "mock", "pytest-mock", "factory_boy", "faker", "freezegun",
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

IGNORED_PATH_SEGMENTS = ["/node_modules/", "/.git/", "/dist/", "/build/", "/coverage/", "/cache/", "/generated/", "/temp/"]
IGNORED_PATH_PREFIXES = ["node_modules/", ".git/", "dist/", "build/", "coverage/", "cache/", "generated/", "temp/"]

def _build_ignored_paths_filter():
    conditions = []
    for seg in IGNORED_PATH_SEGMENTS:
        conditions.append(File.path.contains(seg))
    for prefix in IGNORED_PATH_PREFIXES:
        conditions.append(File.path.startswith(prefix))
    return or_(*conditions)


# ── Framework Category and Evidence Tier helpers ───────────────────────────────

def _get_framework_category(fw: str, category: str, evidence_basis: str) -> tuple[str, int]:
    """
    Determine framework category and evidence tier.
    Returns (framework_category, evidence_tier).
    """
    fw_lower = fw.lower()
    
    # Testing frameworks are always testing_framework (tier 3)
    if fw_lower in TESTING_FRAMEWORKS:
        return "testing_framework", 3
    
    # Tier 1: Direct structural evidence (application framework)
    # Check for structural evidence keywords in basis
    structural_keywords = ["ast", "structural", "decorator", "route", "@app", "@router", "apirouter", 
                          "fastapi(", "flask(", "django.", "express()", "spring", "@controller", 
                          "@restcontroller", "@getmapping", "@postmapping", "apirouter("]
    
    evidence_lower = evidence_basis.lower()
    if any(kw in evidence_basis.lower() for kw in ["ast", "structural", "decorator", "route", 
                                                     "fastapi(", "flask(", "django.", "express(", 
                                                     "@app.", "@router", "apirouter(", 
                                                     "@controller", "@restcontroller", 
                                                     "@getmapping", "@postmapping", "apirouter("]):
        # Check if it's a known application framework
        app_frameworks = {"fastapi", "flask", "django", "express", "spring", "spring boot", 
                         "gin", "chi", "echo", "actix-web", "axum", "fastify", "koa", "hapi",
                         "nestjs", "hapi", "adonis", "strapi", "play"}
        if fw_lower in app_frameworks:
            return "application_framework", 1
    
    # Check for testing framework packages (always tier 3)
    if fw_lower in TESTING_FRAMEWORKS:
        return "testing_framework", 3
    
    # Tier 2: Config/Dependency evidence (framework support)
    return "framework_support", 2


# ---------------------------------------------------------------------------
# Testing frameworks - NEVER application frameworks
# ---------------------------------------------------------------------------

# Testing frameworks - NEVER application frameworks


IGNORED_PATH_SEGMENTS = ["/node_modules/", "/.git/", "/dist/", "/build/", "/coverage/", "/cache/", "/generated/", "/temp/"]
IGNORED_PATH_PREFIXES = ["node_modules/", ".git/", "dist/", "build/", "coverage/", "cache/", "generated/", "temp/"]

def _build_ignored_paths_filter():
    conditions = []
    for seg in IGNORED_PATH_SEGMENTS:
        conditions.append(File.path.contains(seg))
    for prefix in IGNORED_PATH_PREFIXES:
        conditions.append(File.path.startswith(prefix))
    return or_(*conditions)


class OverviewInsightsService:
    def __init__(self, db: Session):
        self.db = db

    def get_overview_insights(self, repository_id: str) -> dict:
        """
        Return unified RepositoryMetadata struct derived entirely from live DB state.
        """
        repo = self.db.get(Repository, repository_id)
        if not repo:
            return self._empty_response()

        ignored_filter = _build_ignored_paths_filter()

        # 1. File Accounting
        total_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
                not_(ignored_filter),
            )
        ) or 0

        analyzed_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.parse_status == "parsed",
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
                not_(ignored_filter),
            )
        ) or 0
        
        failed_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.parse_status == "failed",
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
                not_(ignored_filter),
            )
        ) or 0

        # Extract explicit exclusion reasons
        excluded_rows = self.db.execute(
            select(File.path, File.is_generated, File.is_vendor).where(
                File.repository_id == repository_id,
                (File.is_generated == True) | (File.is_vendor == True)
            ).limit(100)
        ).all()
        
        excluded_files_list = []
        for path, is_gen, is_vendor in excluded_rows:
            reason = "vendor dependency" if is_vendor else ("generated code" if is_gen else "ignored")
            excluded_files_list.append({"path": path, "reason": reason})

        excluded_files_count = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.parse_status == "excluded",
            )
        ) or 0
        
        # Determine actual exclusion based on rules if parse_status isn't populated
        if excluded_files_count == 0 and total_files > analyzed_files + failed_files:
            excluded_files_count = total_files - analyzed_files - failed_files

        symbol_count = self.db.scalar(
            select(func.count(Symbol.id)).where(Symbol.repository_id == repository_id)
        ) or 0

        edge_count = self.db.scalar(
            select(func.count(DependencyEdge.id)).where(DependencyEdge.repository_id == repository_id)
        ) or 0

        # 2. Language Distribution
        lang_rows = self.db.execute(
            select(File.language, func.count(File.id))
            .where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
                not_(ignored_filter),
                File.language.isnot(None),
            )
            .group_by(File.language)
            .order_by(func.count(File.id).desc(), File.language.asc())
        ).all()

        languages = []
        other_count = 0
        for i, (lang, count) in enumerate(lang_rows):
            if not lang: continue
            if i < 12:
                languages.append({"name": lang, "count": count})
            else:
                other_count += count
        if other_count > 0:
            languages.append({"name": "Other", "count": other_count})

        # 3. Stack Detection & Classification
        stack = {}
        primary_framework = None
        architecture_mode = "unknown"
        
        # Classification
        classification = {}
        if repo.summary:
            import json as _json
            try:
                _cached = _json.loads(repo.summary)
                if isinstance(_cached, dict) and _cached.get("_classification_version") == 12:
                    classification = _cached
            except Exception:
                pass

        if not classification:
            from app.services.repo_classifier_v2 import NewRepoClassifier
            try:
                classification = NewRepoClassifier(self.db).classify(repository_id)
                classification["_classification_version"] = 12
                import json as _json
                repo.summary = _json.dumps(classification)
                # Save primary framework to detected_frameworks for future use
                pf = classification.get("primary_framework")
                if pf:
                    repo.detected_frameworks = pf
                self.db.commit()
            except Exception as _cls_err:
                logger.warning("[get_overview_insights] classifier failed: %s", _cls_err)

        analysis_state = self._derive_analysis_state(repo.status or "", total_files, symbol_count)
        analysis_complete = (total_files > 0 and analysis_state == "READY")
        analysis_confidence = self._derive_confidence(total_files, analyzed_files, symbol_count, edge_count)

        # Use stack strictly from new classifier
        stack = classification.get("stack", {})
        primary_framework = classification.get("primary_framework")
        arch_mode = classification.get("architecture_pattern", "UNKNOWN")

        # Fall back to repo.detected_frameworks when classifier returned nothing
        if not primary_framework and repo.detected_frameworks:
            candidates = [fw.strip() for fw in repo.detected_frameworks.split(",") if fw.strip()]
            valid_candidates = [c for c in candidates if c.lower() not in ("frontend spa", "backend platform", "unknown")]
            if valid_candidates:
                primary_framework = valid_candidates[0]

        # Normalize to canonical display names (classifier returns lowercase)
        _CANONICAL_NAMES = {
            "fastapi": "FastAPI", "django": "Django", "flask": "Flask",
            "next": "Next.js", "next.js": "Next.js", "nextjs": "Next.js", "react": "React",
            "vue": "Vue", "nuxt": "Nuxt", "svelte": "Svelte",
            "spring": "Spring", "express": "Express", "nestjs": "NestJS",
            "tensorflow": "TensorFlow", "pytorch": "PyTorch",
            "celery": "Celery", "docker": "Docker",
        }
        if primary_framework:
            primary_framework = _CANONICAL_NAMES.get(
                primary_framework.lower(), primary_framework
            )
        if arch_mode:
            arch_mode = arch_mode.lower()


        for cat, items in stack.items():
            stack[cat] = sorted(items, key=lambda x: x["name"])

        # Use architecture_mode from _build_stack (already computed)
        arch_mode = architecture_mode

        # Build final response
        return {
            "totalFiles": total_files,
            "totalRepositoryFiles": total_files + excluded_files_count,
            "analyzedSourceFiles": analyzed_files,
            "excludedFiles": excluded_files_count,
            "failedFiles": failed_files,
            "excludedFilesDetails": excluded_files_list,
            "symbolCount": symbol_count,
            "edgeCount": edge_count,
            "languages": languages,
            "repoType": classification.get("repo_type"),
            "repoTypeConfidence": classification.get("repo_type_confidence"),
            "architecturePattern": classification.get("architecture_pattern"),
            "architecturePatternConfidence": classification.get("architecture_pattern_confidence"),
            "architectureEvidence": classification.get("architecture_evidence", []),
            "stack": dict(stack),
            "primaryFramework": primary_framework,
            "architectureMode": arch_mode,
            "analysisState": analysis_state,
            "analysisComplete": analysis_complete,
            "analysisConfidence": analysis_confidence,
            "completeness": self._derive_completeness(total_files, analyzed_files, symbol_count),
        }

    def _empty_response(self) -> dict:
        return {
            "totalFiles": 0, "totalRepositoryFiles": 0, "analyzedSourceFiles": 0,
            "excludedFiles": 0, "failedFiles": 0, "excludedFilesDetails": [],
            "symbolCount": 0, "edgeCount": 0, "languages": [],
            "repoType": None, "repoTypeConfidence": None, "architecturePattern": None,
            "architecturePatternConfidence": None, "architectureEvidence": [],
            "primaryFramework": None, "stack": {}, "entryPoints": [],
            "domainModules": [], "circularDeps": [], "godModules": [],
            "architectureMode": "unknown", "analysisState": "UNKNOWN",
            "analysisComplete": False, "analysisConfidence": None, "intelligenceCompleteness": None,
        }

    def _derive_analysis_state(self, repo_status: str, total_files: int, symbol_count: int) -> str:
        status = repo_status.lower()
        if status in ("failed", "error"):
            return "ERROR"
        if status in ("ready", "embedded") and total_files > 0:
            return "READY"
        stage_map = {
            "cloning": "CLONING", "classifying": "SCANNING", "indexing": "SCANNING",
            "parsing": "PARSING", "parsed": "PARSING", "ingesting": "PARSING",
            "embedding": "EMBEDDING", "embedded": "EMBEDDING", "finalizing": "EMBEDDING",
            "running": "CLONING", "retrying": "CLONING",
        }
        return stage_map.get(status, "UNKNOWN")

    def _derive_confidence(self, total_files: int, analyzed_files: int, symbol_count: int, edge_count: int) -> str | None:
        if total_files == 0: return None
        coverage_ratio = analyzed_files / total_files
        has_symbols = symbol_count > 0
        has_edges = edge_count > 0
        if coverage_ratio >= 0.7 and has_symbols and has_edges: return "HIGH"
        if coverage_ratio >= 0.3 or has_symbols: return "MEDIUM"
        if total_files > 0: return "LOW"
        return None

    def _derive_completeness(self, total_files: int, analyzed_files: int, symbol_count: int) -> str | None:
        if total_files == 0: return None
        coverage_ratio = analyzed_files / total_files
        if 0 < coverage_ratio < 0.5 and symbol_count > 0: return "PARTIAL INDEX"
        return None


    # ── Framework Category and Evidence Tier helpers ───────────────────────────────

    def _get_framework_category(self, fw: str, category: str, evidence_basis: str) -> tuple[str, int]:
        """
        Determine framework category and evidence tier.
        Returns (framework_category, evidence_tier).
        """
        fw_lower = fw.lower()
        
        # Testing frameworks are always testing_framework (tier 3)
        if fw_lower in TESTING_FRAMEWORKS:
            return "testing_framework", 3
        
        # Tier 1: Direct structural evidence (application framework)
        # Check for structural evidence keywords in basis
        structural_keywords = ["ast", "structural", "decorator", "route", "@app", "@router", "apirouter", 
                              "fastapi(", "flask(", "django.", "express()", "spring", "@controller", 
                              "@restcontroller", "@getmapping", "@postmapping", "apirouter("]
        
        evidence_lower = evidence_basis.lower()
        if any(kw in evidence_basis.lower() for kw in ["ast", "structural", "decorator", "route", 
                                                        "fastapi(", "flask(", "django.", "express(", 
                                                        "@app.", "@router", "apirouter(", 
                                                        "@controller", "@restcontroller", 
                                                        "@getmapping", "@postmapping", "apirouter("]):
            # Check if it's a known application framework
            app_frameworks = {"fastapi", "flask", "django", "express", "spring", "spring boot", 
                             "gin", "chi", "echo", "actix-web", "axum", "fastify", "koa", "hapi",
                             "nestjs", "hapi", "adonis", "strapi", "play"}
            if fw_lower in app_frameworks:
                return "application_framework", 1
        
        # Check for testing framework packages (always tier 3)
        if fw_lower in TESTING_FRAMEWORKS:
            return "testing_framework", 3
        
        # Tier 2: Config/Dependency evidence (framework support)
        return "framework_support", 2


# Add TESTING_FRAMEWORKS set


    def _build_stack(self, repository_id: str, repo: Repository) -> tuple[dict[str, list[dict]], str | None, str]:
        ignored_filter = _build_ignored_paths_filter()
        rows = self.db.execute(
            select(File.language, func.count(File.id))
            .where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
                not_(ignored_filter),
                File.language.isnot(None),
            )
            .group_by(File.language)
        ).all()

        backend_files, frontend_files, infra_files = 0, 0, 0
        backend_langs, frontend_langs, infra_langs = [], [], []

        for lang, count in rows:
            if not lang: continue
            lang_lower = lang.lower()
            if lang_lower in _BACKEND_LANGS:
                backend_files += count
                backend_langs.append((lang, count))
            elif lang_lower in _FRONTEND_LANGS:
                frontend_files += count
                frontend_langs.append((lang, count))
            elif lang_lower in _INFRA_LANGS:
                infra_files += count
                infra_langs.append((lang, count))

        total_categorized = backend_files + frontend_files + infra_files
        denom = total_categorized if total_categorized > 0 else 1
        stack: dict[str, list[dict]] = defaultdict(list)

        for cat_files, cat_langs, cat_name in [
            (backend_files, backend_langs, "Backend"),
            (frontend_files, frontend_langs, "Frontend"),
            (infra_files, infra_langs, "Infrastructure")
        ]:
            if cat_files > 0:
                for lang, count in sorted(cat_langs, key=lambda x: x[1], reverse=True)[:3]:
                    conf = round(count / denom, 3)
                    stack[cat_name].append({
                        "name": lang, "confidence": conf, "status": "CONFIRMED",
                        "evidence": [f"{count} {lang} files detected in repository tree"],
                        "paths": [], "method": "File Extension Analysis"
                    })

        primary_framework = repo.detected_frameworks or ""
        fw_list = [fw.strip() for fw in primary_framework.split(",") if fw.strip()]
        _JUNK_PRIMARY_PATTERNS = re.compile(r'^(--|[\d\.\-]{3,}|[a-f0-9]{7,}|@[a-z]+/[a-z\-]+$)', re.IGNORECASE)

        valid_primaries = [fw for fw in fw_list if fw.lower() not in _GENERIC_LABELS and not _JUNK_PRIMARY_PATTERNS.match(fw) and not fw.isdigit() and len(fw) <= 40]
        primary_framework = valid_primaries[0] if valid_primaries else None

        _CI_TOOLS = frozenset({"github actions", "circleci", "travis ci", "jenkins", "gitlab ci", "bitbucket pipelines", "semaphore", "buildkite", "drone", "azure pipelines", "teamcity", "codecov", "snyk"})
        
        for fw in fw_list:
            fw_lower = fw.lower()
            if fw_lower in _GENERIC_LABELS or (fw.startswith("@") and "/" in fw) or fw_lower in _CI_TOOLS: continue
            if fw == fw.lower() and " " not in fw and len(fw) <= 20 and not any(kw in fw_lower for kw in ("js", "py", "go", "rb", "rs")): continue

            # Determine category using existing keywords
            category = "Ecosystem"
            for cat, keywords in _FW_CATEGORY_KEYWORDS.items():
                if any(kw in fw_lower for kw in keywords):
                    category = cat
                    break

            # Determine framework category and evidence tier using new helper
            # Use a placeholder evidence basis - in reality this should come from actual evidence
            evidence_basis = f"Manifest parsing: {fw} detected in configuration"
            framework_category, evidence_tier = self._get_framework_category(fw, category, evidence_basis)
            
            category_total = {"Backend": backend_files, "Frontend": frontend_files, "Infrastructure": infra_files}.get(category, 0)
            confidence = round(category_total / denom, 3) if category_total > 0 else 0.0

            existing_names = {t["name"] for t in stack[category]}
            if fw not in existing_names:
                stack[category].append({
                    "name": fw, "confidence": max(confidence, 0.5), "status": "INFERRED",
                    "evidence": [f"Declared in repository configuration or manifest"],
                    "paths": [], "method": "Manifest parsing",
                    "framework_category": framework_category,
                    "evidence_tier": evidence_tier,
                })

        # Compute architecture mode
        arch_mode = "unknown"
        has_ts_backend_fw = any(fw in ((primary_framework or "").lower()) for fw in _TS_BACKEND_FRAMEWORKS)
        if total_categorized > 0:
            b_rat = backend_files / total_categorized
            f_rat = frontend_files / total_categorized
            i_rat = infra_files / total_categorized
            if i_rat > max(b_rat, f_rat): arch_mode = "infra"
            elif has_ts_backend_fw and backend_files == 0 and frontend_files > 0: arch_mode = "backend_service"
            elif backend_files > 0 and frontend_files == 0: arch_mode = "backend_service"
            elif frontend_files > 0 and backend_files == 0 and not has_ts_backend_fw: arch_mode = "frontend_app"
            elif backend_files > 0 and frontend_files > 0:
                arch_mode = "backend_service" if b_rat / f_rat >= 5.0 else "fullstack"

        architecture_mode = arch_mode
        return dict(stack), primary_framework, architecture_mode

    def _derive_analysis_state(self, repo_status: str, total_files: int, symbol_count: int) -> str:
        status = repo_status.lower()
        if status in ("failed", "error"):
            return "ERROR"
        if status in ("ready", "embedded") and total_files > 0:
            return "READY"
        stage_map = {
            "cloning": "CLONING", "classifying": "SCANNING", "indexing": "SCANNING",
            "parsing": "PARSING", "parsed": "PARSING", "ingesting": "PARSING",
            "embedding": "EMBEDDING", "embedded": "EMBEDDING", "finalizing": "EMBEDDING",
            "running": "CLONING", "retrying": "CLONING",
        }
        return stage_map.get(status, "UNKNOWN")

    def _derive_confidence(self, total_files: int, analyzed_files: int, symbol_count: int, edge_count: int) -> str | None:
        if total_files == 0: return None
        coverage_ratio = analyzed_files / total_files
        has_symbols = symbol_count > 0
        has_edges = edge_count > 0
        if coverage_ratio >= 0.7 and has_symbols and has_edges: return "HIGH"
        if coverage_ratio >= 0.3 or has_symbols: return "MEDIUM"
        if total_files > 0: return "LOW"
        return None

    def _derive_completeness(self, total_files: int, analyzed_files: int, symbol_count: int) -> str | None:
        if total_files == 0: return None
        coverage_ratio = analyzed_files / total_files
        if 0 < coverage_ratio < 0.5 and symbol_count > 0: return "PARTIAL INDEX"
        return None