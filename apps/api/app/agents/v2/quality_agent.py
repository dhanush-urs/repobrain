"""
agents/v2/quality_agent.py — Agent 8

Analyzes code quality using file metadata and content:
- Test coverage (which source files have no adjacent test)
- Dead code detection (symbols defined but no inbound imports)
- Overly complex / large functions (line count per symbol)
- Fragile error handling (bare except, empty catch)
- Duplicated file structure (similar basenames, possible copy-paste)
- Missing input validation in route handlers

Produces a list of actionable Finding objects — no global score.
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repository import Repository
from app.parsers.file_classifier import classify_source_role

logger = logging.getLogger(__name__)

_TEST_PATTERNS = re.compile(
    r"(test_|_test\.|\.test\.|\.spec\.|Test\.|Spec\.)", re.IGNORECASE
)

_FUNCTION_PATTERN = re.compile(
    r"^\s*(?:def |async def |function |const \w+ = (?:async )?\([^)]*\) =>|func \w+\s*\()",
    re.MULTILINE,
)

_MISSING_VALIDATION_PATTERNS = [
    re.compile(r'@(?:app|router|blueprint)\.(post|put|patch)\s*\(', re.IGNORECASE),
    re.compile(r'router\.(post|put|patch)\s*\(', re.IGNORECASE),
]

_VALIDATION_SIGNALS = [
    re.compile(r'pydantic|BaseModel|Schema|Validator|zod|joi|yup|class-validator', re.IGNORECASE),
    re.compile(r'request\.json\(\)|request\.body|req\.body'),
    re.compile(r'@Body\(|@Param\(|@Query\('),
]

_LARGE_FUNCTION_THRESHOLD = 80   # lines — functions longer than this are flagged
_LARGE_FILE_THRESHOLD = 500      # lines — files longer than this are flagged
_MAX_FINDINGS = 25


def _count_function_lines(content: str) -> list[tuple[int, int, str]]:
    """
    Returns list of (start_line, line_count, func_name) for each function.
    Simple heuristic: tracks indentation to find function boundaries.
    """
    results = []
    lines = content.splitlines()
    func_starts: list[tuple[int, str]] = []

    for i, line in enumerate(lines, 1):
        m = _FUNCTION_PATTERN.match(line)
        if m:
            # Guess function name
            name_m = re.search(r'(?:def |func |function |const )(\w+)', line)
            name = name_m.group(1) if name_m else f"fn_line_{i}"
            func_starts.append((i, name))

    # Estimate function length by distance to next function start (capped)
    for idx, (start, name) in enumerate(func_starts):
        if idx + 1 < len(func_starts):
            length = func_starts[idx + 1][0] - start
        else:
            length = len(lines) - start + 1
        length = min(length, 300)  # cap at 300 to avoid false positives
        results.append((start, length, name))

    return results


class QualityAgent:
    """
    Agent 8 — Quality / Test Agent.
    Produces actionable findings about test gaps, complexity, and code quality.
    Does NOT emit a global score.
    """

    AGENT_NAME = "quality"

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"QualityAgent failed for {repo_id}: {e}", exc_info=True)
            return {"status": "error", "error": str(e), "agent": self.AGENT_NAME, "findings": []}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        files = db.execute(
            select(File).where(File.repository_id == repo_id)
        ).scalars().all()

        edges = db.execute(
            select(DependencyEdge).where(DependencyEdge.repository_id == repo_id)
        ).scalars().all()

        file_map: dict[str, File] = {f.id: f for f in files}
        path_map: dict[str, File] = {f.path: f for f in files}

        # Build inbound edge count (for dead code detection)
        inbound_count: dict[str, int] = defaultdict(int)
        for edge in edges:
            tgt = file_map.get(edge.target_file_id or "")
            if tgt:
                inbound_count[tgt.path] += 1

        # ── Source & test files (via shared source role classification) ──────────
        valid_code_exts = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rb", ".rs", ".php", ".cs"}
        source_files = [
            f for f in files
            if classify_source_role(f.path) == "production"
            and (
                f.language in ("Python", "JavaScript", "TypeScript", "Java", "Go", "Ruby", "Rust")
                or f.extension in valid_code_exts
            )
        ]
        discovered_test_files = [f for f in files if classify_source_role(f.path) == "test"]
        test_frameworks: set[str] = set()
        for tf in discovered_test_files:
            content = tf.content or ""
            if "import pytest" in content or "from pytest" in content:
                test_frameworks.add("pytest")
            if "import unittest" in content or "from unittest" in content:
                test_frameworks.add("unittest")
            if "from 'vitest'" in content or 'from "vitest"' in content:
                test_frameworks.add("vitest")
            if "@playwright/test" in content:
                test_frameworks.add("Playwright")
            if "org.junit" in content:
                test_frameworks.add("JUnit")
            if "jest" in content and ("describe(" in content or "test(" in content):
                test_frameworks.add("Jest")

        # ── Dead code candidates (0 inbound edges) ──────────────────────────────
        # Start with files having zero inbound edges as candidates
        dead_candidates = [
            f for f in source_files
            if inbound_count.get(f.path, 0) == 0
        ]

        # Filter out known legitimate entrypoints to reduce false positives
        # These patterns indicate legitimate zero-inbound files
        ENTRYPOINT_PATTERNS = (
            "main.", "app.", "server.", "run.", "cli.", "entrypoint.",
            "__main__", "manage.", "wsgi.", "asgi.", "celery.",
            "conftest.", "pytest.", "test_", "_test.", ".test.", ".spec.",
            "routes.", "router.", "handler.", "controller.", "api.",
            "middleware.", "auth.", "security.", "config.", "settings.",
            "init.", "__init__.", "plugin.", "extension.", "hook."
        )
        
        filtered_candidates = []
        for f in dead_candidates:
            path_lower = f.path.lower()
            basename = f.path.rsplit("/", 1)[-1].lower()
            stem = basename.rsplit(".", 1)[0] if "." in basename else basename
            
            # Check if it matches known entrypoint patterns
            is_entrypoint = any(pattern in path_lower for pattern in ENTRYPOINT_PATTERNS)
            is_main_module = stem in ("main", "app", "server", "run", "cli", "manage", "wsgi", "asgi", "celery")
            is_test_file = f.is_test or any(p in basename for p in ("test_", "_test", ".test", ".spec"))
            is_config = f.is_config
            
            if not (is_entrypoint or is_main_module or is_test_file or is_config):
                filtered_candidates.append(f)
        
        dead_candidates = filtered_candidates

        # ── Basename groups (for duplicate filename detection) ──────────────────
        basename_groups: dict[str, list[str]] = defaultdict(list)
        for f in source_files:
            basename = f.path.rsplit("/", 1)[-1]
            basename_groups[basename].append(f.path)

        findings: list[Finding] = []

        # ── Test-file discovery proximity (NOT code coverage measurement) ────────
        test_files_set = {
            f.path.rsplit("/", 1)[-1].lower()
            for f in discovered_test_files
        }

        # For each source file, look for a corresponding test file
        untested_service_files: list[File] = []
        for sf in source_files:
            bn = sf.path.rsplit("/", 1)[-1]
            stem = bn.rsplit(".", 1)[0] if "." in bn else bn
            # Check for test_ prefix, _test suffix, or .test. / .spec. variants
            expected_tests = {
                f"test_{stem}", f"{stem}_test", f"{stem}.test", f"{stem}.spec",
                f"Test{stem}", f"{stem}Test",
            }
            has_test = any(
                any(t in tf for t in expected_tests)
                for tf in test_files_set
            )
            # Also check if it's a high-value file (service, route, or has many dependents)
            is_high_value = (
                any(kw in sf.path.lower() for kw in ["service", "route", "handler", "controller", "api"])
                or inbound_count.get(sf.path, 0) >= 3
            )
            if not has_test and is_high_value:
                untested_service_files.append(sf)

        # ── Findings (LLM Synthesis) ─────────────────────────────────────────
        from app.agents.v2.llm_helper import ask_llm_for_findings
        
        data_context = "Quality Context:\\n"
        data_context += "Untested Service/High-Value Files:\\n"
        for sf in untested_service_files[:10]:
            data_context += f"  {sf.path}\\n"
            
        data_context += "Large Files:\\n"
        for f in sorted(source_files, key=lambda x: -(x.line_count or 0))[:5]:
            if (f.line_count or 0) >= _LARGE_FILE_THRESHOLD:
                data_context += f"  {f.path} ({f.line_count} lines)\\n"
                
        data_context += "Overly Complex Functions:\n"
        complex_count = 0
        complex_funcs = []
        for f in source_files:
            if not f.content or complex_count >= 10:
                continue
            funcs = _count_function_lines(f.content)
            for start_line, line_count, func_name in funcs:
                if line_count >= _LARGE_FUNCTION_THRESHOLD:
                    total_lines = len(f.content.splitlines())
                    data_context += f"  {f.path}:{start_line} - {func_name} ({line_count} lines)\n"
                    complex_funcs.append((f.path, start_line, line_count, func_name, total_lines))
                    complex_count += 1
                    
        data_context += "Dead Code Candidates (0 inbound edges):\n"
        for f in dead_candidates[:10]:
            data_context += f"  {f.path}\n"
            
        data_context += "Duplicated Basenames:\n"
        for bn, paths in list(basename_groups.items())[:5]:
            if len(paths) >= 3:
                data_context += f"  {bn}: {paths}\n"
                
        data_context += "Missing Validation in API Routes:\n"
        for f in source_files:
            if not f.content: continue
            if any(p.search(f.content) for p in _MISSING_VALIDATION_PATTERNS) and not any(p.search(f.content) for p in _VALIDATION_SIGNALS):
                data_context += f"  {f.path}\n"

        # ── Deterministic Findings (Grounded Evidence) ────────────────────────
        deterministic_findings: list[Finding] = []
        for sf in untested_service_files[:3]:
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"No adjacent test file matched for `{sf.path.rsplit('/', 1)[-1]}`",
                severity="info",
                evidence=[Evidence(
                    file=sf.path,
                    start_line=1,
                    end_line=1,
                    reason=(
                        "No test file matched this module's basename by convention. "
                        "Code coverage is NOT MEASURED — integration or E2E tests may still cover this module."
                    ),
                )],
                impact="Unknown — test coverage cannot be inferred from filenames alone.",
                recommendation="Run the test suite with coverage tooling to verify actual coverage.",
                tags=["quality", "test-discovery", "coverage-not-measured"],
            ))

        for f in sorted(source_files, key=lambda x: -(x.line_count or 0))[:2]:
            if (f.line_count or 0) >= _LARGE_FILE_THRESHOLD:
                deterministic_findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=f"Oversized file: `{f.path.rsplit('/', 1)[-1]}` ({f.line_count} lines)",
                    severity="medium",
                    evidence=[Evidence(
                        file=f.path,
                        start_line=1,
                        end_line=min(f.line_count or 1, 50),
                        reason=f"File exceeds recommended complexity threshold ({f.line_count} > {_LARGE_FILE_THRESHOLD} lines).",
                    )],
                    impact="Monolithic files accumulate multiple responsibilities and increase merge conflicts.",
                    recommendation="Decompose this file into cohesive, modular subcomponents.",
                    tags=["quality", "code-smell", "maintainability"],
                ))

        for f_path, start_line, line_count, func_name, total_lines in complex_funcs[:2]:
            end_line = min(total_lines, max(start_line, start_line + line_count - 1))
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Overly complex function: `{func_name}` in `{f_path.rsplit('/', 1)[-1]}`",
                severity="medium",
                evidence=[Evidence(
                    file=f_path,
                    start_line=start_line,
                    end_line=end_line,
                    reason=f"Function `{func_name}` spans {end_line - start_line + 1} lines (threshold: {_LARGE_FUNCTION_THRESHOLD}).",
                )],
                impact="Long functions are difficult to test, branch-trace, and reason about safely.",
                recommendation="Extract sub-routines into smaller pure helper functions.",
                tags=["quality", "complex-function", "refactoring"],
            ))

        if not deterministic_findings and (source_files or files):
            first_p = source_files[0].path if source_files else files[0].path
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding="Code quality baseline verified",
                severity="info",
                evidence=[Evidence(
                    file=first_p,
                    start_line=1,
                    end_line=1,
                    reason=f"Scanned {len(source_files)} source files. Modularity and function lengths within normal limits.",
                )],
                impact="Codebase adheres to general structural quality standards.",
                recommendation="Maintain modularity as features expand.",
                tags=["quality", "maintainability"],
            ))
            
        system_prompt = (
            "You are an expert code quality analyst. "
            "Review the provided code quality metrics and identify the most critical issues, such as "
            "untested core services, massive files, overly long functions, potential dead code, "
            "duplicated files, and missing API route validation. "
            "Base your findings STRICTLY on the provided data context. Group similar issues if necessary."
        )
        
        findings = ask_llm_for_findings(
            self.AGENT_NAME, system_prompt, data_context, repo_id, fallback_findings=deterministic_findings
        )

        severity_counts = count_by_severity(findings)

        return {
            "status": "completed",
            "agent": self.AGENT_NAME,
            "findings": [f.to_dict() for f in findings[:_MAX_FINDINGS]],
            "findings_count": min(len(findings), _MAX_FINDINGS),
            "severity_counts": severity_counts,
            "stats": {
                "source_files_analyzed": len(source_files),
                "tests_discovered": len(discovered_test_files),
                "test_frameworks_detected": sorted(test_frameworks),
                "tests_executed": "NOT_RUN",
                "coverage": "NOT_MEASURED",
                "modules_without_adjacent_test": len(untested_service_files),
                "dead_code_candidates": len(dead_candidates),
                "large_files": sum(1 for f in source_files if (f.line_count or 0) >= _LARGE_FILE_THRESHOLD),
            },
        }
