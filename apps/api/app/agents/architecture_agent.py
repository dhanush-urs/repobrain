"""
ArchitectureAgent — Deterministic (NO LLM).

Analyzes repository structure using:
  - File paths and directory layout
  - Dependency edges (graph clusters)
  - File roles and language distribution
  - Framework detection
  - ArchetypeService for architecture pattern labels

Returns structured JSON describing modules, layers, key directories,
architecture pattern, domain modules, and architecture quality score.

MERGE NOTE: Combines HEAD (ArchetypeService + domain_modules + confidence)
            with blueprint (architecture_score + coupling_issues quality scoring).
"""
from __future__ import annotations

import logging
import re
from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)

# Architectural layer keywords
_LAYER_PATTERNS: list[tuple[str, list[str]]] = [
    ("presentation",  ["route", "router", "routes", "controller", "handler", "endpoint", "view", "api", "rest"]),
    ("business",      ["service", "services", "usecase", "use_case", "business", "logic", "manager", "domain"]),
    ("data",          ["repo", "repository", "dao", "store", "crud", "db", "database", "query", "orm"]),
    ("model",         ["model", "models", "schema", "schemas", "entity", "entities", "dto"]),
    ("infrastructure",["config", "settings", "env", "constants", "middleware", "auth", "security"]),
    ("worker",        ["worker", "task", "job", "queue", "celery", "background", "async", "scheduler"]),
    ("utility",       ["util", "utils", "helper", "helpers", "common", "shared", "lib", "libs"]),
    ("test",          ["test", "tests", "spec", "specs", "__test__", "fixture"]),
    ("frontend",      ["frontend", "client", "ui", "web", "pages", "components", "views", "static", "public"]),
]

_LAYER_DESCRIPTIONS: dict[str, str] = {
    "presentation":   "API routes, controllers, and request handlers",
    "business":       "Business logic, use cases, and service layer",
    "data":           "Data access, repositories, and persistence",
    "model":          "Data models, schemas, and entities",
    "infrastructure": "Configuration, middleware, and cross-cutting concerns",
    "worker":         "Background tasks, queues, and async workers",
    "utility":        "Shared utilities, helpers, and common code",
    "test":           "Test files and test infrastructure",
    "frontend":       "Frontend components, pages, and UI code",
}


def _classify_layer(path: str) -> str:
    path_lower = path.lower().replace("\\", "/")
    parts = path_lower.split("/")
    basename = parts[-1].rsplit(".", 1)[0] if "." in parts[-1] else parts[-1]

    for layer, keywords in _LAYER_PATTERNS:
        for part in parts + [basename]:
            for kw in keywords:
                if kw == part or part.startswith(kw + "_") or part.endswith("_" + kw):
                    return layer
                if kw in part and len(kw) >= 4:
                    return layer
    return "other"


def _top_dir(path: str, depth: int = 2) -> str:
    parts = path.replace("\\", "/").split("/")
    return "/".join(parts[:depth]) if len(parts) > 1 else parts[0]


