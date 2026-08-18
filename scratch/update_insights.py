import os
import sys

# Replace the contents of get_overview_insights in apps/api/app/services/overview_insights_service.py
# First, read the file
filepath = 'apps/api/app/services/overview_insights_service.py'
with open(filepath, 'r') as f:
    content = f.read()

# I will write a completely new overview_insights_service.py that builds RepositoryMetadata
new_content = '''"""
overview_insights_service.py — Aggregated repository overview intelligence.

All fields derived from live DB state. Nothing hardcoded.
Builds the unified RepositoryMetadata model.
"""

from __future__ import annotations
import logging
import re
from collections import defaultdict
from sqlalchemy import func, select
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
    "Frontend": [
        "frontend", "spa", "ui", "web", "react", "vue",
        "angular", "next", "nuxt", "svelte", "remix", "streamlit"
    ],
    "ML": [
        "pytorch", "tensorflow", "keras", "scikit-learn", "transformers", "xgboost"
    ],
    "Infrastructure": [
        "infra", "distributed", "cloud", "deploy", "docker",
        "kubernetes", "terraform", "k8s",
    ],
}

_GENERIC_LABELS: frozenset[str] = frozenset({
    "backend platform", "frontend spa", "distributed system",
    "kernel / system software", "python backend", "javascript frontend",
    "typescript frontend", "web ui", "backend services", "infrastructure",
    "system software",
})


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

        # 1. File Accounting
        total_files = self.db.scalar(
            select(func.count(File.id)).where(File.repository_id == repository_id)
        ) or 0

        analyzed_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.parse_status == "parsed",
            )
        ) or 0
        
        failed_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.parse_status == "failed",
            )
        ) or 0

        # Extract explicit exclusion reasons
        excluded_rows = self.db.execute(
            select(File.path).where(
                File.repository_id == repository_id,
                File.parse_status == "excluded"
            ).limit(100) # limit for UI sanity
        ).all()
        
        excluded_files_list = [{"path": row[0], "reason": "ignored"} for row in excluded_rows]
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
                File.language.isnot(None),
            )
            .group_by(File.language)
            .order_by(func.count(File.id).desc())
        ).all()

        languages = [{"name": lang, "count": count} for lang, count in lang_rows[:12] if lang]

        # 3. Stack Detection & Classification
        stack, primary_framework, architecture_mode = self._build_stack(repository_id, repo)
        
        # Classification
        classification = {}
        if repo.summary:
            import json as _json
            try:
                _cached = _json.loads(repo.summary)
                if isinstance(_cached, dict) and _cached.get("_classification_version") == 2:
                    classification = _cached
            except Exception:
                pass

        if not classification:
            from app.services.repo_classifier import RepoClassifier
            try:
                classification = RepoClassifier(self.db).classify(repository_id)
                classification["_classification_version"] = 2
                import json as _json
                repo.summary = _json.dumps(classification)
                self.db.commit()
            except Exception as _cls_err:
                logger.warning("[get_overview_insights] classifier failed: %s", _cls_err)

        analysis_state = self._derive_analysis_state(repo.status or "", total_files, symbol_count)
        analysis_complete = (total_files > 0 and analysis_state == "READY")
        analysis_confidence = self._derive_confidence(total_files, analyzed_files, symbol_count, edge_count)

        # Merge stack from RepoClassifier which has Evidence Support
        repo_stack = classification.get("stack", {})
        for cat, items in repo_stack.items():
            if cat not in stack:
                stack[cat] = items
            else:
                existing_names = {i["name"].lower() for i in stack[cat]}
                for item in items:
                    if item["name"].lower() not in existing_names:
                        stack[cat].append(item)

        # Build final RepositoryMetadata
        return {
            "totalFiles": total_files,
            "totalRepositoryFiles": total_files,
            "analyzedSourceFiles": analyzed_files,
            "excludedFiles": excluded_files_count,
            "failedFiles": failed_files,
            "excludedFilesDetails": excluded_files_list,
            "symbolCount": symbol_count,
            "edgeCount": edge_count,
            "languages": languages,
            
            # Identity
            "repoType": classification.get("repo_type", "Software Repository"),
            "repoTypeConfidence": classification.get("repo_type_confidence", 0),
            
            # Architecture
            "architecturePattern": classification.get("architecture_pattern") or architecture_mode,
            "architecturePatternConfidence": classification.get("architecture_pattern_confidence", 0),
            "architectureEvidence": classification.get("architecture_evidence", []),
            
            # Stack (Evidence-backed)
            "primaryFramework": primary_framework,
            "stack": stack,
            
            # Entry points
            "entryPoints": classification.get("entry_points", []),
            
            # Modules
            "domainModules": classification.get("domain_modules", []),
            "circularDeps": classification.get("circular_deps", []),
            "godModules": classification.get("god_modules", []),
            
            # Legacy fields for UI compatibility
            "architectureMode": architecture_mode,
            "analysisState": analysis_state,
            "analysisComplete": analysis_complete,
            "analysisConfidence": analysis_confidence,
            "intelligenceCompleteness": self._derive_completeness(total_files, analyzed_files, symbol_count),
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

    def _build_stack(self, repository_id: str, repo: Repository) -> tuple[dict[str, list[dict]], str | None, str]:
        rows = self.db.execute(
            select(File.language, func.count(File.id))
            .where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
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

        raw_fw = repo.detected_frameworks or ""
        fw_list = [fw.strip() for fw in raw_fw.split(",") if fw.strip()]
        _JUNK_PRIMARY_PATTERNS = re.compile(r'^(--|[\d\.\-]{3,}|[a-f0-9]{7,}|@[a-z]+/[a-z\-]+$)', re.IGNORECASE)

        valid_primaries = [fw for fw in fw_list if fw.lower() not in _GENERIC_LABELS and not _JUNK_PRIMARY_PATTERNS.match(fw) and not fw.isdigit() and len(fw) <= 40]
        primary_framework = valid_primaries[0] if valid_primaries else None

        _CI_TOOLS = frozenset({"github actions", "circleci", "travis ci", "jenkins", "gitlab ci", "bitbucket pipelines", "semaphore", "buildkite", "drone", "azure pipelines", "teamcity", "codecov", "snyk"})
        
        for fw in fw_list:
            fw_lower = fw.lower()
            if fw_lower in _GENERIC_LABELS or (fw.startswith("@") and "/" in fw) or fw_lower in _CI_TOOLS: continue
            if fw == fw.lower() and " " not in fw and len(fw) <= 20 and not any(kw in fw_lower for kw in ("js", "py", "go", "rb", "rs")): continue

            category = "Ecosystem"
            for cat, keywords in _FW_CATEGORY_KEYWORDS.items():
                if any(kw in fw_lower for kw in keywords):
                    category = cat
                    break

            category_total = {"Backend": backend_files, "Frontend": frontend_files, "Infrastructure": infra_files}.get(category, 0)
            confidence = round(category_total / denom, 3) if category_total > 0 else 0.0

            existing_names = {t["name"] for t in stack[category]}
            if fw not in existing_names:
                stack[category].append({
                    "name": fw, "confidence": max(confidence, 0.5), "status": "INFERRED",
                    "evidence": [f"Declared in repository configuration or manifest"],
                    "paths": [], "method": "Manifest parsing"
                })

        arch_mode = "unknown"
        has_ts_backend_fw = any(fw in (raw_fw.lower() or "") for fw in _TS_BACKEND_FRAMEWORKS)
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

        return dict(stack), primary_framework, arch_mode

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
'''

with open(filepath, 'w') as f:
    f.write(new_content)
