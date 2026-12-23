"""
GuidedDemoService — generates a structured, teacher-friendly repository walkthrough.

Orchestrates existing RepoBrain analysis outputs into a cohesive demo artifact.
All sections are grounded in actual repository signals — no hallucination.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.guided_demo import GuidedDemo
from app.db.models.repository import Repository
from app.db.models.symbol import Symbol
from app.llm.providers import get_chat_provider
from app.services.risk_service import RiskService

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Language filter — exclude non-code file types from language display
# ---------------------------------------------------------------------------
_NON_CODE_LANGS = frozenset({
    "css", "scss", "less", "sass", "html", "htm", "xml", "svg",
    "dockerfile", "makefile", "markdown", "md", "rst", "txt",
    "json", "yaml", "yml", "toml", "ini", "cfg", "conf",
    "sh", "bash", "zsh", "fish", "bat", "cmd", "ps1",
    "gitignore", "gitattributes", "editorconfig", "prettierrc",
    "eslintrc", "babelrc", "env", "lock",
})

def _filter_code_langs(langs: list[str]) -> list[str]:
    """Return only real programming languages, not config/markup."""
    return [l for l in langs if l.lower() not in _NON_CODE_LANGS]


class GuidedDemoService:
    def __init__(self, db: Session):
        self.db = db
        self.risk_service = RiskService(db)

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def get_latest(self, repository_id: str) -> dict | None:
        row = self.db.scalar(
            select(GuidedDemo).where(GuidedDemo.repository_id == repository_id)
        )
        if row and row.result_json:
            try:
                return json.loads(row.result_json)
            except Exception:
                return None
        return None

    def generate(self, repository: Repository) -> dict:
        ctx = self._gather_context(repository)
        result = self._build_result(repository, ctx)
        self._persist(repository.id, result, ctx.get("_mode", "deterministic"), ctx.get("_llm_model"))
        return result


    # ------------------------------------------------------------------ #
    # Context gathering                                                    #
    # ------------------------------------------------------------------ #

    def _gather_context(self, repository: Repository) -> dict:
        repo_id = repository.id

        file_rows = list(self.db.execute(
            select(File.id, File.path, File.language, File.file_kind,
                   File.line_count, File.is_generated, File.is_vendor, File.is_test)
            .where(File.repository_id == repo_id)
        ).all())

        file_ids = [r[0] for r in file_rows]

        from sqlalchemy import func as sqlfunc
        sym_counts: dict[str, int] = {}
        out_counts: dict[str, int] = {}
        in_counts: dict[str, int] = {}

        if file_ids:
            sym_counts = dict(self.db.execute(
                select(Symbol.file_id, sqlfunc.count(Symbol.id))
                .where(Symbol.repository_id == repo_id)
                .group_by(Symbol.file_id)
            ).all())
            out_counts = dict(self.db.execute(
                select(DependencyEdge.source_file_id, sqlfunc.count(DependencyEdge.id))
                .where(DependencyEdge.repository_id == repo_id,
                       DependencyEdge.source_file_id.in_(file_ids))
                .group_by(DependencyEdge.source_file_id)
            ).all())
            in_counts = dict(self.db.execute(
                select(DependencyEdge.target_file_id, sqlfunc.count(DependencyEdge.id))
                .where(DependencyEdge.repository_id == repo_id,
                       DependencyEdge.target_file_id.in_(file_ids))
                .group_by(DependencyEdge.target_file_id)
            ).all())

        scored_files = []
        for fid, path, lang, kind, lc, is_gen, is_vendor, is_test in file_rows:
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
                "is_test": bool(is_test),
                "score": round(score, 2),
                "is_entrypoint": self._is_entrypoint(path),
            })
        scored_files.sort(key=lambda x: -x["score"])

        hotspots = []
        try:
            hotspots = self.risk_service.get_hotspots(repo_id, limit=8)
        except Exception as e:
            logger.debug("hotspot fetch failed: %s", e)

        archetype_data: dict = {}
        try:
            from app.services.archetype_service import ArchetypeService
            archetype_data = ArchetypeService(self.db).detect_archetypes(repo_id)
        except Exception as e:
            logger.debug("archetype detection failed: %s", e)

        entrypoint_data: dict = {}
        try:
            from app.services.entrypoint_service import EntrypointService
            entrypoint_data = EntrypointService(self.db).detect_entrypoints(
                repo_id, archetype=archetype_data.get("primary_archetype", "generic_codebase")
            )
        except Exception as e:
            logger.debug("entrypoint detection failed: %s", e)

        flow_data: dict = {}
        try:
            from app.services.flow_service import RepoTopology, _flow_primary
            topo = RepoTopology(self.db, repo_id)
            topo.load()
            flow_data = _flow_primary(topo, "", 4)
        except Exception as e:
            logger.debug("flow data fetch failed: %s", e)

        # Real code languages only (filter out CSS, HTML, Dockerfile, etc.)
        all_langs = sorted({r[2] for r in file_rows if r[2]})
        
        # Build language list prioritizing source (programming) languages over config/markup/data
        # This prevents JS from frontend files appearing before Python in a Python-primary project
        _SOURCE_LANGS = {
            "python", "java", "javascript", "typescript", "go", "rust",
            "c", "c++", "ruby", "php", "scala", "kotlin", "swift",
            "objective-c", "elixir", "haskell", "r", "julia", "dart",
            "perl", "lua", "groovy", "clojure", "erlang", "f#",
        }
        
        # Count files per language
        lang_counts: dict[str, int] = {}
        for r in file_rows:
            if r[2]:
                lang_counts[r[2]] = lang_counts.get(r[2], 0) + 1
        
        # Separate source languages from markup/config
        source_counts = {k: v for k, v in lang_counts.items() if k.lower() in _SOURCE_LANGS}
        other_counts = {k: v for k, v in lang_counts.items() if k.lower() not in _SOURCE_LANGS}
        
        # Source languages first (by count desc), then others (by count desc)
        code_langs = (
            [k for k, _ in sorted(source_counts.items(), key=lambda x: x[1], reverse=True)]
            + [k for k, _ in sorted(other_counts.items(), key=lambda x: x[1], reverse=True)]
        )
        
        # Fallback: if filtering removes everything (no language info), use top 3 by file count
        if not code_langs:
            lang_counts = Counter(r[2] for r in file_rows if r[2])
            code_langs = [l for l, _ in lang_counts.most_common(3)]

        # Canonical intelligence (single source of truth matching Overview, Blueprint, & Ask Repo)
        canonical_intel: dict | None = None
        try:
            from app.services.canonical_intelligence import build_canonical_intelligence
            canonical_intel = build_canonical_intelligence(self.db, repo_id)
        except Exception as e:
            logger.debug("canonical intelligence failed: %s", e)

        # Detected frameworks from canonical intelligence (fallback to repo metadata)
        frameworks: list[str] = []
        if canonical_intel:
            cats = canonical_intel.get("technologies_by_category") or {}
            for c_key in ("backend_framework", "frontend_framework", "workflow_orchestration"):
                for t in cats.get(c_key, []):
                    if t.get("usage_status") in ("ACTIVE_SOURCE", "DECLARED_MANIFEST") and t["name"] not in frameworks:
                        frameworks.append(t["name"])
            frameworks = frameworks[:5]
        if not frameworks:
            try:
                fw_str = repository.detected_frameworks or ""
                frameworks = [f.strip() for f in fw_str.split(",") if f.strip()][:5]
            except Exception:
                pass

        return {
            "file_rows": file_rows,
            "scored_files": scored_files,
            "hotspots": hotspots,
            "archetype_data": archetype_data,
            "entrypoint_data": entrypoint_data,
            "flow_data": flow_data,
            "canonical_intel": canonical_intel,
            "languages": code_langs,
            "all_languages": all_langs,
            "frameworks": frameworks,
            "total_files": len(file_rows),
            "_mode": "deterministic",
            "_llm_model": None,
        }


    # ------------------------------------------------------------------ #
    # Result building                                                      #
    # ------------------------------------------------------------------ #

    def _build_result(self, repository: Repository, ctx: dict) -> dict:
        repo_id = repository.id
        scored = ctx["scored_files"]
        hotspots = ctx["hotspots"]

        summary = self._build_summary(repository, ctx)
        modules = self._build_modules(ctx)
        workflows = self._build_workflows(repository, ctx)
        hotspot_items = self._build_hotspots(hotspots, scored)
        starting_points = self._build_starting_points(scored, ctx["entrypoint_data"], ctx.get("canonical_intel"))
        viva_questions = self._build_viva_questions(repository, ctx, summary)
        impressive = self._build_impressive(repository, ctx, summary)

        # LLM enhancement
        provider = get_chat_provider()
        mode = "deterministic"
        llm_model = None
        if provider:
            try:
                enhanced = self._enhance_with_llm(
                    provider, repository, ctx, summary, modules, workflows, hotspot_items, starting_points
                )
                if enhanced:
                    viva_questions = enhanced.get("viva_questions", viva_questions)
                    if enhanced.get("summary_what_it_does"):
                        summary["what_it_does"] = enhanced["summary_what_it_does"]
                    if enhanced.get("presentation_script"):
                        # Hallucination guard: reject script if it contains terms not in verified data
                        _script = enhanced["presentation_script"]
                        if self._is_grounded_script(_script, ctx["frameworks"], ctx["languages"]):
                            summary["presentation_script"] = _script
                        else:
                            logger.warning(
                                "LLM presentation_script rejected — contains unverified technology claims. "
                                "Using deterministic script."
                            )
                    if enhanced.get("architecture_style"):
                        summary["architecture_style"] = enhanced["architecture_style"]
                    mode = "llm_enhanced"
                    llm_model = provider.model_name
            except Exception as e:
                logger.warning("LLM enhancement failed, using deterministic: %s", e)

        ctx["_mode"] = mode
        ctx["_llm_model"] = llm_model

        # ── System health diagnostics for guided demo ─────────────────────────
        # Compute a lightweight health signal from ctx data (no extra DB calls)
        total_files = ctx.get("total_files", 0)
        hotspot_count = len(ctx.get("hotspots", []))
        flow_conf = 0.0
        flow_basis = "unknown"
        try:
            flow_d = ctx.get("flow_data", {})
            flow_conf = float(flow_d.get("summary", {}).get("estimated_confidence", 0.0) or 0.0)
            flow_basis = flow_d.get("summary", {}).get("confidence_basis", "unknown") or "unknown"
        except Exception:
            pass

        # Determine confidence tier — aligned with truthful thresholds
        # import/inferred basis is NEVER high confidence regardless of score
        if flow_basis in ("import", "inferred", "no_edges"):
            # Import-only or inferred flow — always low confidence
            confidence_tier = "low"
            confidence_note = (
                "Execution paths are inferred from static import structure only — "
                "runtime behavior is not verified. "
                "Re-index with a language that supports call-graph extraction for higher accuracy."
            )
        elif flow_conf >= 0.70 and flow_basis in ("call_graph", "semantic"):
            confidence_tier = "high"
            confidence_note = "Analysis is reliable — execution paths are derived from real call relationships."
        elif flow_conf >= 0.45:
            confidence_tier = "medium"
            confidence_note = (
                "Analysis is partially inferred — some execution paths are estimated from "
                f"{flow_basis.replace('_', ' ')} signals."
            )
        else:
            confidence_tier = "low"
            confidence_note = (
                "Significant uncertainty in execution analysis. "
                "System diagnostics indicate partial analysis. "
                "Some execution paths and dependencies are inferred. "
                "A recovery cycle is recommended to improve accuracy."
            )

        # Build notes with health-aware messaging
        notes = [
            "Generated from repository metadata, dependency graph, and heuristic analysis.",
            "This is a structured walkthrough — not a freeform chat response.",
            f"Analysis based on {total_files} indexed files.",
            confidence_note,
        ]

        return {
            "repo_id": repo_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generation_mode": mode,
            "llm_model": llm_model,
            "summary": summary,
            "impressive": impressive,
            "modules": modules,
            "workflows": workflows,
            "hotspots": hotspot_items,
            "starting_points": starting_points,
            "viva_questions": viva_questions,
            "system_health": {
                "confidence_tier": confidence_tier,
                "flow_confidence": round(flow_conf, 2),
                "flow_basis": flow_basis,
                "total_files": total_files,
                "hotspot_count": hotspot_count,
            },
            "links": {
                "graph": f"/repos/{repo_id}/graph",
                "flows": f"/repos/{repo_id}/flows",
                "hotspots": f"/repos/{repo_id}/hotspots",
                "impact": f"/repos/{repo_id}/impact",
                "chat": f"/repos/{repo_id}/chat",
            },
            "notes": notes,
        }


    def _build_summary(self, repository: Repository, ctx: dict) -> dict:
        archetype_data = ctx["archetype_data"]
        langs = ctx["languages"]
        frameworks = ctx["frameworks"]
        scored = ctx["scored_files"]
        flow_data = ctx["flow_data"]
        entrypoint_data = ctx["entrypoint_data"]

        primary_arch = archetype_data.get("primary_archetype", "generic_codebase")
        archetypes = archetype_data.get("archetypes", [])

        _ARCH_LABELS = {
            "backend_api": "REST API backend service",
            "fullstack_web": "full-stack web application",
            "frontend_app": "frontend web application",
            "java_desktop_gui": "Java Swing desktop application",
            "cli_tool": "command-line tool",
            "library_sdk": "reusable library / SDK",
            "data_pipeline": "data processing pipeline",
            "ml_ai_project": "machine learning / AI project",
            "config_infra_repo": "infrastructure configuration repository",
            "generic_codebase": "software project",
        }
        _ARCH_STYLES = {
            "backend_api": "Layered API service — route handlers → services → data models.",
            "fullstack_web": "Full-stack — separate frontend and backend layers communicating via API.",
            "frontend_app": "Component-based frontend — UI components, pages, and client-side state.",
            "java_desktop_gui": "Event-driven desktop GUI — Swing/AWT components with action listeners.",
            "cli_tool": "CLI application — argument parsing, command dispatch, and output formatting.",
            "library_sdk": "Library — public API surface, utilities, minimal runtime dependencies.",
            "data_pipeline": "Pipeline architecture — ingestion → transformation → output stages.",
            "ml_ai_project": "ML pipeline — data loading, model training/inference, evaluation.",
            "config_infra_repo": "Infrastructure-as-code — configuration manifests and deployment specs.",
            "generic_codebase": "General-purpose codebase with modular structure.",
        }
        _ARCH_WHAT = {
            "backend_api": "provides a structured API for client applications to consume",
            "fullstack_web": "delivers a complete web experience with both frontend UI and backend API",
            "frontend_app": "provides an interactive browser-based user interface",
            "java_desktop_gui": "provides a desktop GUI application for end users",
            "cli_tool": "provides command-line tooling for developer or automation workflows",
            "library_sdk": "provides reusable components and utilities for other projects",
            "data_pipeline": "processes and transforms data through a structured pipeline",
            "ml_ai_project": "trains, evaluates, or serves machine learning models",
            "config_infra_repo": "manages infrastructure configuration and deployment",
            "generic_codebase": "implements a structured software solution",
        }

        purpose_label = _ARCH_LABELS.get(primary_arch, primary_arch.replace("_", " "))
        arch_style = _ARCH_STYLES.get(primary_arch, "Modular architecture with clear separation of concerns.")
        arch_what = _ARCH_WHAT.get(primary_arch, "implements a structured software solution")

        # Align classification & architecture strictly with CanonicalIntelligenceService
        ci = ctx.get("canonical_intel")
        if ci:
            cl = ci.get("classification") or {}
            ctype = cl.get("repository_type", "")
            _CANON_LABELS = {
                "FULL_STACK_APPLICATION": "full-stack web application",
                "AI_ORCHESTRATION_APPLICATION": "multi-agent AI orchestration application",
                "BACKEND_SERVICE": "REST API backend service",
                "FRONTEND_APPLICATION": "frontend web application",
                "LIBRARY": "reusable library / SDK",
                "CLI_TOOL": "command-line tool",
                "ML_PIPELINE": "machine learning / AI project",
            }
            if ctype in _CANON_LABELS:
                purpose_label = _CANON_LABELS[ctype]
            if cl.get("architecture_pattern"):
                arch_style = cl["architecture_pattern"]
                if cl.get("has_workflow_orchestration"):
                    arch_style += " — coordinated multi-step workflow graph"
                elif ctype == "FULL_STACK_APPLICATION":
                    arch_style += " — separate frontend and backend layers communicating via API."
                elif ctype == "LIBRARY":
                    arch_style += " — reusable API surface and core library modules."
                elif ctype == "CLI_TOOL":
                    arch_style += " — command parsing, dispatch, and terminal output."
            if ctype == "FULL_STACK_APPLICATION":
                arch_what = "delivers a full-stack application with frontend UI, backend API, and orchestrated workflows" if cl.get("has_workflow_orchestration") else _ARCH_WHAT["fullstack_web"]
            elif ctype == "AI_ORCHESTRATION_APPLICATION":
                arch_what = "coordinates multi-agent LLM workflows and verification steps"
            elif ctype == "LIBRARY":
                arch_what = _ARCH_WHAT["library_sdk"]
            elif ctype == "CLI_TOOL":
                arch_what = _ARCH_WHAT["cli_tool"]

        # ── Presentation-layer full-stack override (only when canonical intelligence unavailable) ──
        if not ci and primary_arch in ("frontend_app", "generic_codebase"):
            scored = ctx.get("scored_files", [])
            # Exclude tests, examples, docs, and fixtures so fixture HTML/UI never triggers full-stack
            _EXCLUDED_SEGMENTS = ("test/", "tests/", "example/", "examples/", "docs/", "docs_src/", "fixture/", "fixtures/", "benchmark/", "benchmarks/")
            prod_files = [
                f for f in scored
                if not any(seg in f["path"].lower() or f["path"].lower().startswith(seg) for seg in _EXCLUDED_SEGMENTS)
            ]
            _BACKEND_SIGNALS = (
                "fastapi", "flask", "django", "express", "spring", "rails", "gin",
                "route", "router", "api", "endpoint", "handler", "controller",
                "service", "services", "usecase", "manager",
                "wsgi", "asgi", "server.py", "main.py", "app.py", "lib/application.js", "lib/router",
            )
            _FRONTEND_SIGNALS = (
                "frontend/", "components/", "src/components/", "src/pages/", "app/pages/",
                ".tsx", ".jsx", ".vue", ".svelte",
            )
            prod_paths = [f["path"].lower() for f in prod_files[:80]]
            path_blob = " ".join(prod_paths)
            fw_blob = " ".join(f.lower() for f in frameworks)
            lang_blob = " ".join(l.lower() for l in langs)

            has_backend = (
                any(sig in path_blob for sig in _BACKEND_SIGNALS)
                or any(sig in fw_blob for sig in ("fastapi", "flask", "django", "express", "spring", "rails", "gin"))
                or any(l in lang_blob for l in ("python", "java", "go", "ruby", "php", "rust"))
            )
            has_frontend = (
                any(sig in path_blob for sig in _FRONTEND_SIGNALS)
                or any(sig in fw_blob for sig in ("react", "vue", "angular", "next", "nuxt", "svelte"))
            )

            if has_backend and has_frontend:
                purpose_label = "full-stack web application"
                arch_style = _ARCH_STYLES.get("fullstack_web", arch_style)
                arch_what = _ARCH_WHAT.get("fullstack_web", arch_what)
            elif any(sig in fw_blob for sig in ("express", "flask", "fastapi", "django", "gin", "spring")) and not has_frontend:
                purpose_label = "web framework / backend HTTP library"
                arch_style = _ARCH_STYLES.get("backend_api", arch_style)
                arch_what = "provides HTTP routing, middleware, and web application server primitives"
            elif primary_arch == "frontend_app" and not has_frontend:
                purpose_label = "reusable library / SDK"
                arch_style = _ARCH_STYLES.get("library_sdk", arch_style)
                arch_what = _ARCH_WHAT.get("library_sdk", arch_what)

        repo_name = repository.name or repository.repo_url.split("/")[-1]
        lang_str = " and ".join(langs[:2]) if langs else "multiple languages"
        fw_str = ", ".join(frameworks[:3]) if frameworks else ""

        # Build concise what_it_does — "This system..." not "This repository appears to be..."
        repo_summary = repository.summary or ""
        
        is_json_dump = False
        parsed_summary = {}
        if repo_summary.strip().startswith("{"):
            import json
            try:
                parsed_summary = json.loads(repo_summary)
                if "repo_type" in parsed_summary:
                    is_json_dump = True
            except json.JSONDecodeError:
                pass
        
        if ci and (ci.get("classification") or {}).get("purpose"):
            what_it_does = ci["classification"]["purpose"]
        elif repo_summary and len(repo_summary) > 20 and not is_json_dump:
            # Rewrite any "This repository" → "This system" in existing summaries
            what_it_does = repo_summary.replace(
                "This repository", "This system"
            ).replace("this repository", "this system")
        else:
            if is_json_dump and parsed_summary:
                repo_type = parsed_summary.get("repo_type", purpose_label)
                arch_pattern = parsed_summary.get("architecture_pattern", arch_style)
                domain_modules = [m.get("name", "") for m in parsed_summary.get("domain_modules", []) if isinstance(m, dict)]
                modules_str = ", ".join(m for m in domain_modules if m) if domain_modules else "various functional areas"
                what_it_does = (
                    f"Repository type: {repo_type}. "
                    f"Primary language: {lang_str}. "
                    f"Architecture: {arch_pattern}. "
                    f"The repository contains modules for {modules_str}."
                )
            else:
                what_it_does = (
                    f"This system is a {purpose_label} built with {lang_str}. "
                    f"It {arch_what}."
                )
            real_fw = [f for f in frameworks if f.lower() not in ("none", "unknown", "")]
            if real_fw:
                what_it_does += f" Key frameworks: {', '.join(real_fw[:3])}."
            what_it_does += " [DETERMINISTIC FALLBACK]"

        # Entrypoint for presentation script
        ep_path = ""
        primary_ep = entrypoint_data.get("primary_entrypoint")
        if primary_ep and isinstance(primary_ep, dict):
            ep_path = primary_ep.get("path", "")
        if not ep_path and flow_data.get("selected_entrypoint"):
            ep_path = flow_data["selected_entrypoint"]
        ep_name = ep_path.split("/")[-1] if ep_path else "the main entry file"

        # Flow summary for presentation script
        flow_summary = ""
        if flow_data and flow_data.get("paths"):
            nodes = flow_data["paths"][0].get("nodes", [])
            if len(nodes) >= 2:
                labels = [n.get("label", "") for n in nodes[:4]]
                flow_summary = " → ".join(labels)

        # Build Jarvis-mode presentation script
        # Rules: "This system..." not "This project is..."
        # Always mention: entry point, flow, architecture, limitation, conclusion
        script_parts: list[str] = []

        # 1. Opening — what the system is
        # Only mention framework if it's a real value (not "none")
        real_fw = [f for f in frameworks if f.lower() not in ("none", "unknown", "")]
        if real_fw:
            script_parts.append(
                f"This system is a {purpose_label} built with {lang_str}, "
                f"using {', '.join(real_fw[:2])} as the primary framework."
            )
        else:
            script_parts.append(
                f"This system is a {purpose_label} built with {lang_str}."
            )

        # 2. Entry point + static import chain (explicitly NOT labeled as runtime execution trace)
        if ep_name and ep_name != "the main entry file" and flow_summary:
            script_parts.append(
                f"Primary static entrypoint candidate is {ep_name}; the static import chain is: {flow_summary} (imports/structure only, not a runtime trace)."
            )
        elif ep_name and ep_name != "the main entry file":
            script_parts.append(
                f"Primary static entrypoint candidate is {ep_name} (not runtime-verified)."
            )
        elif flow_summary:
            script_parts.append(
                f"The primary static import chain is: {flow_summary} (not a runtime trace)."
            )

        # 3. Architecture
        script_parts.append(
            f"The architecture follows {arch_style.rstrip('.')} — "
            "indicating a structured flow of control across modules."
        )

        # ── Agent Analysis Block (deterministic, grounded in real data) ──────
        # Extracts signals from the same sources the agents use:
        #   Flow: flow_data confidence + basis
        #   Risk: hotspots (top risk + critical path presence)
        #   Test: file_rows test count + untested critical files
        analysis_lines: list[str] = []

        # Flow Agent signal
        flow_conf = flow_data.get("summary", {}).get("estimated_confidence", 0.0) if flow_data else 0.0
        flow_basis = flow_data.get("summary", {}).get("confidence_basis", "unknown") if flow_data else "unknown"
        flow_conf_pct = int(flow_conf * 100) if isinstance(flow_conf, float) else int(flow_conf)
        if flow_conf_pct >= 70:
            analysis_lines.append(
                f"Flow Agent: Execution flow is well-defined ({flow_conf_pct}% confidence, "
                f"{flow_basis.replace('_', ' ')}-based)."
            )
        else:
            analysis_lines.append(
                f"Flow Agent: Execution is inferred from {flow_basis.replace('_', ' ')} signals "
                f"({flow_conf_pct}% confidence) — re-index for better visibility."
            )

        # Risk Agent signal — use hotspots already in ctx
        hotspots_ctx = ctx.get("hotspots", [])
        if hotspots_ctx:
            top_risk = hotspots_ctx[0]
            top_name = top_risk.get("path", "").split("/")[-1]
            top_level = top_risk.get("risk_level", "medium")
            top_score = round(top_risk.get("risk_score", 0), 1)
            # Check if top risk file appears in the flow path
            flow_file_names: set[str] = set()
            if flow_data and flow_data.get("paths"):
                for node in flow_data["paths"][0].get("nodes", []):
                    flow_file_names.add(node.get("label", "").lower())
                    flow_file_names.add((node.get("path", "").split("/")[-1]).lower())
            on_critical_path = top_name.lower() in flow_file_names
            if on_critical_path:
                analysis_lines.append(
                    f"Risk Agent: {top_name} lies on the execution path with "
                    f"{top_level} risk (score: {top_score})."
                )
            else:
                analysis_lines.append(
                    f"Risk Agent: Highest risk observed in {top_name} "
                    f"({top_level}, score: {top_score})."
                )
        else:
            analysis_lines.append("Risk Agent: No significant risk hotspots detected.")

        # Test Agent signal — count test files from file_rows
        file_rows_ctx = ctx.get("file_rows", [])
        test_file_count = sum(
            1 for row in file_rows_ctx
            if row[7]  # is_test column (index 7)
        )
        from app.agents.test_agent import _is_test_file as _is_repo_test_file

        detected_test_files = [
            row[0] for row in file_rows_ctx
            if (not row[5] and not row[6]) and (bool(row[7]) or _is_repo_test_file(str(row[0] or "")))
        ]
        test_file_count = len(detected_test_files)
        source_file_count = sum(
            1 for row in file_rows_ctx
            if not row[5] and not row[6] and not row[7] and not _is_repo_test_file(str(row[0] or ""))
        )
        if test_file_count == 0:
            analysis_lines.append(
                "Test Agent: No test files detected using standard naming conventions. Code coverage is not measured (static analysis only)."
            )
        else:
            test_ratio_pct = int(test_file_count / max(test_file_count + source_file_count, 1) * 100)
            analysis_lines.append(
                f"Test Agent: {test_file_count} test file(s) detected across {source_file_count} source file(s) "
                f"({test_ratio_pct}% test-file ratio). Runtime code coverage: not measured (static analysis only)."
            )

        # Build the analysis block (max 4 bullets, always present)
        analysis_bullets = "\n".join(f"• {line}" for line in analysis_lines[:4])
        analysis_block = f"\n\n🧠 Analysis:\n{analysis_bullets}"

        # 4. Inject analysis block before limitation sentence
        script_parts.append(analysis_block)

        # 5. Limitation (honest, analytical)
        script_parts.append(
            "Execution visibility is derived from static analysis signals, "
            "and runtime behavior is partially inferred."
        )

        # 6. Conclusion
        has_tests = test_file_count > 0
        flow_ok = flow_conf_pct >= 60
        if has_tests and flow_ok:
            script_parts.append(
                "Overall, the system is functional and shows signs of production readiness, "
                "though runtime validation is recommended."
            )
        else:
            script_parts.append(
                "Overall, the system is functional but requires validation through "
                "testing and runtime tracing for higher reliability."
            )

        # Confidence
        top_arch = archetypes[0] if archetypes else {}
        confidence = top_arch.get("confidence", "low")
        evidence = top_arch.get("evidence", [])

        # Join script parts — prose parts join with space, analysis block preserves newlines
        # Split into: prose_before, analysis_block, prose_after
        prose_before = [p for p in script_parts if not p.startswith("\n\n🧠")]
        analysis_parts = [p for p in script_parts if p.startswith("\n\n🧠")]
        # prose_after = limitation + conclusion (last 2 items after analysis)
        # Rebuild: find where analysis block was inserted
        analysis_idx = next((i for i, p in enumerate(script_parts) if p.startswith("\n\n🧠")), -1)
        if analysis_idx >= 0:
            prose_before_parts = script_parts[:analysis_idx]
            prose_after_parts = script_parts[analysis_idx + 1:]
            presentation_script = (
                " ".join(prose_before_parts)
                + analysis_parts[0]
                + "\n\n"
                + " ".join(prose_after_parts)
            ).strip()
        else:
            presentation_script = " ".join(script_parts)

        return {
            "title": f"{repo_name} — Architecture Overview",
            "what_it_does": what_it_does,
            "architecture_style": arch_style,
            "primary_language": langs[0] if langs else "unknown",
            "detected_languages": langs[:5],
            "frameworks": frameworks[:4],
            "project_type": purpose_label,
            "archetype": primary_arch,
            "archetype_confidence": confidence,
            "archetype_evidence": evidence[:3],
            "presentation_script": presentation_script,
            "entrypoint_file": ep_name,
            "main_flow_summary": flow_summary,
        }


    def _build_modules(self, ctx: dict) -> list[dict]:
        file_rows = ctx["file_rows"]
        archetype = ctx["archetype_data"].get("primary_archetype", "generic_codebase")

        # Role-aware directory descriptions
        _DIR_META = {
            "api":        ("Routes / API Layer",       "Defines HTTP endpoints and request routing.", "Handles incoming requests and dispatches to services."),
            "routes":     ("Routes / API Layer",       "HTTP route definitions and request handlers.", "Entry point for all API requests."),
            "routers":    ("Routes / API Layer",       "FastAPI/Express router definitions.", "Organizes API endpoints by feature domain."),
            "controllers":("Controller Layer",         "Request controllers and response orchestration.", "Bridges HTTP requests to business logic."),
            "handlers":   ("Request Handlers",         "Event and request handler functions.", "Processes incoming events and API calls."),
            "services":   ("Service / Business Logic", "Core business logic and use-case implementations.", "Where the main application logic lives."),
            "service":    ("Service / Business Logic", "Core business logic and use-case implementations.", "Where the main application logic lives."),
            "models":     ("Data Models / Schemas",    "Database models and data validation schemas.", "Defines the data structures used throughout the app."),
            "schemas":    ("Data Schemas",             "Pydantic/Zod validation schemas.", "Ensures data integrity at API boundaries."),
            "db":         ("Database Layer",           "Database session management and ORM setup.", "Manages persistence and data access."),
            "database":   ("Database Layer",           "Database configuration and query helpers.", "Manages persistence and data access."),
            "workers":    ("Background Workers",       "Async task workers and job processing.", "Handles long-running tasks outside the request cycle."),
            "tasks":      ("Background Tasks",         "Celery/queue task definitions.", "Processes jobs asynchronously."),
            "frontend":   ("Frontend / UI",            "React/Vue/Next.js UI components and pages.", "Delivers the user-facing interface."),
            "web":        ("Frontend / UI",            "Web frontend application.", "Delivers the user-facing interface."),
            "components": ("UI Components",            "Reusable UI component library.", "Building blocks of the user interface."),
            "pages":      ("Application Pages",        "Route-level page components.", "Top-level views rendered for each route."),
            "app":        ("Application Core",         "Core application setup and configuration.", "Bootstraps the application and wires dependencies."),
            "src":        ("Source Code",              "Primary application source.", "Main codebase entry point."),
            "core":       ("Core Framework",           "Foundational utilities and shared infrastructure.", "Provides cross-cutting concerns like config and logging."),
            "utils":      ("Utilities",                "Shared helper functions and utilities.", "Reusable code used across multiple modules."),
            "lib":        ("Shared Library",           "Shared library code.", "Common utilities and abstractions."),
            "config":     ("Configuration",            "Application configuration and environment settings.", "Controls runtime behavior via environment variables."),
            "tests":      ("Test Suite",               "Automated test files detected (runtime coverage not measured).", "Validates correctness of core functionality."),
            "test":       ("Test Suite",               "Automated test files detected (runtime coverage not measured).", "Validates correctness of core functionality."),
            "scripts":    ("Scripts / Tooling",        "Development and deployment utility scripts.", "Automates common development tasks."),
            "infra":      ("Infrastructure",           "Docker, CI/CD, and deployment configuration.", "Manages containerization and deployment."),
            "middleware":  ("Middleware",              "Request/response middleware pipeline.", "Intercepts requests for auth, logging, and transformation."),
            "embeddings": ("Embeddings / ML",          "Vector embedding generation and storage.", "Powers semantic search and similarity features."),
            "parsers":    ("Code Parsers",             "AST and code structure extraction.", "Extracts symbols and relationships from source files."),
            "graph":      ("Graph Engine",             "Dependency graph construction and traversal.", "Maps file relationships for impact analysis."),
            "llm":        ("LLM Integration",          "Language model provider abstractions.", "Connects to AI APIs for generation and analysis."),
            "analyzers":  ("Code Analyzers",           "Intelligence extraction and analysis services.", "Derives insights from indexed code."),
            "scoring":    ("Scoring Engine",           "Risk and importance scoring algorithms.", "Quantifies file risk and architectural centrality."),
        }

        dir_files: dict[str, list] = defaultdict(list)
        for fid, path, lang, kind, lc, is_gen, is_vendor, is_test in file_rows:
            if is_gen or is_vendor:
                continue
            parts = path.replace("\\", "/").split("/")
            top = parts[0] if len(parts) > 1 else "root"
            dir_files[top].append(path)

        # Score directories by file count + whether they have a known role
        modules = []
        seen: set[str] = set()
        for dir_name, paths in sorted(dir_files.items(), key=lambda x: -len(x[1])):
            if dir_name in seen or dir_name in ("root", ".github", ".vscode", ".idea"):
                continue
            seen.add(dir_name)
            key = dir_name.lower()
            meta = _DIR_META.get(key)
            if meta:
                label, desc, what_to_say = meta
            else:
                label = dir_name.replace("_", " ").replace("-", " ").title()
                desc = f"Contains {len(paths)} files."
                what_to_say = f"This module contains {len(paths)} files."

            # Pick representative files (prefer source, not test/config)
            source_paths = [p for p in paths if not any(t in p.lower() for t in ("test", "spec", "__pycache__", ".pyc"))]
            key_paths = sorted(source_paths or paths, key=len)[:3]

            modules.append({
                "name": label,
                "directory": dir_name,
                "description": desc,
                "what_to_say": what_to_say,
                "file_count": len(paths),
                "key_paths": key_paths,
                "layer": self._classify_layer(dir_name),
            })
            if len(modules) >= 10:
                break

        # Sort by layer order for presentation
        _LAYER_ORDER = {"entry": 0, "api": 1, "service": 2, "data": 3, "frontend": 4, "infra": 5, "test": 6, "other": 7}
        modules.sort(key=lambda m: _LAYER_ORDER.get(m["layer"], 7))
        return modules

    def _classify_layer(self, dir_name: str) -> str:
        d = dir_name.lower()
        if d in ("app", "src", "main", "cmd", "bin"):
            return "entry"
        if any(k in d for k in ("api", "route", "router", "controller", "handler", "endpoint", "view")):
            return "api"
        if any(k in d for k in ("service", "business", "usecase", "logic", "manager")):
            return "service"
        if any(k in d for k in ("model", "schema", "db", "database", "orm", "entity", "repo", "store")):
            return "data"
        if any(k in d for k in ("frontend", "web", "ui", "component", "page", "client")):
            return "frontend"
        if any(k in d for k in ("infra", "docker", "deploy", "config", "scripts", "worker", "task", "celery")):
            return "infra"
        if any(k in d for k in ("test", "spec", "fixture")):
            return "test"
        return "other"


    def _build_workflows(self, repository: Repository, ctx: dict) -> list[dict]:
        flow_data = ctx["flow_data"]
        scored = ctx["scored_files"]
        archetype = ctx["archetype_data"].get("primary_archetype", "generic_codebase")
        repo_id = repository.id

        workflows = []

        # Workflow 1: Primary execution flow from topology
        if flow_data and flow_data.get("paths"):
            path0 = flow_data["paths"][0]
            nodes = path0.get("nodes", [])
            ep = flow_data.get("selected_entrypoint", "")
            if nodes and ep:
                steps = []
                for i, n in enumerate(nodes[:6]):
                    label = n.get("label", "?")
                    role = n.get("type", "module")
                    role_desc = {
                        "route_handler": "handles the incoming request",
                        "service": "applies business logic",
                        "repository": "queries the database",
                        "model": "validates / structures data",
                        "middleware": "pre-processes the request",
                        "module": "processes the request",
                        "config": "provides configuration",
                        "utility": "provides helper functions",
                    }.get(role, "processes the request")
                    steps.append(f"{label} — {role_desc}")
                related = [n.get("path", "") for n in nodes[:5] if n.get("path")]
                conf = round(flow_data.get("summary", {}).get("estimated_confidence", 0.5), 2)
                workflows.append({
                    "name": "Primary Execution Flow",
                    "trigger": f"Application starts at {ep.split('/')[-1]}",
                    "why_it_matters": "This is the main path through the application — understanding it gives you the full picture of how the system works.",
                    "steps": steps,
                    "related_paths": related,
                    "confidence": conf,
                    "flow_link": f"/repos/{repo_id}/flows?mode=primary",
                })

        # Workflow 2: API request handling
        route_files = [f for f in scored if any(
            kw in f["path"].lower() for kw in ("route", "router", "api", "endpoint", "handler", "controller")
        ) and not f["is_test"]][:3]
        service_files = [f for f in scored if any(
            kw in f["path"].lower() for kw in ("service", "business", "usecase", "manager")
        ) and not f["is_test"]][:2]
        model_files = [f for f in scored if any(
            kw in f["path"].lower() for kw in ("model", "schema", "entity", "orm")
        ) and not f["is_test"]][:2]

        if route_files or service_files:
            steps = []
            if route_files:
                steps.append(f"Client sends request → {route_files[0]['path'].split('/')[-1]} receives it")
            if service_files:
                steps.append(f"Route delegates to {service_files[0]['path'].split('/')[-1]} for business logic")
            if model_files:
                steps.append(f"Service uses {model_files[0]['path'].split('/')[-1]} to validate / persist data")
            steps.append("Response is serialized and returned to the client")
            related = [f["path"] for f in (route_files + service_files + model_files)[:4]]
            workflows.append({
                "name": "API Request Handling",
                "trigger": "Client sends an HTTP request to an API endpoint",
                "why_it_matters": "This pattern shows the layered architecture — each layer has a single responsibility, making the code maintainable and testable.",
                "steps": steps,
                "related_paths": related,
                "confidence": 0.80,
                "flow_link": f"/repos/{repo_id}/flows?mode=route",
            })

        # Workflow 3: Data / model interaction
        if model_files and service_files:
            steps = [
                f"Service layer calls {model_files[0]['path'].split('/')[-1]} to access data",
                "Data is validated against schema definitions",
                "Results are returned up the call chain",
                "Response is formatted and sent to the client",
            ]
            workflows.append({
                "name": "Data Model Interaction",
                "trigger": "Any operation that reads or writes persistent data",
                "why_it_matters": "The data layer is the foundation of the application — understanding it reveals how state is managed and persisted.",
                "steps": steps,
                "related_paths": [f["path"] for f in (model_files + service_files)[:4]],
                "confidence": 0.70,
                "flow_link": None,
            })

        # Workflow 4: Background / async processing (if workers exist)
        worker_files = [f for f in scored if any(
            kw in f["path"].lower() for kw in ("worker", "task", "celery", "job", "queue", "background")
        ) and not f["is_test"]][:3]
        if worker_files:
            steps = [
                "A trigger event (API call, schedule, or webhook) enqueues a task",
                f"{worker_files[0]['path'].split('/')[-1]} picks up the task from the queue",
                "Task executes independently of the HTTP request cycle",
                "Result is stored or a notification is sent",
            ]
            workflows.append({
                "name": "Background Task Processing",
                "trigger": "API call, scheduled job, or webhook event",
                "why_it_matters": "Async processing prevents slow operations from blocking API responses — a key scalability pattern.",
                "steps": steps,
                "related_paths": [f["path"] for f in worker_files[:3]],
                "confidence": 0.75,
                "flow_link": None,
            })

        return workflows[:4]


    def _build_hotspots(self, hotspots: list[dict], scored: list[dict]) -> list[dict]:
        result = []

        def _impact_label(risk_score: float) -> str:
            if risk_score >= 0.7: return "High Impact"
            if risk_score >= 0.4: return "Medium Impact"
            return "Core Dependency"

        def _teacher_explanation(h: dict) -> str:
            inbound = h.get("inbound_dependencies", 0)
            symbols = h.get("symbol_count", 0)
            fname = h.get("path", "").split("/")[-1]
            parts = []
            if inbound >= 10:
                parts.append(f"{fname} is imported by {inbound} other files")
            elif inbound >= 5:
                parts.append(f"{fname} is used by {inbound} modules")
            if symbols >= 10:
                parts.append(f"defines {symbols} symbols")
            elif symbols >= 5:
                parts.append(f"contains {symbols} key definitions")
            if not parts:
                parts.append(f"{fname} sits at a critical junction in the codebase")
            explanation = "This file is important because " + " and ".join(parts) + ". "
            explanation += "Changes here can ripple through multiple workflows."
            return explanation

        def _change_impact(h: dict) -> str:
            inbound = h.get("inbound_dependencies", 0)
            if inbound >= 10:
                return f"Changing this file could break {inbound} dependent modules — requires careful testing."
            if inbound >= 5:
                return f"Changes affect {inbound} dependent files — regression testing recommended."
            return "Changes here should be reviewed carefully due to central role."

        for h in hotspots[:5]:
            result.append({
                "path": h.get("path", ""),
                "filename": h.get("path", "").split("/")[-1],
                "reason": self._hotspot_reason(h),
                "teacher_explanation": _teacher_explanation(h),
                "change_impact": _change_impact(h),
                "impact_label": _impact_label(h.get("risk_score", 0)),
                "risk_score": round(h.get("risk_score", 0), 2),
                "risk_level": h.get("risk_level", "medium"),
                "symbol_count": h.get("symbol_count", 0),
                "inbound_dependencies": h.get("inbound_dependencies", 0),
            })

        # Fallback from scored files
        if not result:
            for f in scored[:5]:
                if f["inbound"] > 2 or f["symbols"] > 5:
                    fname = f["path"].split("/")[-1]
                    result.append({
                        "path": f["path"],
                        "filename": fname,
                        "reason": f"High connectivity: {f['inbound']} inbound deps, {f['symbols']} symbols.",
                        "teacher_explanation": f"{fname} is used by {f['inbound']} other files and defines {f['symbols']} symbols — a central module.",
                        "change_impact": "Changes here affect multiple dependent modules.",
                        "impact_label": "Core Dependency",
                        "risk_score": round(min(f["score"] / 100.0, 1.0), 2),
                        "risk_level": "medium",
                        "symbol_count": f["symbols"],
                        "inbound_dependencies": f["inbound"],
                    })
                if len(result) >= 5:
                    break

        return result

    def _build_starting_points(self, scored: list[dict], entrypoint_data: dict, canonical_intel: dict | None = None) -> list[dict]:
        from app.parsers.file_classifier import classify_source_role

        result = []
        seen: set[str] = set()

        # Step 1: Primary production entrypoint (never debug scripts, logs, or JSON artifacts)
        primary_ep = entrypoint_data.get("primary_entrypoint")
        if primary_ep and isinstance(primary_ep, dict):
            path = primary_ep.get("path", "")
            if path and path not in seen and classify_source_role(path) in ("production", "script"):
                seen.add(path)
                result.append({
                    "path": path,
                    "filename": path.split("/")[-1],
                    "step": 1,
                    "step_label": "Start Here",
                    "reason": "This is the verified production entrypoint — reading it shows how the application bootstraps and wires its components.",
                    "deep_link_type": "flow",
                })

        # Step 2: Real API route declaration file (never substring-matching e.g. model_router.py!)
        api_route_files = []
        if canonical_intel:
            api_route_files = [r["file_path"] for r in (canonical_intel.get("routes", {}).get("backend_routes") or [])]
        for rpath in api_route_files:
            if rpath and rpath not in seen:
                seen.add(rpath)
                result.append({
                    "path": rpath,
                    "filename": rpath.split("/")[-1],
                    "step": 2,
                    "step_label": "Understand the API",
                    "reason": "This file declares the backend API routes — it shows what the application exposes and how requests are handled.",
                    "deep_link_type": "flow",
                })
                break
        if not any(item["step"] == 2 for item in result):
            for f in scored:
                if f["is_test"] or f["path"] in seen or classify_source_role(f["path"]) != "production":
                    continue
                if re.search(r"(?:^|/)(?:routes?|api|endpoints?|controllers?)\.(?:py|ts|tsx|js|go|java)$", f["path"].lower()):
                    seen.add(f["path"])
                    result.append({
                        "path": f["path"],
                        "filename": f["path"].split("/")[-1],
                        "step": 2,
                        "step_label": "Understand the API",
                        "reason": "This file defines the API or routing surface.",
                        "deep_link_type": "flow",
                    })
                    break

        # Step 3: Core service
        for f in scored:
            if f["is_test"] or f["path"] in seen:
                continue
            if any(kw in f["path"].lower() for kw in ("service", "business", "usecase", "manager")) and f["file_kind"] == "source":
                seen.add(f["path"])
                result.append({
                    "path": f["path"],
                    "filename": f["path"].split("/")[-1],
                    "step": 3,
                    "step_label": "Follow the Business Logic",
                    "reason": "This service file contains the core business logic — it shows how the application processes requests and makes decisions.",
                    "deep_link_type": "flow",
                })
                break

        # Step 4: Data model
        for f in scored:
            if f["is_test"] or f["path"] in seen:
                continue
            if any(kw in f["path"].lower() for kw in ("model", "schema", "entity", "orm")) and f["file_kind"] == "source":
                seen.add(f["path"])
                result.append({
                    "path": f["path"],
                    "filename": f["path"].split("/")[-1],
                    "step": 4,
                    "step_label": "Inspect the Data Layer",
                    "reason": "This model/schema file defines the data structures — understanding it reveals how the application stores and validates information.",
                    "deep_link_type": "files",
                })
                break

        # Step 5: Hotspot / integration
        for f in scored:
            if f["is_test"] or f["path"] in seen:
                continue
            if f["inbound"] >= 5 and f["file_kind"] == "source":
                seen.add(f["path"])
                result.append({
                    "path": f["path"],
                    "filename": f["path"].split("/")[-1],
                    "step": 5,
                    "step_label": "Review the Hotspot",
                    "reason": f"This file is imported by {f['inbound']} other modules — it's a central dependency worth understanding before making changes.",
                    "deep_link_type": "graph",
                })
                break

        # Fill remaining steps from top scored files
        step = len(result) + 1
        for f in scored:
            if f["is_test"] or f["path"] in seen:
                continue
            if f["file_kind"] in ("source", "config") and step <= 8:
                seen.add(f["path"])
                result.append({
                    "path": f["path"],
                    "filename": f["path"].split("/")[-1],
                    "step": step,
                    "step_label": "Explore Further",
                    "reason": f"High-importance file with {f['symbols']} symbols and {f['inbound']} inbound dependencies.",
                    "deep_link_type": "files",
                })
                step += 1
            if len(result) >= 8:
                break

        return result[:8]


    def _build_viva_questions(self, repository: Repository, ctx: dict, summary: dict) -> list[dict]:
        archetype = ctx["archetype_data"].get("primary_archetype", "generic_codebase")
        langs = ctx["languages"]
        scored = ctx["scored_files"]
        hotspots = ctx["hotspots"]
        modules = ctx.get("_modules_cache", [])
        frameworks = ctx["frameworks"]

        repo_name = repository.name or repository.repo_url.split("/")[-1]
        lang_str = " and ".join(langs[:2]) if langs else "the detected language"
        fw_str = ", ".join(frameworks[:2]) if frameworks else lang_str
        purpose = summary.get("project_type", "software project")
        arch_style = summary.get("architecture_style", "a layered architecture")
        total_files = ctx["total_files"]
        ep_file = summary.get("entrypoint_file", "the main entry file")
        flow_summary = summary.get("main_flow_summary", "")

        top_hotspot = hotspots[0]["path"].split("/")[-1] if hotspots else "core service files"
        top_hotspot_reason = hotspots[0].get("reason", "high connectivity") if hotspots else "high connectivity"
        inbound_count = hotspots[0].get("inbound_dependencies", 0) if hotspots else 0

        # Count architectural signals
        has_routes = any(any(kw in f["path"].lower() for kw in ("route", "api", "endpoint")) for f in scored[:20])
        has_services = any(any(kw in f["path"].lower() for kw in ("service", "business")) for f in scored[:20])
        has_models = any(any(kw in f["path"].lower() for kw in ("model", "schema", "entity")) for f in scored[:20])
        has_workers = any(any(kw in f["path"].lower() for kw in ("worker", "celery", "task")) for f in scored[:20])
        has_tests = any(f["is_test"] for f in scored[:30])
        has_frontend = any(any(kw in f["path"].lower() for kw in ("frontend", "component", "page", ".tsx", ".jsx")) for f in scored[:30])
        has_ml = any(any(kw in f["path"].lower() for kw in ("model", "train", "predict", "embed", "vector")) for f in scored[:30])
        has_graph = any(any(kw in f["path"].lower() for kw in ("graph", "edge", "node", "dependency")) for f in scored[:30])

        questions = []

        # --- Core questions (always present) ---
        questions.append({
            "question": f"What problem does {repo_name} solve?",
            "category": "purpose",
            "short_answer": f"{repo_name} is a {purpose} that {summary.get('what_it_does', 'solves a specific domain problem')}",
            "long_answer": (
                f"{repo_name} addresses the challenge of {purpose.lower()} by providing a structured, "
                f"{'multi-layer' if has_routes and has_services else 'modular'} solution built with {lang_str}. "
                f"The system contains {total_files} indexed files organized into distinct layers. "
                f"{'It exposes an API layer for client interaction, ' if has_routes else ''}"
                f"{'processes requests through a service layer, ' if has_services else ''}"
                f"{'and persists data through a model layer.' if has_models else 'and handles the core domain logic.'}"
            ),
        })

        questions.append({
            "question": f"Describe the architecture of {repo_name}.",
            "category": "architecture",
            "short_answer": arch_style,
            "long_answer": (
                f"The architecture follows {arch_style.lower()} "
                f"{'The API layer receives requests and delegates to service classes. ' if has_routes and has_services else ''}"
                f"{'Service classes contain business logic and interact with data models. ' if has_services and has_models else ''}"
                f"{'Background workers handle async tasks outside the request cycle. ' if has_workers else ''}"
                f"{'A frontend layer communicates with the backend via API calls. ' if has_frontend else ''}"
                f"This separation of concerns makes the codebase maintainable and testable."
            ),
        })

        questions.append({
            "question": f"Why did you choose {fw_str if fw_str else lang_str} for this project?",
            "category": "tech_stack",
            "short_answer": f"The repository uses {fw_str or lang_str}, but does not explicitly document the design motivation for this choice.",
            "long_answer": (
                f"The repository contains evidence of {fw_str or lang_str} in its configuration and imports. "
                f"However, there is no explicit documentation (such as Architecture Decision Records or README motivations) "
                f"explaining exactly why this stack was chosen over alternatives. "
                f"It is a common choice for a {purpose}, but the specific design intent is not documented."
            ),
        })

        questions.append({
            "question": f"Walk me through what happens when a user interacts with {repo_name}.",
            "category": "execution_flow",
            "short_answer": f"Execution starts at {ep_file}{', flows through ' + flow_summary if flow_summary else ''}.",
            "long_answer": (
                f"The detected application entry point is {ep_file}. "
                f"{'When a request arrives, it is routed to the appropriate handler. ' if has_routes else ''}"
                f"{'The handler delegates to a service class. ' if has_services else ''}"
                f"{'The service interacts with data models. ' if has_models else ''}"
                f"{'Background tasks are offloaded to workers. ' if has_workers else ''}"
                f"{'The response is returned to the client.' if has_routes else 'The result is returned to the caller.'}"
                + (f" Main flow: {flow_summary}." if flow_summary else "")
            ),
        })

        questions.append({
            "question": f"What is the most critical file in {repo_name} and why?",
            "category": "hotspot",
            "short_answer": f"{top_hotspot} — it is a central dependency with {top_hotspot_reason.lower()}.",
            "long_answer": (
                f"Based on static dependency graph analysis, {top_hotspot} is the highest-risk file in the codebase. "
                f"{'It is imported by ' + str(inbound_count) + ' other modules, ' if inbound_count > 0 else ''}"
                f"making it a central dependency. "
                f"Changes to this file can propagate through multiple workflows."
            ),
        })

        questions.append({
            "question": f"How does {repo_name} handle errors and edge cases?",
            "category": "reliability",
            "short_answer": "The repository does not contain a single centralized error-handling strategy that can be deterministically identified.",
            "long_answer": (
                f"Without retrieving specific error-handling implementations or middleware patterns, "
                f"the repository does not provide enough surface-level evidence to confidently summarize a global error handling strategy. "
                f"You would need to inspect specific service layers or API controllers to understand how edge cases are managed."
            ),
        })

        questions.append({
            "question": f"How would you test {repo_name}?",
            "category": "testing",
            "short_answer": f"{'The project includes test files.' if has_tests else 'The repository does not appear to contain test files.'}",
            "long_answer": (
                f"{'The repository includes automated test files that validate its functionality. ' if has_tests else 'There is no obvious test suite (such as a tests/ directory) detected in the repository structure. '}"
                f"A standard strategy for a {purpose} would involve testing the most critical paths, "
                f"such as the hotspot file {top_hotspot}, since it has the highest impact on the system."
            ),
        })

        questions.append({
            "question": f"How would you scale {repo_name} to handle more load?",
            "category": "scalability",
            "short_answer": "The repository does not contain explicit architectural documentation regarding its scalability strategy.",
            "long_answer": (
                f"There is no definitive evidence (such as load balancing configuration, container orchestration manifests, or architectural documents) "
                f"that explicitly defines how this project scales. "
                f"If deployed as a stateless {purpose}, horizontal scaling could be considered as an architectural recommendation, "
                f"but that would be an improvement rather than a confirmed existing feature."
            ),
        })

        # --- Architecture-specific questions ---
        if has_routes and has_services and has_models:
            questions.append({
                "question": f"How does {repo_name} differ from a basic CRUD application?",
                "category": "non_trivial",
                "short_answer": f"It goes beyond CRUD by adding {'async processing, ' if has_workers else ''}{'ML/AI capabilities, ' if has_ml else ''}{'graph-based analysis, ' if has_graph else ''}a layered service architecture.",
                "long_answer": (
                    f"A basic CRUD app simply reads and writes data. {repo_name} adds: "
                    f"{'(1) A service layer with business logic that goes beyond simple data access. ' if has_services else ''}"
                    f"{'(2) Async background processing for non-blocking operations. ' if has_workers else ''}"
                    f"{'(3) ML/AI-powered features for intelligent analysis. ' if has_ml else ''}"
                    f"{'(4) Graph-based dependency analysis for structural insights. ' if has_graph else ''}"
                    f"(5) A layered architecture with clear separation of concerns. "
                    f"These additions make it a production-grade system, not just a data store."
                ),
            })

        if has_ml or has_graph:
            questions.append({
                "question": f"What is the most technically non-trivial part of {repo_name}?",
                "category": "non_trivial",
                "short_answer": f"{'The ML/embedding pipeline' if has_ml else 'The graph-based dependency analysis'} is the most technically complex component.",
                "long_answer": (
                    f"{'The embedding and semantic search pipeline requires vector mathematics, model inference, and efficient similarity search — significantly more complex than traditional keyword search. ' if has_ml else ''}"
                    f"{'The dependency graph construction requires AST parsing, edge resolution, and graph traversal algorithms. ' if has_graph else ''}"
                    f"These components require understanding of {'information retrieval, ' if has_ml else ''}{'graph theory, ' if has_graph else ''}and software architecture analysis."
                ),
            })

        # --- Defense questions (critical for viva) ---
        questions.append({
            "question": f"What is your actual contribution in {repo_name}? What did you build vs. use off-the-shelf?",
            "category": "defense",
            "short_answer": f"The core contribution is the {purpose} architecture, the integration of components, and the domain-specific logic.",
            "long_answer": (
                f"The project uses established frameworks ({fw_str or lang_str}) for infrastructure, "
                f"but the core contribution is: "
                f"(1) The domain-specific architecture and design decisions. "
                f"(2) The integration of {total_files} files into a cohesive system. "
                f"{'(3) The custom service layer implementing business logic not available in any library. ' if has_services else ''}"
                f"{'(4) The ML pipeline configuration and fine-tuning for this specific use case. ' if has_ml else ''}"
                f"Using frameworks is standard engineering practice — the value is in how they are composed and extended."
            ),
        })

        questions.append({
            "question": f"What are the known limitations of {repo_name}?",
            "category": "defense",
            "short_answer": "Limitations include dependency on external services, processing time for large inputs, and heuristic-based analysis accuracy.",
            "long_answer": (
                f"Honest limitations of {repo_name}: "
                f"(1) Analysis quality depends on code being properly indexed — sparse or incomplete indexing reduces accuracy. "
                f"{'(2) LLM-enhanced features require API keys and may have rate limits or costs. ' if has_ml else ''}"
                f"(3) Heuristic-based inference may misclassify unusual project structures. "
                f"(4) Large inputs may have longer processing times. "
                f"(5) The system is designed for {purpose} use cases — it may not generalize to all domains without modification."
            ),
        })

        if has_ml:
            questions.append({
                "question": "How does this project avoid hallucination or incorrect AI outputs?",
                "category": "defense",
                "short_answer": "All AI outputs are grounded in actual repository data — the system never invents files, symbols, or relationships.",
                "long_answer": (
                    "Hallucination is prevented through: "
                    "(1) Retrieval-Augmented Generation (RAG) — the LLM only answers based on retrieved repository evidence. "
                    "(2) Deterministic fallback — if the LLM is unavailable or produces empty output, the system falls back to heuristic analysis. "
                    "(3) Citation tracking — every answer includes file paths and line numbers as evidence. "
                    "(4) Confidence scoring — low-confidence outputs are clearly labeled. "
                    "The system is designed to say 'I don't know' rather than fabricate an answer."
                ),
            })

        return questions[:14]


    def _build_impressive(self, repository: Repository, ctx: dict, summary: dict) -> dict:
        """Build 'What makes this project impressive' section."""
        scored = ctx["scored_files"]
        archetype = ctx["archetype_data"].get("primary_archetype", "generic_codebase")
        total_files = ctx["total_files"]
        hotspots = ctx["hotspots"]
        frameworks = ctx["frameworks"]
        langs = ctx["languages"]

        points = []

        # Multi-layer architecture
        has_routes = any(any(kw in f["path"].lower() for kw in ("route", "api", "endpoint")) for f in scored[:20])
        has_services = any(any(kw in f["path"].lower() for kw in ("service", "business")) for f in scored[:20])
        has_models = any(any(kw in f["path"].lower() for kw in ("model", "schema", "entity")) for f in scored[:20])
        has_workers = any(any(kw in f["path"].lower() for kw in ("worker", "celery", "task")) for f in scored[:20])
        has_frontend = any(any(kw in f["path"].lower() for kw in ("frontend", "component", "page")) for f in scored[:30])
        has_ml = any(any(kw in f["path"].lower() for kw in ("embed", "vector", "model", "train", "predict")) for f in scored[:30])
        has_graph = any(any(kw in f["path"].lower() for kw in ("graph", "edge", "node", "dependency")) for f in scored[:30])
        has_tests = any(f["is_test"] for f in scored[:30])

        layer_count = sum([has_routes, has_services, has_models, has_workers, has_frontend])
        if layer_count >= 3:
            points.append(f"Multi-layer architecture with {layer_count} distinct layers — not a simple script or single-file app.")

        if has_frontend and (has_routes or has_services):
            points.append("Full-stack integration — frontend and backend communicate through a structured API layer.")

        if has_workers:
            points.append("Async background processing — long-running tasks are offloaded to workers, keeping the API responsive.")

        if has_ml:
            points.append("ML/AI integration — uses embeddings or model inference for intelligent, non-deterministic features.")

        if has_graph:
            points.append("Graph-based analysis — dependency relationships are modeled as a graph, enabling impact analysis and structural insights.")

        if total_files >= 100:
            points.append(f"Non-trivial scale — {total_files} indexed files with cross-module dependencies, not a toy project.")
        elif total_files >= 30:
            points.append(f"Structured codebase — {total_files} files organized into a coherent architecture.")

        if hotspots and hotspots[0].get("inbound_dependencies", 0) >= 5:
            points.append(f"Complex dependency structure — {hotspots[0]['path'].split('/')[-1]} alone is imported by {hotspots[0]['inbound_dependencies']} modules.")

        if has_tests:
            points.append("Automated test suite detected — the project includes test files (runtime code coverage not measured).")

        if len(frameworks) >= 2:
            points.append(f"Multi-framework integration — combines {', '.join(frameworks[:3])} into a cohesive system.")

        if not points:
            points.append(f"Structured {archetype.replace('_', ' ')} with clear separation of concerns.")
            points.append(f"Built with {' and '.join(langs[:2]) if langs else 'modern technologies'}.")

        return {
            "headline": "Why This Is Not a Basic Project",
            "points": points[:5],
        }

    # ------------------------------------------------------------------ #
    # LLM enhancement                                                      #
    # ------------------------------------------------------------------ #

    def _enhance_with_llm(self, provider, repository, ctx, summary, modules, workflows, hotspots, starting_points) -> dict | None:
        langs = ctx["languages"]
        archetype = ctx["archetype_data"].get("primary_archetype", "generic_codebase")
        total_files = ctx["total_files"]
        repo_name = repository.name or repository.repo_url.split("/")[-1]
        frameworks = ctx["frameworks"]

        from app.services.rag_service import RAGService
        from app.services.claim_verifier import ClaimVerifier
        rag_service = RAGService(self.db)
        claim_verifier = ClaimVerifier(self.db)
        
        # We start with the deterministic questions which have safe defaults.
        # But we will use RAG to try to answer the core architecture/tech stack questions 
        # accurately. We will NOT bulk generate all questions with a generic prompt.
        viva_questions = self._build_viva_questions(repository, ctx, summary)
        
        # We will only enhance a few critical questions with RAG to avoid massive latency,
        # or we enhance all of them but we do it safely.
        # For simplicity and accuracy, let's enhance them all using RAG sequentially.
        # Enhance up to 2 high-value questions within a strict time budget so
        # /guided-demo/generate always finishes promptly without timing out the UI.
        import time as _time
        _llm_deadline = _time.monotonic() + 25.0
        _enhanced_count = 0
        enhanced_questions = []
        for q in viva_questions:
            if (
                q["category"] in ["purpose", "defense", "non_trivial", "hotspot"]
                or _enhanced_count >= 2
                or _time.monotonic() >= _llm_deadline
            ):
                enhanced_questions.append(q)
                continue
            _enhanced_count += 1
                
            try:
                # 1. Question-Specific Retrieval (RAG)
                rag_result = rag_service.ask_repo(
                    repository_id=repository.id,
                    question=q["question"],
                    top_k=5
                )
                
                # 2. Extract evidence used by RAG
                evidence = ""
                for citation in rag_result.get("citations", []):
                    evidence += f"File: {citation.get('file_path')}\n{citation.get('snippet', '')}\n\n"
                    
                raw_answer = rag_result.get("answer", "")
                if not raw_answer or raw_answer.startswith("Question cannot"):
                    enhanced_questions.append(q)
                    continue

                # 3. Post-Generation Claim Verification
                verified_data = claim_verifier.verify_and_rewrite(
                    question=q["question"], 
                    answer=raw_answer, 
                    evidence=evidence
                )
                
                verified_ans = verified_data.get("verified_answer", raw_answer)
                confidence = verified_data.get("confidence", "UNVERIFIED")
                
                if "does not provide enough evidence" in verified_ans.lower() or "unsupported" in confidence.lower():
                    # Fallback to the safe deterministic answer if RAG fails to find evidence
                    enhanced_questions.append(q)
                else:
                    q["long_answer"] = verified_ans
                    # Use a truncated version for short answer
                    q["short_answer"] = verified_ans.split('.')[0] + "."
                    q["confidence"] = confidence
                    enhanced_questions.append(q)
            except Exception as e:
                logger.warning(f"Failed to enhance question {q['question']}: {e}")
                enhanced_questions.append(q)

        return {
            "viva_questions": enhanced_questions
        }

    # ------------------------------------------------------------------ #
    # Persistence                                                          #
    # ------------------------------------------------------------------ #

    def _persist(self, repository_id: str, result: dict, mode: str, llm_model: str | None):
        existing = self.db.scalar(
            select(GuidedDemo).where(GuidedDemo.repository_id == repository_id)
        )
        result_json = json.dumps(result, default=str)
        if existing:
            existing.result_json = result_json
            existing.generation_mode = mode
            existing.llm_model = llm_model
            existing.generated_at = datetime.now(timezone.utc)
        else:
            demo = GuidedDemo(
                repository_id=repository_id,
                result_json=result_json,
                generation_mode=mode,
                llm_model=llm_model,
            )
            self.db.add(demo)
        self.db.commit()

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    def _is_entrypoint(self, path: str) -> bool:
        p = path.lower()
        stems = ("main.py", "__main__.py", "app.py", "server.py", "index.js",
                 "index.ts", "main.ts", "main.js", "cli.py", "manage.py",
                 "run.py", "wsgi.py", "asgi.py", "main.java", "app.java")
        return any(p.endswith(s) for s in stems) or "/cmd/" in p or "/bin/" in p

    def _hotspot_reason(self, h: dict) -> str:
        parts = []
        if h.get("inbound_dependencies", 0) > 3:
            parts.append(f"imported by {h['inbound_dependencies']} files")
        if h.get("symbol_count", 0) > 5:
            parts.append(f"{h['symbol_count']} symbols defined")
        if h.get("complexity_score", 0) > 0.5:
            parts.append("high complexity")
        if not parts:
            parts.append("high overall risk score")
        return "Central module: " + ", ".join(parts) + "."

    @staticmethod
    def _is_grounded_script(enhanced: str, verified_frameworks: list[str], verified_langs: list[str]) -> bool:
        """
        Return False if the enhanced script contains technology terms that are not
        present in the verified frameworks or languages from actual repository data.
        Used to catch LLM hallucinations like 'ML/AI integration', 'Kubernetes',
        'microservices', 'streaming', etc. being added to non-ML repos.
        """
        _HALLUCINATION_TERMS = {
            "machine learning", "deep learning", "neural network", "neural net",
            "natural language processing", "nlp", "computer vision",
            "embedding", "inference", "model training", "model inference",
            "kubernetes", "k8s", "microservice", "service mesh",
            "event-driven", "event driven", "distributed system",
            "real-time processing", "stream processing", "kafka", "rabbitmq",
            "celery", "redis queue", "message queue", "message broker",
        }
        verified_lower = {f.lower() for f in (verified_frameworks + verified_langs)}
        e_lower = enhanced.lower()
        for term in _HALLUCINATION_TERMS:
            if term in e_lower:
                # Allow term if it's in the verified tech stack
                if not any(term in v or v in term for v in verified_lower):
                    return False
        return True
