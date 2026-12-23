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
        # Invalidate cached classification when version changes
                if isinstance(_cached, dict) and _cached.get("_classification_version") == 16:
                    classification = _cached
            except Exception:
                pass

        if not classification:
            from app.services.repo_classifier_v2 import NewRepoClassifier
            try:
                classification = NewRepoClassifier(self.db).classify(repository_id)
                classification["_classification_version"] = 16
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

        # Use architecture_mode from classifier (fallback to _build_stack only if missing)
        if not arch_mode or arch_mode == "unknown":
            arch_mode = architecture_mode

        # Derive concise, source-grounded summary, stack, dependencies, & metrics
        # from CanonicalIntelligenceService so all 10 pages agree on the same snapshot facts.
        readme_summary = self._extract_readme_summary(repository_id)
        dependency_breakdown = self._extract_dependency_breakdown(repository_id)

        ci = None
        try:
            from app.services.canonical_intelligence import build_canonical_intelligence
            ci = build_canonical_intelligence(self.db, repository_id)
        except Exception as _ci_err:
            logger.warning("[get_overview_insights] canonical intelligence failed: %s", _ci_err)

        if ci:
            cl = ci["classification"]
            cm = ci["metrics"]
            ci_deps = ci["dependencies"]
            # Use canonical recursive manifest dependencies (fixes nested backend/ & frontend/ manifests)
            if any(ci_deps.get(k) for k in ("direct", "optional", "dev", "build", "testing_frameworks")):
                dependency_breakdown = ci_deps
            # Use canonical repo classification & true primary framework (never validation lib over web framework)
            repo_type = cl.get("repository_type") or classification.get("repo_type")
            repo_type_conf = cl.get("confidence") or classification.get("repo_type_confidence")
            arch_pattern = cl.get("architecture_pattern") or classification.get("architecture_pattern")
            arch_pattern_conf = cl.get("confidence") or classification.get("architecture_pattern_confidence")
            arch_ev = cl.get("evidence") or classification.get("architecture_evidence", [])
            primary_framework = cl.get("primary_framework") or primary_framework
            arch_mode = (arch_pattern or arch_mode or "unknown").lower()
            if cl.get("purpose") and (not readme_summary or "cp .env" in readme_summary.lower()):
                readme_summary = cl["purpose"]

            # Build strictly categorized stack map from canonical evidence
            _CAT_LABELS = {
                "frontend_framework": "Frontend Framework",
                "backend_framework": "Backend Framework",
                "ui_library": "UI Library",
                "validation_library": "Validation Library",
                "workflow_orchestration": "Workflow Orchestration",
                "database_engine": "Database Engine",
                "orm": "ORM",
                "cache": "Cache (Configured/Active)",
                "message_broker": "Message Broker",
                "ai_provider": "AI / LLM Provider",
                "external_service": "External Service",
                "testing_framework": "Testing Framework",
                "build_tool": "Build Tool",
                "dev_tool": "Dev Tool",
            }
            canonical_stack: dict[str, list[dict]] = {}
            for t in ci.get("technologies", []):
                # Do not present CONFIGURED_DEFAULT (unused URL string) as an installed active framework
                if t["usage_status"] == "CONFIGURED_DEFAULT":
                    continue
                lbl = _CAT_LABELS.get(t["category"], t["category"].replace("_", " ").title())
                ev_strs = [f"{e['file']}:{e.get('line', 1)}" for e in (t.get("evidence") or [])[:3]]
                canonical_stack.setdefault(lbl, []).append({
                    "name": t["name"],
                    "status": t["verification_status"],
                    "usage_status": t["usage_status"],
                    "category": t["category"],
                    "confidence": 1.0 if t["verification_status"] == "STATIC_VERIFIED" else 0.5,
                    "evidence": ev_strs,
                    "method": "canonical_evidence",
                })
            if canonical_stack:
                stack = canonical_stack

            # Sync repository.detected_frameworks if stale (e.g. pydantic -> FastAPI)
            if primary_framework and repo.detected_frameworks != primary_framework:
                repo.detected_frameworks = primary_framework
                try:
                    self.db.commit()
                except Exception:
                    self.db.rollback()

            # Use canonical programming languages (excl. Markdown/SVG) + expose nonCodeBreakdown
            if cm.get("programming_languages"):
                languages = [{"name": l["name"], "count": l["count"], "percentage": l["percentage"]} for l in cm["programming_languages"]]

            return {
                "totalFiles": cm["discovered_files"],
                "totalRepositoryFiles": cm["discovered_files"],
                "analyzedSourceFiles": cm["source_files"],
                "excludedFiles": cm["excluded_files"],
                "failedFiles": cm["failed_files"],
                "excludedFilesDetails": excluded_files_list,
                "symbolCount": cm["symbols"],
                "edgeCount": cm["graph_edges"],
                "embeddedChunks": cm["embedded_chunks"],
                "testFiles": cm["test_files"],
                "docFiles": cm["doc_files"],
                "dataFiles": cm["data_files"],
                "logFiles": cm["log_files"],
                "debugFiles": cm["debug_files"],
                "languages": languages,
                "nonCodeBreakdown": cm.get("non_code_breakdown", {}),
                "summary": readme_summary,
                "purpose": readme_summary,
                "dependencies": dependency_breakdown,
                "repoType": repo_type,
                "repoTypeConfidence": repo_type_conf,
                "architecturePattern": arch_pattern,
                "architecturePatternConfidence": arch_pattern_conf,
                "architectureEvidence": arch_ev,
                "stack": dict(stack),
                "primaryFramework": primary_framework,
                "architectureMode": arch_mode,
                "analysisState": analysis_state,
                "analysisComplete": analysis_complete,
                "analysisConfidence": analysis_confidence,
                "completeness": self._derive_completeness(total_files, analyzed_files, symbol_count),
                "schemaVersion": ci["schema_version"],
                "commitSha": ci["commit_sha"],
                "snapshotId": ci["snapshot_id"],
                "limitations": ci.get("limitations", []),
                "routesSummary": ci["routes"]["counts"],
            }

        # Build final response (fallback when canonical intelligence unavailable)
        return {
            "totalFiles": total_files,
            "totalRepositoryFiles": total_files + (len(excluded_rows) if excluded_rows else 0),
            "analyzedSourceFiles": analyzed_files,
            "excludedFiles": excluded_files_count,
            "failedFiles": failed_files,
            "excludedFilesDetails": excluded_files_list,
            "symbolCount": symbol_count,
            "edgeCount": edge_count,
            "languages": languages,
            "summary": readme_summary,
            "purpose": readme_summary,
            "dependencies": dependency_breakdown,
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

    def _extract_readme_summary(self, repo_id: str) -> str:
        """Build a concise, source-grounded repository summary from README, manifests, and core symbols."""
        import json as _json
        import re as _re
        import xml.etree.ElementTree as ET

        parts: list[str] = []

        # 1. Root README prose (cleaned of HTML comments/tags, badges, and reference links)
        try:
            rm = self.db.execute(
                select(File.path, File.content)
                .where(File.repository_id == repo_id, File.path.ilike("readme%"))
                .limit(20)
            ).all()
            root_rms = [row for row in rm if "/" not in (row[0] or "") and row[1]]
            def _readme_rank(row):
                p = (row[0] or "").lower()
                if p == "readme.md":
                    return (0, p)
                if p in ("readme.rst", "readme.txt", "readme"):
                    return (1, p)
                # Penalize localized README variants like README_ZH.md / README.zh-CN.md
                if _re.match(r"^readme[._-][a-z]{2}(?:[_-][a-z]{2,4})?(?:\.(md|rst|txt))?$", p):
                    return (3, p)
                return (2, p)
            root_rms.sort(key=_readme_rank)
            if root_rms and root_rms[0][1]:
                text = root_rms[0][1]
                text = _re.sub(r"<!--.*?-->", " ", text, flags=_re.DOTALL)
                text = _re.sub(r"<[^>]+>", " ", text)
                lines = []
                for raw_line in text.splitlines():
                    line = raw_line.strip()
                    if not line or line.startswith(("#", "!", "[![", "---", "===", "```", ">", "* ", "- ", "const ", "let ", "var ", "import ", "from ", "def ", "class ", "func ", "package ")):
                        continue
                    if line.startswith("[") and "](" in line and len(line) < 40:
                        continue
                    if "code of conduct" in line.lower() or "contributing to " in line.lower():
                        continue
                    cleaned = _re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
                    cleaned = _re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", cleaned)
                    cleaned = cleaned.replace("**", "").replace("__", "").strip()
                    cleaned = _re.sub(r"\s+", " ", cleaned).strip()
                    if len(cleaned) >= 25:
                        lines.append(cleaned)
                    if len(" ".join(lines)) >= 260:
                        break
                joined = " ".join(lines).strip()
                if len(joined) > 300:
                    cut = joined[:300].rfind(". ")
                    joined = joined[:cut + 1] if cut >= 100 else joined[:300].rsplit(" ", 1)[0]
                readme_prose = joined.strip()
                if readme_prose:
                    parts.append(readme_prose)
        except Exception:
            pass

        # 2. Manifest description & key classifiers (only when present in root manifests)
        manifest_desc = ""
        try:
            mrows = self.db.execute(
                select(File.path, File.content).where(
                    File.repository_id == repo_id,
                    File.path.in_(["pyproject.toml", "package.json", "pom.xml"]),
                )
            ).all()
            for mpath, mcontent in mrows:
                if not mcontent:
                    continue
                if mpath == "pyproject.toml":
                    import tomllib
                    data = tomllib.loads(mcontent)
                    proj = data.get("project") or {}
                    d = str(proj.get("description") or "").strip()
                    if d:
                        manifest_desc = d
                    topics = []
                    for c in (proj.get("classifiers") or []):
                        cs = str(c)
                        if cs.startswith("Topic ::"):
                            leaf = cs.split("::")[-1].strip()
                            if leaf and leaf not in topics and len(leaf) <= 32:
                                topics.append(leaf)
                    if topics and not manifest_desc:
                        manifest_desc = "Topics: " + ", ".join(topics[:4]) + "."
                    elif topics:
                        manifest_desc = f"{manifest_desc.rstrip('.')} (topics: {', '.join(topics[:4])})."
                    break
                elif mpath == "package.json":
                    data = _json.loads(mcontent)
                    d = str(data.get("description") or "").strip()
                    if d:
                        manifest_desc = d
                        break
                elif mpath == "pom.xml":
                    root = ET.fromstring(mcontent)
                    ns = {"m": "http://maven.apache.org/POM/4.0.0"} if root.tag.startswith("{") else {}
                    d = (root.findtext("m:description" if ns else "description", "", ns) or "").strip()
                    if d:
                        manifest_desc = _re.sub(r"\s+", " ", d)
                        break
        except Exception:
            pass

        if manifest_desc and manifest_desc.lower()[:40] not in " ".join(parts).lower():
            parts.append(manifest_desc[:200])

        # 3. Core indexed source symbols/capabilities (excluding tests, docs, examples, vendor)
        try:
            _skip_dirs = {"test", "tests", "__tests__", "doc", "docs", "docs_src", "example", "examples", "fixture", "fixtures", "bench", "benchmarks"}
            sym_rows = self.db.execute(
                select(Symbol.name, Symbol.symbol_type, File.path)
                .join(File, File.id == Symbol.file_id)
                .where(
                    Symbol.repository_id == repo_id,
                    File.is_test.is_(False),
                    File.is_vendor.is_(False),
                    File.is_generated.is_(False),
                    Symbol.symbol_type.in_(["class", "interface", "struct", "method", "function"]),
                )
                .limit(600)
            ).all()
            core_classes: list[str] = []
            seen_c: set[str] = set()
            signal_tokens: set[str] = set()
            _capability_vocab = (
                ("route", "routing"),
                ("request", "request handling"),
                ("response", "response generation"),
                ("requestcontext", "request context"),
                ("appcontext", "application context"),
                ("context", "context management"),
                ("middleware", "middleware"),
                ("cli", "CLI commands"),
                ("command", "command execution"),
                ("session", "sessions"),
                ("blueprint", "modular blueprints"),
                ("schema", "schema validation"),
                ("parse", "parsing"),
                ("serialize", "serialization"),
                ("adapter", "adapters"),
            )
            for sname, stype, fpath in sym_rows:
                if not sname or not fpath or sname.startswith("_"):
                    continue
                fparts = {p.lower() for p in fpath.replace("\\", "/").split("/")[:-1]}
                if fparts & _skip_dirs:
                    continue
                sl = sname.lower()
                for tok, label in _capability_vocab:
                    if tok in sl:
                        signal_tokens.add(label)
                if stype in ("class", "interface", "struct") and sname not in seen_c and len(core_classes) < 8:
                    # Prefer concise public types in shallow source paths
                    if "/" in fpath and len(sname) <= 28:
                        seen_c.add(sname)
                        core_classes.append(sname)
            if not core_classes:
                for sname, stype, fpath in sym_rows:
                    if not sname or not fpath or sname.startswith("_"):
                        continue
                    fparts = {p.lower() for p in fpath.replace("\\", "/").split("/")[:-1]}
                    if fparts & _skip_dirs:
                        continue
                    if stype in ("class", "interface", "struct") and sname not in seen_c and len(core_classes) < 6:
                        seen_c.add(sname)
                        core_classes.append(sname)

            # Collapse generic "context management" when more specific request/application context exist
            if "request context" in signal_tokens or "application context" in signal_tokens:
                signal_tokens.discard("context management")
            ordered_caps = [label for _, label in _capability_vocab if label in signal_tokens][:6]
            if core_classes or ordered_caps:
                evidence_bits = []
                if ordered_caps:
                    evidence_bits.append("Source symbols cover " + ", ".join(ordered_caps))
                if core_classes:
                    evidence_bits.append("core types include " + ", ".join(core_classes[:6]))
                parts.append("; ".join(evidence_bits) + ".")
        except Exception:
            pass

        return " ".join(parts)[:700].strip()

    def _extract_dependency_breakdown(self, repository_id: str) -> dict:
        """Parse direct (runtime), optional, dev, build, and testing dependencies strictly from root manifests.
        Uses safe static parsing only (never executes setup.py or build scripts).
        """
        import ast as _ast
        import configparser as _configparser
        import json as _json
        import re as _re
        import xml.etree.ElementTree as ET

        direct: list[str] = []
        optional: list[str] = []
        dev: list[str] = []
        build: list[str] = []
        testing: list[str] = []
        _TEST_PKGS = {
            "pytest", "pytest-cov", "pytest-mock", "pytest-asyncio", "unittest", "hypothesis", "tox",
            "mocha", "jest", "vitest", "cypress", "playwright", "supertest", "chai", "karma",
            "junit", "junit-jupiter", "junit-jupiter-api", "testng", "mockito", "assertj", "truth",
            "testify", "ginkgo", "gomock",
        }
        _BUILD_PKGS = {"setuptools", "wheel", "hatchling", "flit-core", "poetry-core", "cython", "webpack", "esbuild", "rollup", "vite", "tsc", "typescript"}

        def _classify_pkg(raw_name: str, bucket_default: str = "direct") -> None:
            pkg = _re.split(r"[>=<!;\[\s]", str(raw_name).strip())[0].strip()
            if not pkg:
                return
            pl = pkg.lower()
            if pl in _TEST_PKGS or "junit" in pl or "testify" in pl or pl.startswith("pytest"):
                testing.append(pkg)
            elif bucket_default == "build" or pl in _BUILD_PKGS:
                build.append(pkg)
            elif bucket_default == "dev":
                dev.append(pkg)
            elif bucket_default == "optional":
                optional.append(pkg)
            else:
                direct.append(pkg)

        def _ast_str_list(node) -> list[str]:
            out = []
            if isinstance(node, (_ast.List, _ast.Tuple, _ast.Set)):
                for el in node.elts:
                    if isinstance(el, _ast.Constant) and isinstance(el.value, str):
                        out.append(el.value)
            return out

        try:
            rows = self.db.execute(
                select(File.path, File.content).where(
                    File.repository_id == repository_id,
                    File.path.in_([
                        "package.json", "pyproject.toml", "setup.py", "setup.cfg",
                        "requirements.txt", "go.mod", "pom.xml",
                        "build.gradle", "build.gradle.kts",
                    ]),
                )
            ).all()
            for path, content in rows:
                if not content:
                    continue
                if path == "package.json":
                    try:
                        data = _json.loads(content)
                        for k in (data.get("dependencies") or {}).keys():
                            _classify_pkg(k, "direct")
                        for k in (data.get("optionalDependencies") or {}).keys():
                            _classify_pkg(k, "optional")
                        for k in (data.get("peerDependencies") or {}).keys():
                            _classify_pkg(k, "optional")
                        for k in (data.get("devDependencies") or {}).keys():
                            _classify_pkg(k, "dev")
                    except Exception:
                        pass
                elif path == "pyproject.toml":
                    try:
                        import tomllib
                        data = tomllib.loads(content)
                        bs = data.get("build-system") or {}
                        for dep in (bs.get("requires") or []):
                            _classify_pkg(dep, "build")
                        proj = data.get("project") or {}
                        for dep in (proj.get("dependencies") or []):
                            _classify_pkg(dep, "direct")
                        opt_groups = proj.get("optional-dependencies") or {}
                        for grp, items in opt_groups.items():
                            g_low = str(grp).lower()
                            bkt = "dev" if g_low in ("dev", "test", "tests", "testing", "lint", "typing", "docs") else "optional"
                            for dep in (items or []):
                                _classify_pkg(dep, bkt)
                    except Exception:
                        pass
                elif path == "setup.py":
                    # SAFE static AST extraction — NEVER executes setup.py!
                    try:
                        tree = _ast.parse(content)
                        # Capture simple top-level list/dict variable bindings used in setup(...)
                        env_lists: dict[str, list[str]] = {}
                        env_dicts: dict[str, dict[str, list[str]]] = {}
                        for stmt in tree.body:
                            if isinstance(stmt, _ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], _ast.Name):
                                vname = stmt.targets[0].id
                                if isinstance(stmt.value, (_ast.List, _ast.Tuple, _ast.Set)):
                                    env_lists[vname] = _ast_str_list(stmt.value)
                                elif isinstance(stmt.value, _ast.Dict):
                                    dmap: dict[str, list[str]] = {}
                                    for k_node, v_node in zip(stmt.value.keys, stmt.value.values):
                                        if isinstance(k_node, _ast.Constant) and isinstance(k_node.value, str):
                                            dmap[k_node.value] = _ast_str_list(v_node)
                                    env_dicts[vname] = dmap
                        for node in _ast.walk(tree):
                            if isinstance(node, _ast.Call):
                                fn_name = node.func.id if isinstance(node.func, _ast.Name) else (node.func.attr if isinstance(node.func, _ast.Attribute) else "")
                                if fn_name != "setup":
                                    continue
                                for kw in node.keywords:
                                    if kw.arg == "install_requires":
                                        items = _ast_str_list(kw.value) or (env_lists.get(kw.value.id, []) if isinstance(kw.value, _ast.Name) else [])
                                        for d in items:
                                            _classify_pkg(d, "direct")
                                    elif kw.arg == "setup_requires":
                                        items = _ast_str_list(kw.value) or (env_lists.get(kw.value.id, []) if isinstance(kw.value, _ast.Name) else [])
                                        for d in items:
                                            _classify_pkg(d, "build")
                                    elif kw.arg == "tests_require":
                                        items = _ast_str_list(kw.value) or (env_lists.get(kw.value.id, []) if isinstance(kw.value, _ast.Name) else [])
                                        for d in items:
                                            _classify_pkg(d, "dev")
                                    elif kw.arg == "extras_require":
                                        dmap = {}
                                        if isinstance(kw.value, _ast.Dict):
                                            for kn, vn in zip(kw.value.keys, kw.value.values):
                                                if isinstance(kn, _ast.Constant) and isinstance(kn.value, str):
                                                    dmap[kn.value] = _ast_str_list(vn)
                                        elif isinstance(kw.value, _ast.Name):
                                            dmap = env_dicts.get(kw.value.id, {})
                                        for grp, items in dmap.items():
                                            g_low = str(grp).lower()
                                            bkt = "dev" if g_low in ("dev", "test", "tests", "testing", "lint") else "optional"
                                            for d in items:
                                                _classify_pkg(d, bkt)
                    except Exception:
                        pass
                elif path == "setup.cfg":
                    try:
                        cp = _configparser.ConfigParser()
                        cp.read_string(content)
                        if cp.has_option("options", "install_requires"):
                            for line in cp.get("options", "install_requires").splitlines():
                                if line.strip() and not line.strip().startswith("#"):
                                    _classify_pkg(line, "direct")
                        if cp.has_option("options", "setup_requires"):
                            for line in cp.get("options", "setup_requires").splitlines():
                                if line.strip() and not line.strip().startswith("#"):
                                    _classify_pkg(line, "build")
                        if cp.has_section("options.extras_require"):
                            for grp, val in cp.items("options.extras_require"):
                                bkt = "dev" if grp.lower() in ("dev", "test", "tests", "testing", "lint") else "optional"
                                for line in val.splitlines():
                                    if line.strip() and not line.strip().startswith("#"):
                                        _classify_pkg(line, bkt)
                    except Exception:
                        pass
                elif path == "requirements.txt":
                    for line in content.splitlines():
                        raw = line.strip()
                        if not raw or raw.startswith("#") or raw.startswith("-"):
                            continue
                        _classify_pkg(raw, "direct")
                elif path == "go.mod":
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
                                pkg = parts[0]
                                if "testify" in pkg.lower():
                                    testing.append(pkg)
                                elif "// indirect" in s:
                                    optional.append(pkg)
                                else:
                                    direct.append(pkg)
                elif path in ("build.gradle", "build.gradle.kts"):
                    # Static comment-stripped Gradle dependency parsing
                    cleaned = _re.sub(r"/\*.*?\*/", " ", content, flags=_re.DOTALL)
                    cleaned = _re.sub(r"//[^\n]*", " ", cleaned)
                    for cfg, coord in _re.findall(
                        r"\b(implementation|api|compileOnly|runtimeOnly|testImplementation|testRuntimeOnly|annotationProcessor)\s*\(?\s*['\"]([^'\":]+:[^'\"]+)['\"]",
                        cleaned,
                    ):
                        parts = coord.split(":")
                        short_coord = ":".join(parts[:2])
                        if cfg in ("testImplementation", "testRuntimeOnly"):
                            _classify_pkg(short_coord, "dev")
                        elif cfg in ("compileOnly", "annotationProcessor"):
                            _classify_pkg(short_coord, "build")
                        else:
                            _classify_pkg(short_coord, "direct")
                elif path == "pom.xml":
                    try:
                        root = ET.fromstring(content)
                        ns = {"m": "http://maven.apache.org/POM/4.0.0"} if root.tag.startswith("{") else {}
                        dep_xpath = ".//m:dependencies/m:dependency" if ns else ".//dependencies/dependency"
                        for dep in root.findall(dep_xpath, ns):
                            gid = (dep.findtext("m:groupId" if ns else "groupId", "", ns) or "").strip()
                            aid = (dep.findtext("m:artifactId" if ns else "artifactId", "", ns) or "").strip()
                            scope = (dep.findtext("m:scope" if ns else "scope", "", ns) or "").strip().lower()
                            opt = (dep.findtext("m:optional" if ns else "optional", "", ns) or "").strip().lower() == "true"
                            if not aid:
                                continue
                            coord = f"{gid}:{aid}" if gid else aid
                            if aid.lower() in _TEST_PKGS or "junit" in gid.lower():
                                testing.append(coord)
                            elif scope == "test":
                                dev.append(coord)
                            elif opt or scope == "provided":
                                optional.append(coord)
                            else:
                                direct.append(coord)
                    except Exception:
                        pass
        except Exception:
            pass

        def _uniq(xs: list[str]) -> list[str]:
            seen = set()
            out = []
            for x in xs:
                if x not in seen:
                    seen.add(x)
                    out.append(x)
            return out[:40]

        return {
            "direct": _uniq(direct),
            "optional": _uniq(optional),
            "dev": _uniq(dev),
            "build": _uniq(build),
            "testing_frameworks": _uniq(testing),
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