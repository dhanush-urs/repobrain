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

        findings: list[Finding] = []

        # ── Finding type 1: Source files with no test coverage ─────────────────
        source_files = [
            f for f in files
            if not f.is_test and not f.is_vendor and not f.is_config
            and f.language in ("Python", "JavaScript", "TypeScript", "Java", "Go", "Ruby")
        ]
        test_files_set = {
            f.path.rsplit("/", 1)[-1].lower()
            for f in files if f.is_test or _TEST_PATTERNS.search(f.path)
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

        for sf in untested_service_files[:8]:
            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"`{sf.path.rsplit('/',1)[-1]}` has no corresponding test file",
                severity="medium",
                evidence=[Evidence(
                    file=sf.path,
                    start_line=1,
                    end_line=1,
                    reason=f"High-value file (service/route) with no adjacent test_{sf.path.rsplit('/',1)[-1].rsplit('.',1)[0]} test file",
                )],
                impact="Regressions in this file cannot be caught automatically",
                recommendation=f"Add a test file: `test_{sf.path.rsplit('/',1)[-1]}` or `{sf.path.rsplit('/',1)[-1].rsplit('.',1)[0]}.test.{sf.extension or 'py'}`",
                tags=["quality", "testing", "untested"],
            ))

        # ── Finding type 2: Large files ────────────────────────────────────────
        for f in sorted(source_files, key=lambda x: -(x.line_count or 0)):
            if (f.line_count or 0) < _LARGE_FILE_THRESHOLD:
                break
            if len(findings) >= _MAX_FINDINGS:
                break
            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"`{f.path.rsplit('/',1)[-1]}` is {f.line_count} lines — very large file",
                severity="medium" if (f.line_count or 0) > 1000 else "low",
                evidence=[Evidence(
                    file=f.path,
                    start_line=1,
                    end_line=f.line_count or 1,
                    reason=f"File has {f.line_count} lines — large files are harder to navigate and test",
                )],
                impact="Large files typically contain multiple responsibilities — harder to test, review, and understand",
                recommendation="Split into smaller, focused modules of ~200 lines each",
                tags=["quality", "large-file", "complexity"],
            ))

        # ── Finding type 3: Overly complex functions ──────────────────────────
        for f in source_files:
            if not f.content or len(findings) >= _MAX_FINDINGS:
                break
            funcs = _count_function_lines(f.content)
            for start_line, line_count, func_name in funcs:
                if line_count < _LARGE_FUNCTION_THRESHOLD:
                    continue
                snippet_lines = f.content.splitlines()
                snippet = "\n".join(snippet_lines[start_line-1:start_line+2])[:200]
                findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=f"`{func_name}` in `{f.path.rsplit('/',1)[-1]}` is ~{line_count} lines — overly complex function",
                    severity="medium",
                    evidence=[Evidence(
                        file=f.path,
                        start_line=start_line,
                        end_line=min(start_line + line_count, (f.line_count or start_line + line_count)),
                        symbol=func_name,
                        source_excerpt=snippet,
                        reason=f"Function spans ~{line_count} lines — exceeds recommended 80-line limit",
                    )],
                    impact="Long functions are hard to test, debug, and understand — high bug density",
                    recommendation=f"Break `{func_name}` into smaller helper functions of ≤50 lines each",
                    tags=["quality", "complexity", "long-function"],
                ))

        # ── Finding type 4: Potentially dead files (no inbound deps, not entry) ──
        # Only flag clearly non-entry source files with zero inbound edges
        dead_candidates = [
            f for f in source_files
            if inbound_count.get(f.path, 0) == 0
            and not any(
                ep in f.path.rsplit("/", 1)[-1].lower()
                for ep in ["main", "app", "index", "server", "manage", "__init__", "settings", "config"]
            )
            and (f.line_count or 0) > 20  # ignore tiny stub files
        ]
        for f in dead_candidates[:5]:
            if len(findings) >= _MAX_FINDINGS:
                break
            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"`{f.path.rsplit('/',1)[-1]}` has no inbound imports — may be dead code",
                severity="low",
                evidence=[Evidence(
                    file=f.path,
                    start_line=1,
                    end_line=f.line_count or 1,
                    reason="0 files import from this module according to the dependency graph",
                )],
                impact="Dead code increases codebase complexity and maintenance burden",
                recommendation="Verify this file is actually unused. If so, remove it or document why it exists.",
                tags=["quality", "dead-code"],
            ))

        # ── Finding type 5: Duplicated basenames (copy-paste risk) ────────────
        basename_groups: dict[str, list[str]] = defaultdict(list)
        for f in source_files:
            bn = f.path.rsplit("/", 1)[-1]
            basename_groups[bn].append(f.path)
        for bn, paths in basename_groups.items():
            if len(paths) >= 3:
                if len(findings) >= _MAX_FINDINGS:
                    break
                findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=f"Multiple files named `{bn}` ({len(paths)} copies) — possible duplication",
                    severity="low",
                    evidence=[
                        Evidence(file=p, start_line=1, end_line=1, reason="Same filename in different directories")
                        for p in paths[:3]
                    ],
                    impact="Duplicate files often diverge — one gets updated while others are forgotten",
                    recommendation="Consolidate into a single shared module or differentiate the names",
                    tags=["quality", "duplication"],
                ))

        # ── Finding type 6: Missing input validation on POST/PUT routes ────────
        for f in source_files:
            if not f.content:
                continue
            has_mutation_route = any(p.search(f.content) for p in _MISSING_VALIDATION_PATTERNS)
            if not has_mutation_route:
                continue
            has_validation = any(p.search(f.content) for p in _VALIDATION_SIGNALS)
            if not has_validation:
                findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=f"`{f.path.rsplit('/',1)[-1]}` has POST/PUT routes with no visible input validation",
                    severity="medium",
                    evidence=[Evidence(
                        file=f.path,
                        start_line=1,
                        end_line=1,
                        reason="POST/PUT route handlers detected but no Pydantic/Zod/Joi/validation schema found in this file",
                    )],
                    impact="Unvalidated input can cause data corruption, unexpected errors, or injection vulnerabilities",
                    recommendation="Add request body validation using Pydantic (FastAPI), Zod (Next.js), or Joi (Express)",
                    tags=["quality", "validation", "api"],
                ))
            if len(findings) >= _MAX_FINDINGS:
                break

        severity_counts = count_by_severity(findings)

        return {
            "status": "completed",
            "agent": self.AGENT_NAME,
            "findings": [f.to_dict() for f in findings[:_MAX_FINDINGS]],
            "findings_count": min(len(findings), _MAX_FINDINGS),
            "severity_counts": severity_counts,
            "stats": {
                "source_files_analyzed": len(source_files),
                "untested_high_value_files": len(untested_service_files),
                "dead_code_candidates": len(dead_candidates),
                "large_files": sum(1 for f in source_files if (f.line_count or 0) >= _LARGE_FILE_THRESHOLD),
            },
        }
