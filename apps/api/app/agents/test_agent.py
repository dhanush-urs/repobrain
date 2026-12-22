"""
TestAgent — Deterministic (NO LLM).

Analyzes test coverage using heuristics:
  - File vs test adjacency (naming patterns)
  - Hotspot files without nearby tests
  - Test file ratio and distribution
  - Untested high-risk areas

Returns structured JSON with weak test areas and suggestions.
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
from app.services.risk_service import RiskService

logger = logging.getLogger(__name__)

# Test file naming patterns
_TEST_PATTERNS = [
    re.compile(r"test_(.+)\.(py|js|ts|java|rb|go)$", re.IGNORECASE),
    re.compile(r"(.+)_test\.(py|js|ts|java|rb|go)$", re.IGNORECASE),
    re.compile(r"(.+)\.test\.(js|ts|jsx|tsx)$", re.IGNORECASE),
    re.compile(r"(.+)\.spec\.(js|ts|jsx|tsx)$", re.IGNORECASE),
    re.compile(r"(.+)Test\.(java|kt|cs)$", re.IGNORECASE),
    re.compile(r"(.+)Spec\.(java|kt|rb)$", re.IGNORECASE),
]

_TEST_DIR_PATTERNS = [
    "test", "tests", "spec", "specs", "__tests__",
    "test_", "_test", "testing",
]

_TESTABLE_ROLES = {"route_handler", "service", "repository", "model", "worker"}

_ROLE_PATTERNS: list[tuple[str, list[str]]] = [
    ("route_handler",  ["route", "router", "routes", "controller", "handler", "endpoint", "view", "api"]),
    ("service",        ["service", "services", "usecase", "use_case", "business", "logic", "manager"]),
    ("repository",     ["repo", "repository", "dao", "store", "crud", "db", "database", "query"]),
    ("model",          ["model", "models", "schema", "schemas", "entity", "entities"]),
    ("worker",         ["worker", "task", "job", "queue", "celery", "background"]),
]


_NON_CODE_FIXTURE_EXTS = {
    ".txt", ".md", ".rst", ".html", ".htm", ".css", ".json", ".xml", ".yaml", ".yml",
    ".csv", ".tsv", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".gz", ".tar",
}


def _is_test_file(path: str) -> bool:
    path_lower = path.lower().replace("\\", "/")
    parts = path_lower.split("/")
    basename = parts[-1]
    ext = ("." + basename.rsplit(".", 1)[-1]) if "." in basename else ""

    # Exclude static fixture assets (e.g. test/fixtures/name.txt) from test file counts
    if ext in _NON_CODE_FIXTURE_EXTS:
        return False

    # Check filename patterns across Python, JS/TS, Go, Java, Kotlin, C#, Ruby
    for pat in _TEST_PATTERNS:
        if pat.search(basename):
            return True

    # Check test directory conventions (skip fixture/support subdirectories of non-test assets)
    in_fixture_dir = any(p in ("fixture", "fixtures", "testdata", "mocks", "__mocks__") for p in parts[:-1])
    if not in_fixture_dir:
        for part in parts[:-1]:
            if any(part == td or part.startswith(td) for td in _TEST_DIR_PATTERNS):
                return ext in (".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".go", ".java", ".kt", ".cs", ".rb", ".rs", ".php")

    return False


def _classify_role(path: str) -> str:
    path_lower = path.lower().replace("\\", "/")
    parts = path_lower.split("/")
    basename = parts[-1].rsplit(".", 1)[0] if "." in parts[-1] else parts[-1]

    for role, keywords in _ROLE_PATTERNS:
        for part in parts + [basename]:
            for kw in keywords:
                if kw == part or part.startswith(kw + "_") or part.endswith("_" + kw):
                    return role
                if kw in part and len(kw) >= 4:
                    return role
    return "other"


def _extract_stem(path: str) -> str:
    """Extract the core name stem from a file path for matching."""
    basename = path.replace("\\", "/").split("/")[-1]
    stem = basename.rsplit(".", 1)[0] if "." in basename else basename
    # Remove test prefixes/suffixes
    for prefix in ("test_", "Test"):
        if stem.startswith(prefix):
            stem = stem[len(prefix):]
    for suffix in ("_test", "Test", "Spec", "_spec", ".test", ".spec"):
        if stem.endswith(suffix):
            stem = stem[:-len(suffix)]
    return stem.lower()


class TestAgent:
    """Deterministic test coverage analysis agent."""

    def refine(self, base: dict, context: dict) -> dict:
        """
        Pass 2 — enrich test output using shared agent context.
        Suggests tests based on risky workflows and compound-risk files.
        NO LLM — purely deterministic cross-referencing.
        """
        try:
            if base.get("status") not in ("completed",):
                return {**base, "collaboration_status": "skipped"}

            flow = context.get("flow", {})
            risk = context.get("risk", {})

            # Build workflow step file names
            workflow_files: dict[str, str] = {}  # file_name → workflow_id
            for wf in flow.get("workflows", []):
                wf_id = wf.get("id", "")
                for step in wf.get("steps", []):
                    fname = step.get("file", "").lower()
                    fpath = step.get("path", "").lower()
                    if fname:
                        workflow_files[fname] = wf_id
                    if fpath:
                        workflow_files[fpath] = wf_id

            # Build compound risk set (risky + on critical path)
            compound_risk_names: set[str] = set()
            for r in risk.get("top_risks", []):
                if r.get("compound_risk") or r.get("is_on_critical_path"):
                    compound_risk_names.add(r.get("name", "").lower())
                    compound_risk_names.add(r.get("path", "").lower())

            # Annotate untested files with workflow and risk context
            refined_untested = []
            for uf in base.get("top_untested_files", []):
                uf_copy = dict(uf)
                fname = uf.get("name", "").lower()
                fpath = uf.get("path", "").lower()

                in_workflow = fname in workflow_files or fpath in workflow_files
                is_compound_risk = fname in compound_risk_names or fpath in compound_risk_names

                uf_copy["in_workflow"] = in_workflow
                uf_copy["is_compound_risk"] = is_compound_risk
                uf_copy["test_priority"] = (
                    "critical" if is_compound_risk else
                    "high" if in_workflow else
                    "medium" if uf.get("risk_level") == "high" else "normal"
                )
                uf_copy["collaboration_signals"] = []
                if in_workflow:
                    uf_copy["collaboration_signals"].append("on_execution_path")
                if is_compound_risk:
                    uf_copy["collaboration_signals"].append("compound_risk")

                refined_untested.append(uf_copy)

            # Sort: critical first, then high, then by risk score
            priority_order = {"critical": 0, "high": 1, "medium": 2, "normal": 3}
            refined_untested.sort(key=lambda f: (
                priority_order.get(f.get("test_priority", "normal"), 3),
                -f.get("risk_score", 0)
            ))

            # Generate workflow-aware test suggestions
            refined_suggestions = list(base.get("suggestions", []))

            critical_untested = [f for f in refined_untested if f.get("test_priority") == "critical"]
            workflow_untested = [f for f in refined_untested if f.get("in_workflow") and not f.get("is_compound_risk")]

            if critical_untested:
                names = ", ".join(f["name"] for f in critical_untested[:3])
                refined_suggestions.insert(0,
                    f"CRITICAL: Add tests for {names} — these files are on active execution "
                    "paths AND have high risk scores with no matching test file detected (runtime coverage not measured)."
                )

            if workflow_untested:
                names = ", ".join(f["name"] for f in workflow_untested[:3])
                refined_suggestions.insert(1 if critical_untested else 0,
                    f"Add integration tests covering the primary execution flow — "
                    f"{len(workflow_untested)} untested files appear in key workflows: {names}."
                )

            # Annotate weak areas with workflow context
            refined_weak_areas = []
            for area in base.get("weak_areas", []):
                area_copy = dict(area)
                # Check if any top files in this area are in workflows
                area_in_workflow = any(
                    f.lower() in workflow_files
                    for f in area.get("top_files", [])
                )
                area_copy["in_workflow"] = area_in_workflow
                if area_in_workflow and area_copy.get("priority") != "high":
                    area_copy["priority"] = "high"
                    area_copy["collaboration_signals"] = ["workflow_coverage_gap"]
                else:
                    area_copy["collaboration_signals"] = []
                refined_weak_areas.append(area_copy)

            # Re-sort weak areas
            refined_weak_areas.sort(key=lambda a: (
                {"high": 0, "medium": 1, "low": 2}[a.get("priority", "low")],
                -a.get("untested_count", 0)
            ))

            # Build collaboration notes
            collab_notes = []
            if critical_untested:
                collab_notes.append(
                    f"{len(critical_untested)} file(s) are on critical execution paths, "
                    "high-risk, and completely untested — highest testing priority."
                )
            if workflow_untested:
                collab_notes.append(
                    f"{len(workflow_untested)} file(s) in active workflows lack test coverage — "
                    "integration tests would significantly improve reliability."
                )

            return {
                **base,
                "top_untested_files": refined_untested[:8],
                "weak_areas": refined_weak_areas,
                "suggestions": refined_suggestions[:6],
                "critical_untested_count": len(critical_untested),
                "workflow_untested_count": len(workflow_untested),
                "collaboration_notes": collab_notes,
                "collaboration_status": "refined",
                "refinement_signals": {
                    "critical_untested": len(critical_untested),
                    "workflow_untested": len(workflow_untested),
                    "suggestions_added": len(refined_suggestions) - len(base.get("suggestions", [])),
                },
            }
        except Exception as e:
            logger.warning(f"TestAgent.refine failed: {e}")
            return {**base, "collaboration_status": "error", "collaboration_error": str(e)}

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"TestAgent failed for repo {repo_id}: {e}", exc_info=True)
            return {
                "status": "error",
                "error": str(e),
                "weak_areas": [],
                "suggestions": [],
                "summary": "Test analysis failed.",
            }

    def _analyze(self, repo_id: str, db: Session) -> dict:
        repo = db.get(Repository, repo_id)
        if not repo:
            return {"status": "error", "error": "Repository not found"}

        # Load all files
        file_rows = list(db.execute(
            select(File.id, File.path, File.language, File.file_kind,
                   File.line_count, File.is_test, File.is_generated, File.is_vendor)
            .where(File.repository_id == repo_id)
        ).all())

        if not file_rows:
            return {
                "status": "empty",
                "weak_areas": [],
                "suggestions": [],
                "test_ratio": 0.0,
                "summary": "No files found.",
            }

        # Separate test and source files
        test_files = []
        source_files = []
        for fid, path, lang, kind, lc, is_test, is_gen, is_vendor in file_rows:
            if is_gen or is_vendor:
                continue
            if is_test or _is_test_file(path):
                test_files.append({"id": fid, "path": path, "language": lang, "stem": _extract_stem(path)})
            else:
                source_files.append({
                    "id": fid, "path": path, "language": lang,
                    "kind": kind, "line_count": lc or 0,
                    "role": _classify_role(path),
                    "stem": _extract_stem(path),
                })

        total_source = len(source_files)
        total_tests = len(test_files)
        test_ratio = round(total_tests / max(total_source + total_tests, 1), 2)

        # Build test stem index for matching
        test_stems = {tf["stem"] for tf in test_files}

        # Get risk hotspots for prioritization
        risk_svc = RiskService(db)
        hotspots = risk_svc.get_hotspots(repo_id, limit=30)
        hotspot_paths = {h["path"]: h for h in hotspots}

        # Find untested source files (especially high-risk ones)
        untested_files = []
        for sf in source_files:
            if sf["role"] not in _TESTABLE_ROLES:
                continue
            # Check if there's a matching test file
            has_test = sf["stem"] in test_stems
            if not has_test:
                risk_info = hotspot_paths.get(sf["path"])
                risk_score = risk_info["risk_score"] if risk_info else 0.0
                risk_level = risk_info["risk_level"] if risk_info else "low"
                untested_files.append({
                    "path": sf["path"],
                    "name": sf["path"].split("/")[-1],
                    "role": sf["role"],
                    "language": sf["language"],
                    "line_count": sf["line_count"],
                    "risk_score": round(risk_score, 1),
                    "risk_level": risk_level,
                })

        # Sort by risk score descending
        untested_files.sort(key=lambda f: -f["risk_score"])

        # Build weak areas (grouped by role)
        role_untested: dict[str, list] = defaultdict(list)
        for uf in untested_files:
            role_untested[uf["role"]].append(uf)

        weak_areas = []
        for role, files in sorted(role_untested.items(), key=lambda x: -len(x[1])):
            high_risk = [f for f in files if f["risk_level"] == "high"]
            weak_areas.append({
                "area": role,
                "description": f"{role.replace('_', ' ').title()} layer",
                "untested_count": len(files),
                "high_risk_untested": len(high_risk),
                "top_files": [f["name"] for f in files[:4]],
                "priority": "high" if high_risk else ("medium" if len(files) >= 3 else "low"),
            })

        weak_areas.sort(key=lambda a: (
            {"high": 0, "medium": 1, "low": 2}[a["priority"]],
            -a["untested_count"]
        ))

        # Generate suggestions
        suggestions = []
        for area in weak_areas[:5]:
            if area["priority"] == "high":
                suggestions.append(
                    f"Add tests for {area['area'].replace('_', ' ')} layer — "
                    f"{area['high_risk_untested']} high-risk files have no matching test file detected (runtime coverage not measured)"
                )
            elif area["priority"] == "medium":
                suggestions.append(
                    f"Improve {area['area'].replace('_', ' ')} test coverage — "
                    f"{area['untested_count']} files untested"
                )

        if test_ratio < 0.1 and total_source > 5:
            suggestions.insert(0, "Few test files detected — consider adding automated tests (runtime code coverage is not measured statically)")
        elif test_ratio < 0.2:
            suggestions.insert(0, f"Test-to-source file ratio is {int(test_ratio*100)}% (runtime code coverage is not measured statically)")

        # Test framework detection
        test_frameworks = []
        test_paths_lower = [tf["path"].lower() for tf in test_files]
        if any("pytest" in p or "conftest" in p for p in test_paths_lower):
            test_frameworks.append("pytest")
        if any(".spec." in p or ".test." in p for p in test_paths_lower):
            test_frameworks.append("Jest/Vitest")
        if any(("junit" in p or ("test" in p and p.endswith(".java"))) for p in test_paths_lower):
            test_frameworks.append("JUnit")
        if any(p.endswith("_test.go") for p in test_paths_lower):
            test_frameworks.append("go test")

        summary = (
            f"Tests detected: {total_tests} test file(s) / {total_source} source file(s) "
            f"({int(test_ratio*100)}% file ratio). Runtime code coverage: not measured (static analysis only). "
            f"{len(untested_files)} testable files have no adjacent test file. "
            f"{'Frameworks: ' + ', '.join(test_frameworks) + '.' if test_frameworks else 'Test runner not inferred from filenames.'}"
        )

        return {
            "status": "completed",
            "tests_detected": total_tests,
            "code_coverage_measured": False,
            "coverage_note": "Static analysis detects test files only; tests are not executed and line/branch coverage is not measured.",
            "total_source_files": total_source,
            "total_test_files": total_tests,
            "test_ratio": test_ratio,
            "test_frameworks": test_frameworks,
            "untested_count": len(untested_files),
            "top_untested_files": untested_files[:8],
            "weak_areas": weak_areas[:6],
            "suggestions": suggestions[:6],
            "summary": summary,
        }
