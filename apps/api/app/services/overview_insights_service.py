"""
overview_insights_service.py — Aggregated repository overview intelligence.

All fields derived from live DB state. Nothing hardcoded.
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
# Language → category mapping — data-driven, not business logic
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

# TypeScript/JavaScript backend framework names — these override language-based classification.
# NestJS, Express etc. are written in TypeScript but are backend services.
_TS_BACKEND_FRAMEWORKS: frozenset[str] = frozenset({
    "express", "fastify", "nestjs", "nestjs core", "koa", "hapi",
    "hono", "elysia", "moleculer", "loopback", "adonis", "sails",
    "strapi", "directus", "keystone",
})

# Framework name keywords → stack category (substring match)
_FW_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Backend": [
        "backend", "api", "server", "kernel", "system",
        "flask", "django", "fastapi", "express", "spring",
        "rails", "laravel", "gin", "fiber", "echo",
    ],
    "Frontend": [
        "frontend", "spa", "ui", "web", "react", "vue",
        "angular", "next", "nuxt", "svelte", "remix",
    ],
    "Infrastructure": [
        "infra", "distributed", "cloud", "deploy", "docker",
        "kubernetes", "terraform", "k8s",
    ],
}

# Generic category labels that should never surface as framework names
_GENERIC_LABELS: frozenset[str] = frozenset({
    "backend platform",
    "frontend spa",
    "distributed system",
    "kernel / system software",
    "python backend",
    "javascript frontend",
    "typescript frontend",
    "web ui",
    "backend services",
    "infrastructure",
    "system software",
})




class OverviewInsightsService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------
    # Public entry point — called by API endpoint
    # ------------------------------------------------------------------

    def get_overview_insights(self, repository_id: str) -> dict:
        """
        Return aggregated overview insights derived entirely from live DB state.
        No hardcoded values. All fields reflect actual indexed content.
        """
        repo = self.db.get(Repository, repository_id)
        if not repo:
            return self._empty_response()

        # ── File counts from DB (authoritative) ──────────────────────────
        total_files: int = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
        ) or 0

        analyzed_files: int = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.parse_status == "parsed",
            )
        ) or 0

        symbol_count: int = self.db.scalar(
            select(func.count(Symbol.id)).where(
                Symbol.repository_id == repository_id
            )
        ) or 0

        edge_count: int = self.db.scalar(
            select(func.count(DependencyEdge.id)).where(
                DependencyEdge.repository_id == repository_id
            )
        ) or 0

        # ── Language distribution from DB ─────────────────────────────────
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

        languages = [
            {"name": lang, "count": count}
            for lang, count in lang_rows[:12]
            if lang
        ]

        # ── Stack + architecture from DB state ────────────────────────────
        stack, primary_framework, architecture_mode = self._build_stack(
            repository_id, repo
        )

        # ── Run repo classifier — cached in repo.summary JSON ──────────────────────────
        classification: dict = {}
        try:
            # Try to load cached classification from repo.summary JSON
            if repo.summary:
                import json as _json
                _cached = _json.loads(repo.summary)
                if isinstance(_cached, dict) and _cached.get("_classification_version") == 1:
                    classification = _cached
        except Exception:
            pass

        if not classification:
            try:
                from app.services.repo_classifier import RepoClassifier
                classification = RepoClassifier(self.db).classify(repository_id)
                # Persist to repo.summary for reuse — avoids re-running on every request
                classification["_classification_version"] = 1
                import json as _json
                repo.summary = _json.dumps(classification)
                self.db.commit()
            except Exception as _cls_err:
                logger.warning("[get_overview_insights] classifier failed: %s", _cls_err)
                classification = {}


        # ── Derive analysis state from actual DB counts, not status string ─
        analysis_state = self._derive_analysis_state(
            repo_status=repo.status or "",
            total_files=total_files,
            symbol_count=symbol_count,
        )

        analysis_complete = (
            total_files > 0
            and analysis_state == "READY"
        )

        analysis_confidence = self._derive_confidence(
            total_files=total_files,
            analyzed_files=analyzed_files,
            symbol_count=symbol_count,
            edge_count=edge_count,
        )

        intelligence_completeness = self._derive_completeness(
            total_files=total_files,
            analyzed_files=analyzed_files,
            symbol_count=symbol_count,
        )

        return {
            # Core counts
            "totalFiles": total_files,
            "totalRepositoryFiles": total_files,
            "analyzedSourceFiles": analyzed_files,
            "excludedFiles": max(0, total_files - analyzed_files),
            "symbolCount": symbol_count,
            "edgeCount": edge_count,
            # Language data — key is "count" to match frontend type
            "languages": languages,
            # Stack intelligence
            "primaryFramework": primary_framework,
            "stack": stack,
            "architectureMode": architecture_mode,
            # Analysis state — all derived from DB, never hardcoded
            "analysisState": analysis_state,
            "analysisComplete": analysis_complete,
            "analysisCompletedAt": None,
            "analysisConfidence": analysis_confidence,
            "intelligenceCompleteness": intelligence_completeness,
            "repoMode": repo.indexing_mode or None,
            "framework_state": None,
            # Classification intelligence
            "repoType": classification.get("repo_type"),
            "repoTypeConfidence": classification.get("repo_type_confidence"),
            "domainModules": classification.get("domain_modules", []),
            "architecturePattern": classification.get("architecture_pattern") or architecture_mode,
            "architecturePatternConfidence": classification.get("architecture_pattern_confidence"),
            "architectureEvidence": classification.get("architecture_evidence", []),
            "circularDeps": classification.get("circular_deps", []),
            "godModules": classification.get("god_modules", []),
        }

    # ------------------------------------------------------------------
    # Internal: derive analysis state from live DB counts
    # ------------------------------------------------------------------

    def _derive_analysis_state(
        self,
        repo_status: str,
        total_files: int,
        symbol_count: int,
    ) -> str:
        """
        Derive analysis state from actual DB state.
        Never returns READY for a repo with no files — that is a zombie.
        """
        status = repo_status.lower()

        if status in ("failed", "error"):
            return "ERROR"

        if status in ("ready", "embedded") and total_files > 0:
            return "READY"

        stage_map = {
            "cloning": "CLONING",
            "classifying": "SCANNING",
            "indexing": "SCANNING",
            "parsing": "PARSING",
            "parsed": "PARSING",
            "ingesting": "PARSING",
            "embedding": "EMBEDDING",
            "embedded": "EMBEDDING",
            "finalizing": "EMBEDDING",
            "running": "CLONING",
            "retrying": "CLONING",
        }

        return stage_map.get(status, "UNKNOWN")

    # ------------------------------------------------------------------
    # Internal: derive confidence purely from DB counts
    # ------------------------------------------------------------------

    def _derive_confidence(
        self,
        total_files: int,
        analyzed_files: int,
        symbol_count: int,
        edge_count: int,
    ) -> str | None:
        """
        Confidence is a ratio derived from actual parsed coverage.
        Returns None when there is no data to score.
        """
        if total_files == 0:
            return None

        coverage_ratio = analyzed_files / total_files
        has_symbols = symbol_count > 0
        has_edges = edge_count > 0

        if coverage_ratio >= 0.7 and has_symbols and has_edges:
            return "HIGH"
        if coverage_ratio >= 0.3 or has_symbols:
            return "MEDIUM"
        if total_files > 0:
            return "LOW"

        return None

    # ------------------------------------------------------------------
    # Internal: derive completeness from parsed vs total
    # ------------------------------------------------------------------

    def _derive_completeness(
        self,
        total_files: int,
        analyzed_files: int,
        symbol_count: int,
    ) -> str | None:
        """
        Returns a completeness label only when coverage is genuinely partial.
        Returns None when coverage is full or there is no data.
        """
        if total_files == 0:
            return None

        coverage_ratio = analyzed_files / total_files

        # Only flag as partial when meaningfully incomplete with symbols present
        if 0 < coverage_ratio < 0.5 and symbol_count > 0:
            return "PARTIAL INDEX"

        return None

    # ------------------------------------------------------------------
    # Internal: build stack from DB — no hardcoded category names or scores
    # ------------------------------------------------------------------

    def _build_stack(
        self,
        repository_id: str,
        repo: Repository,
    ) -> tuple[dict[str, list[dict]], str | None, str]:
        """
        Build stack categories from DB language counts and stored frameworks.
        Category membership and confidence are derived from file counts, not constants.
        """
        rows = self.db.execute(
            select(File.language, func.count(File.id))
            .where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
                File.language.isnot(None),
            )
            .group_by(File.language)
        ).all()

        backend_files: int = 0
        frontend_files: int = 0
        infra_files: int = 0
        backend_langs: list[tuple[str, int]] = []
        frontend_langs: list[tuple[str, int]] = []
        infra_langs: list[tuple[str, int]] = []

        for lang, count in rows:
            if not lang:
                continue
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

        if backend_files > 0:
            for lang, count in sorted(backend_langs, key=lambda x: x[1], reverse=True)[:3]:
                conf = round(count / denom, 3)
                stack["Backend"].append({
                    "name": lang,
                    "confidence": conf,
                    "confidence_pct": min(round(conf * 100), 99),
                    "evidence": [f"{count} {lang} files"],
                })

        if frontend_files > 0:
            for lang, count in sorted(frontend_langs, key=lambda x: x[1], reverse=True)[:3]:
                conf = round(count / denom, 3)
                stack["Frontend"].append({
                    "name": lang,
                    "confidence": conf,
                    "confidence_pct": min(round(conf * 100), 99),
                    "evidence": [f"{count} {lang} files"],
                })

        if infra_files > 0:
            for lang, count in sorted(infra_langs, key=lambda x: x[1], reverse=True)[:3]:
                conf = round(count / denom, 3)
                stack["Infrastructure"].append({
                    "name": lang,
                    "confidence": conf,
                    "confidence_pct": min(round(conf * 100), 99),
                    "evidence": [f"{count} {lang} files"],
                })

        # ── Parse detected_frameworks TEXT column ─────────────────────────
        # The column is a comma-separated TEXT string e.g. "Flask, Kernel / System Software"
        # NEVER do `detected = repo.detected_frameworks or []` — when the string is truthy
        # that returns the string, and `for fw in string` iterates CHARACTERS, not words.
        raw_fw: str = repo.detected_frameworks or ""
        fw_list: list[str] = [
            fw.strip()
            for fw in raw_fw.split(",")
            if fw.strip()
        ]

        # Primary framework = first entry that is not a generic category label AND not junk
        _JUNK_PRIMARY_PATTERNS = re.compile(
            r'^(--|[\d\.\-]{3,}|[a-f0-9]{7,}|@[a-z]+/[a-z\-]+$)',
            re.IGNORECASE
        )

        def _is_valid_primary(fw: str) -> bool:
            if fw.lower() in _GENERIC_LABELS:
                return False
            if _JUNK_PRIMARY_PATTERNS.match(fw):
                return False
            if fw.isdigit():
                return False
            if len(fw) > 40:
                return False
            return True

        valid_primaries = [fw for fw in fw_list if _is_valid_primary(fw)]
        primary_framework: str | None = valid_primaries[0] if valid_primaries else None

        # Add detected frameworks to the right category
        # Filter out: NPM scoped packages (@scope/name), CI tool names, and
        # short all-lowercase tokens that are package identifiers, not human labels.
        _CI_TOOLS: frozenset[str] = frozenset({
            "github actions", "circleci", "travis ci", "jenkins", "gitlab ci",
            "bitbucket pipelines", "semaphore", "buildkite", "drone",
            "azure pipelines", "teamcity", "codecov", "snyk",
        })
        for fw in fw_list:
            fw_lower = fw.lower()

            # Skip generic category labels — they add noise, not signal
            if fw_lower in _GENERIC_LABELS:
                continue

            # Skip NPM scoped packages (e.g. @angular/core, @types/react)
            if fw.startswith("@") and "/" in fw:
                continue

            # Skip CI / DevOps tool names
            if fw_lower in _CI_TOOLS:
                continue

            # Skip short all-lowercase tokens that are likely package identifiers
            # (e.g. "lodash", "axios") — real framework labels are Title-cased or have spaces
            if fw == fw.lower() and " " not in fw and len(fw) <= 20 and not any(
                kw in fw_lower for kw in ("js", "py", "go", "rb", "rs")
            ):
                continue

            # Determine category by keyword match
            category = "Ecosystem"
            for cat, keywords in _FW_CATEGORY_KEYWORDS.items():
                if any(kw in fw_lower for kw in keywords):
                    category = cat
                    break

            # Confidence = proportion of categorized files backing this category
            category_total = {
                "Backend": backend_files,
                "Frontend": frontend_files,
                "Infrastructure": infra_files,
            }.get(category, 0)
            confidence = round(category_total / denom, 3) if category_total > 0 else 0.0

            existing_names = {t["name"] for t in stack[category]}
            if fw not in existing_names:
                stack[category].append({
                    "name": fw,
                    "confidence": confidence,
                    "evidence": ["Detected during ingestion"],
                })

        # Build the raw_fw_string from the repo column for architecture override
        raw_fw_string: str = repo.detected_frameworks or ""
        architecture_mode = self._derive_architecture_mode(
            backend_files=backend_files,
            frontend_files=frontend_files,
            infra_files=infra_files,
            total_categorized=total_categorized,
            detected_frameworks=raw_fw_string,
        )

        # Remove Ecosystem entries with zero confidence — 0% is meaningless noise
        if "Ecosystem" in stack:
            stack["Ecosystem"] = [
                e for e in stack["Ecosystem"]
                if e.get("confidence", 0) > 0.0
            ]
            if not stack["Ecosystem"]:
                del stack["Ecosystem"]

        return dict(stack), primary_framework, architecture_mode

    # ------------------------------------------------------------------
    # Internal: derive architecture mode from ratios
    # ------------------------------------------------------------------

    def _derive_architecture_mode(
        self,
        backend_files: int,
        frontend_files: int,
        infra_files: int,
        total_categorized: int,
        detected_frameworks: str = "",
    ) -> str:
        """
        Architecture mode derived from actual file count ratios.
        TypeScript/JS backend frameworks override the language-based classification —
        NestJS is TypeScript but is definitively a backend service, not a frontend app.
        """
        if total_categorized == 0:
            return "unknown"

        backend_ratio  = backend_files  / total_categorized
        frontend_ratio = frontend_files / total_categorized
        infra_ratio    = infra_files    / total_categorized

        # Check if any detected framework is a known TS/JS backend framework.
        # This overrides the language-based classification.
        fw_lower = (detected_frameworks or "").lower()
        has_ts_backend_fw = any(fw in fw_lower for fw in _TS_BACKEND_FRAMEWORKS)

        if infra_ratio > max(backend_ratio, frontend_ratio):
            return "infra"

        # TS/JS backend framework present and only frontend langs detected → backend_service
        if has_ts_backend_fw and backend_files == 0 and frontend_files > 0:
            return "backend_service"

        if backend_files > 0 and frontend_files == 0:
            return "backend_service"

        if frontend_files > 0 and backend_files == 0 and not has_ts_backend_fw:
            return "frontend_app"

        if backend_files > 0 and frontend_files > 0:
            if backend_ratio / frontend_ratio >= 5.0:
                return "backend_service"
            return "fullstack"

        return "unknown"

    # ------------------------------------------------------------------
    # Internal: empty response — all zeros, no fake state
    # ------------------------------------------------------------------

    def _empty_response(self) -> dict:
        return {
            "totalFiles": 0,
            "totalRepositoryFiles": 0,
            "analyzedSourceFiles": 0,
            "excludedFiles": 0,
            "symbolCount": 0,
            "edgeCount": 0,
            "languages": [],
            "primaryFramework": None,
            "stack": {},
            "architectureMode": "unknown",
            "analysisState": "UNKNOWN",
            "analysisComplete": False,
            "analysisCompletedAt": None,
            "analysisConfidence": None,
            "intelligenceCompleteness": None,
            "repoMode": None,
            "framework_state": None,
            # Classification intelligence
            "repoType": None,
            "repoTypeConfidence": None,
            "domainModules": [],
            "architecturePattern": None,
            "architecturePatternConfidence": None,
            "architectureEvidence": [],
            "circularDeps": [],
            "godModules": [],
        }