class ArchitectureAgent:
    """Deterministic architecture analysis agent."""

    def refine(self, base: dict, context: dict) -> dict:
        """
        Pass 2 — enrich architecture output using shared agent context.
        Highlights critical modules that appear in risky workflows.
        NO LLM — purely deterministic cross-referencing.
        """
        try:
            if base.get("status") not in ("completed",):
                return {**base, "collaboration_status": "skipped"}

            flow = context.get("flow", {})
            risk = context.get("risk", {})

            # Build set of file names that appear in workflows
            workflow_files: set[str] = set()
            for wf in flow.get("workflows", []):
                for step in wf.get("steps", []):
                    workflow_files.add(step.get("file", "").lower())
                    workflow_files.add(step.get("path", "").lower())

            # Build set of risky file names
            risky_files: set[str] = set()
            risky_file_map: dict[str, dict] = {}
            for r in risk.get("top_risks", []):
                name = r.get("name", "").lower()
                path = r.get("path", "").lower()
                risky_files.add(name)
                risky_files.add(path)
                risky_file_map[name] = r
                risky_file_map[path] = r

            # Annotate modules with cross-agent signals
            refined_modules = []
            for mod in base.get("modules", []):
                mod_copy = dict(mod)
                mod_name_lower = mod["name"].lower()
                mod_path_lower = mod["path"].lower()

                # Check if this module appears in workflows
                in_workflow = any(
                    mod_name_lower in wf_file or mod_path_lower in wf_file
                    for wf_file in workflow_files
                )
                # Check if this module has risky files
                has_risk = any(
                    mod_path_lower in rf or rf.startswith(mod_path_lower)
                    for rf in risky_files
                )

                mod_copy["in_critical_workflow"] = in_workflow
                mod_copy["has_risky_files"] = has_risk
                mod_copy["collaboration_signals"] = []

                if in_workflow:
                    mod_copy["collaboration_signals"].append("appears_in_workflow")
                if has_risk:
                    mod_copy["collaboration_signals"].append("contains_risk")
                if in_workflow and has_risk:
                    mod_copy["collaboration_signals"].append("critical_path_risk")

                refined_modules.append(mod_copy)

            # Identify critical modules (in workflow AND have risk)
            critical_modules = [
                m for m in refined_modules
                if m.get("in_critical_workflow") and m.get("has_risky_files")
            ]

            # Annotate layers with risk info
            refined_layers = []
            for layer in base.get("layers", []):
                layer_copy = dict(layer)
                # Check if any risky file belongs to this layer
                layer_risky = sum(
                    1 for r in risk.get("top_risks", [])
                    if _classify_layer(r.get("path", "")) == layer["name"]
                )
                layer_copy["risky_file_count"] = layer_risky
                layer_copy["risk_signal"] = "high" if layer_risky >= 3 else ("medium" if layer_risky >= 1 else "none")
                refined_layers.append(layer_copy)

            # Build collaboration summary
            collab_notes = []
            if critical_modules:
                names = ", ".join(m["name"] for m in critical_modules[:3])
                collab_notes.append(
                    f"{len(critical_modules)} module(s) are both on critical execution paths "
                    f"and contain high-risk files: {names}."
                )
            high_risk_layers = [l for l in refined_layers if l["risk_signal"] == "high"]
            if high_risk_layers:
                collab_notes.append(
                    f"Layers with concentrated risk: "
                    f"{', '.join(l['name'] for l in high_risk_layers[:3])}."
                )

            return {
                **base,
                "modules": refined_modules,
                "layers": refined_layers,
                "critical_modules": critical_modules[:5],
                "collaboration_notes": collab_notes,
                "collaboration_status": "refined",
                "refinement_signals": {
                    "workflow_files_matched": len(workflow_files),
                    "risky_files_matched": len(risky_files),
                    "critical_modules_found": len(critical_modules),
                },
            }
        except Exception as e:
            logger.warning(f"ArchitectureAgent.refine failed: {e}")
            return {**base, "collaboration_status": "error", "collaboration_error": str(e)}

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"ArchitectureAgent failed for repo {repo_id}: {e}", exc_info=True)
            return {
                "status": "error",
                "error": str(e),
                "modules": [],
                "layers": [],
                "languages": [],
                "key_directories": [],
                "summary": "Architecture analysis failed.",
            }

    def _analyze(self, repo_id: str, db: Session) -> dict:
        # Load repo
        repo = db.get(Repository, repo_id)
        if not repo:
            return {"status": "error", "error": "Repository not found"}

        # Load all files (no content — just metadata)
        file_rows = list(db.execute(
            select(File.id, File.path, File.language, File.file_kind,
                   File.line_count, File.is_test, File.is_generated, File.is_vendor)
            .where(File.repository_id == repo_id)
        ).all())

        if not file_rows:
            return {
                "status": "empty",
                "modules": [],
                "layers": [],
                "languages": [],
                "key_directories": [],
                "summary": "No files indexed yet.",
            }

        total_files = len(file_rows)

        # ── Language distribution ─────────────────────────────────────────────
        lang_counts: Counter = Counter()
        for _, _, lang, kind, _, is_test, is_gen, is_vendor in file_rows:
            if lang and not is_gen and not is_vendor:
                lang_counts[lang] += 1

        languages = [
            {"language": lang, "file_count": count,
             "percentage": round(count / max(total_files, 1) * 100, 1)}
            for lang, count in lang_counts.most_common(8)
        ]

        # ── Layer classification ──────────────────────────────────────────────
        layer_files: dict[str, list[str]] = defaultdict(list)
        for _, path, _, _, _, is_test, is_gen, is_vendor in file_rows:
            if is_gen or is_vendor:
                continue
            layer = _classify_layer(path)
            layer_files[layer].append(path)

        layers = []
        for layer, files in sorted(layer_files.items(), key=lambda x: -len(x[1])):
            if layer == "other" and len(files) < 3:
                continue
            layers.append({
                "name": layer,
                "description": _LAYER_DESCRIPTIONS.get(layer, "Other files"),
                "file_count": len(files),
                "example_files": [f.split("/")[-1] for f in files[:4]],
            })

        # ── Module detection (top-level directories) ──────────────────────────
        dir_files: dict[str, list] = defaultdict(list)
        for _, path, lang, kind, lc, is_test, is_gen, is_vendor in file_rows:
            if is_gen or is_vendor:
                continue
            top = _top_dir(path, depth=2)
            dir_files[top].append({
                "path": path, "language": lang, "kind": kind,
                "line_count": lc or 0, "is_test": bool(is_test),
            })

        # Load edge counts for connectivity
        edge_rows = list(db.execute(
            select(DependencyEdge.source_file_id, DependencyEdge.target_file_id)
            .where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.source_file_id.isnot(None),
                DependencyEdge.target_file_id.isnot(None),
            )
        ).all())

        # Build file_id → path map
        file_id_to_path = {row[0]: row[1] for row in file_rows}

        # Count inter-directory edges
        dir_edge_counts: Counter = Counter()
        for src_fid, tgt_fid in edge_rows:
            src_path = file_id_to_path.get(src_fid, "")
            tgt_path = file_id_to_path.get(tgt_fid, "")
            src_dir = _top_dir(src_path)
            tgt_dir = _top_dir(tgt_path)
            if src_dir != tgt_dir:
                dir_edge_counts[src_dir] += 1

        # Build modules from top directories
        modules = []
        for dir_path, files in sorted(dir_files.items(), key=lambda x: -len(x[1])):
            if len(files) < 2:
                continue
            langs = [f["language"] for f in files if f["language"]]
            dominant_lang = max(set(langs), key=langs.count) if langs else None
            test_count = sum(1 for f in files if f["is_test"])
            source_count = len(files) - test_count
            total_lines = sum(f["line_count"] for f in files)
            layer = _classify_layer(dir_path)
            connectivity = dir_edge_counts.get(dir_path, 0)

            modules.append({
                "name": dir_path.split("/")[-1] or dir_path,
                "path": dir_path,
                "layer": layer,
                "file_count": len(files),
                "source_files": source_count,
                "test_files": test_count,
                "total_lines": total_lines,
                "primary_language": dominant_lang,
                "outgoing_connections": connectivity,
            })

        modules.sort(key=lambda m: -(m["file_count"] + m["outgoing_connections"] * 2))
        modules = modules[:12]

        # ── Domain module extraction — routes, service class names, dirs ──────
        # (From HEAD — no equivalent in blueprint)
        _GENERIC_DIRS = frozenset({
            "src", "tests", "test", "components", "atoms", "molecules", "organisms",
            "utils", "helpers", "common", "shared", "lib", "hooks", "context", "store",
            "types", "interfaces", "constants", "reducers", "actions", "static", "assets",
            "public", "config", "configs", "generated", "scripts", "bin", "cmd",
            "dist", "build", "vendor", "node_modules", "migrations", "fixtures",
            "middleware", "guards", "interceptors", "pipes", "decorators",
        })
        domain_signals: Counter = Counter()

        # Read content of route/service/controller files only
        content_rows = list(db.execute(
            select(File.path, File.content, File.file_kind)
            .where(
                File.repository_id == repo_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
                File.file_kind.in_(["route", "controller", "service", "entrypoint", "source"]),
                File.content.isnot(None),
            )
            .limit(200)
        ).all())

        _route_re = re.compile(
            r"""(?:router|app|Blueprint|APIRouter|Router)\s*\.\s*"""
            r"""(?:get|post|put|delete|patch)\s*\(\s*['"](/[^'"]+)['"]""",
            re.IGNORECASE,
        )
        _class_re = re.compile(
            r"class\s+([A-Z][a-zA-Z]+?)(?:Service|Manager|Controller|Handler|Repository|UseCase)\b"
        )

        for fpath, content, _ in content_rows:
            if not content:
                continue
            for m in _route_re.finditer(content):
                for part in m.group(1).split("/"):
                    part = part.strip()
                    if (
                        part
                        and not part.startswith("{")
                        and not part.startswith(":")
                        and len(part) > 2
                        and part.lower() not in {"api", "v1", "v2", "v3", "health", "ping", "docs"}
                    ):
                        domain_signals[part.title()] += 3
            for m in _class_re.finditer(content):
                name = m.group(1)
                if len(name) >= 3 and name not in {"Base", "Abstract", "Generic", "Default", "Common"}:
                    domain_signals[name] += 2

        # Non-generic directory names as weak signals
        for mod in modules:
            name_lower = mod["name"].lower()
            if name_lower not in _GENERIC_DIRS and len(name_lower) >= 3:
                domain_signals[mod["name"].replace("-", " ").replace("_", " ").title()] += 1

        # Build deduplicated domain_modules list, max 10
        seen_stems: set[str] = set()
        domain_modules: list[dict] = []
        for name, score in domain_signals.most_common(20):
            if score < 2 or len(domain_modules) >= 10:
                break
            stem = name.lower().rstrip("s")
            if stem not in seen_stems:
                seen_stems.add(stem)
                domain_modules.append({
                    "name": name,
                    "confidence": min(round(score / 10 * 100), 95),
                })

        # ── Architecture pattern from ArchetypeService (HEAD feature) ────────
        arch_pattern = "Layered Architecture"
        arch_pattern_confidence = 40
        arch_pattern_evidence: list[str] = []

        try:
            from app.services.archetype_service import ArchetypeService
            archetype_result = ArchetypeService(db).detect_archetypes(repo_id, limit=200)
            primary = archetype_result.get("primary_archetype")
            archetypes_list = archetype_result.get("archetypes", [])

            _ARCHETYPE_LABELS: dict[str, str] = {
                "fullstack_monorepo":   "Monorepo",
                "infra_platform":       "Infrastructure Platform",
                "config_infra_repo":    "Infrastructure as Code",
                "backend_api":          "API Backend",
                "frontend_app":         "Frontend Application",
                "fullstack_web":        "Fullstack Web Application",
                "ml_ai_project":        "Machine Learning Platform",
                "ai_framework":         "AI Framework",
                "data_pipeline":        "Data Pipeline",
                "cli_tool":             "CLI Tooling",
                "java_desktop_gui":     "Desktop Application",
                "distributed_system":   "Distributed System",
                "library_sdk":          "Library / SDK",
                "generic_codebase":     "Layered Architecture",
            }

            if primary and primary != "generic_codebase":
                arch_pattern = _ARCHETYPE_LABELS.get(primary, primary.replace("_", " ").title())
                primary_entry = next((a for a in archetypes_list if a["name"] == primary), None)
                if primary_entry:
                    raw_score = primary_entry.get("score", 0)
                    max_expected = 10.0
                    arch_pattern_confidence = min(round(raw_score / max_expected * 100), 95)
                    arch_pattern_evidence = primary_entry.get("evidence", [])[:3]
        except Exception as _ae:
            logger.warning("[ArchitectureAgent] archetype detection failed: %s", _ae)

        # ── Architecture quality score (blueprint feature) ────────────────────
        # Derived from structural signals using DB data already loaded above.

        # Fan-in: files with many inbound dependency edges (tight coupling)
        fan_in_rows = list(db.execute(
            select(DependencyEdge.target_ref, func.count(DependencyEdge.id).label("cnt"))
            .where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.target_ref.isnot(None),
            )
            .group_by(DependencyEdge.target_ref)
            .order_by(func.count(DependencyEdge.id).desc())
            .limit(10)
        ).all())

        # Large files (>500 lines, non-generated, non-vendor source files)
        large_files_rows = [
            (path, lc)
            for _, path, _, kind, lc, _, is_gen, is_vendor in file_rows
            if lc and lc > 500 and not is_gen and not is_vendor and kind == "source"
        ]

        # Test ratio
        test_file_count = sum(1 for row in file_rows if row[5])  # row[5] = is_test
        non_vendor_total = sum(1 for row in file_rows if not row[6] and not row[7])  # is_gen, is_vendor
        test_ratio = test_file_count / max(non_vendor_total, 1)

        # Circular dependency count — estimate from bidirectional edge pairs
        seen_pairs: set[tuple] = set()
        circular_count = 0
        for src_fid, tgt_fid in edge_rows:
            if (tgt_fid, src_fid) in seen_pairs:
                circular_count += 1
            seen_pairs.add((src_fid, tgt_fid))

        # Compute coupling score starting at 100, deducting for issues
        coupling_score = 100
        coupling_issues: list[str] = []

        if fan_in_rows and fan_in_rows[0][1] > 15:
            coupling_score -= 20
            coupling_issues.append("High fan-in detected — some modules are over-coupled")

        oversized = [f for f in large_files_rows if f[1] > 800]
        if oversized:
            deduction = 10 * min(len(oversized), 3)
            coupling_score -= deduction
            coupling_issues.append(f"{len(oversized)} oversized files (>800 lines)")

        if test_ratio < 0.10:
            coupling_score -= 15
            coupling_issues.append(f"Low test coverage ({round(test_ratio * 100)}%)")

        if circular_count > 0:
            coupling_score -= min(circular_count * 5, 25)
            coupling_issues.append(f"{circular_count} circular dependency chains")

        architecture_score = max(10, min(100, coupling_score))
        architecture_label = (
            "Excellent" if architecture_score >= 85 else
            "Good"      if architecture_score >= 70 else
            "Fair"      if architecture_score >= 50 else
            "Needs Work"
        )

        # ── Key directories ───────────────────────────────────────────────────
        key_dirs = []
        for m in modules[:6]:
            key_dirs.append({
                "path": m["path"],
                "role": m["layer"],
                "description": _LAYER_DESCRIPTIONS.get(m["layer"], "Module"),
                "file_count": m["file_count"],
            })

        # ── Summary ───────────────────────────────────────────────────────────
        primary_lang = languages[0]["language"] if languages else "unknown"
        framework = repo.detected_frameworks or "none"

        summary = (
            f"{repo.name} uses {arch_pattern} architecture ({arch_pattern_confidence}% confidence). "
            f"Primary language: {primary_lang}. "
            f"Detected frameworks: {framework}. "
            f"{total_files} files across {len(modules)} modules. "
            f"Architecture quality: {architecture_label} ({architecture_score}/100)."
        )

        return {
            "status": "completed",
            "repo_name": repo.name,
            "total_files": total_files,
            "primary_language": primary_lang,
            "detected_frameworks": framework,
            "languages": languages,
            "layers": layers,
            "modules": modules,
            "key_directories": key_dirs,
            "total_edges": len(edge_rows),
            "summary": summary,
            # From HEAD — ArchetypeService integration
            "architecture_pattern": arch_pattern,
            "architecture_pattern_confidence": arch_pattern_confidence,
            "architecture_pattern_evidence": arch_pattern_evidence,
            "domain_modules": domain_modules,
            # From blueprint — quality scoring
            "architecture_score": architecture_score,
            "architecture_label": architecture_label,
            "coupling_issues": coupling_issues,
            "coupling_score": coupling_score,
        }
