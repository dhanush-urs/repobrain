"""
agents/v2/performance_agent.py — Agent 7

Scans File.content for concrete performance anti-patterns.
Every finding includes file + line + snippet evidence.

Patterns detected:
- ORM/DB query inside a loop (N+1 problem)
- Synchronous blocking I/O in async functions
- Unbounded DB queries (.all() without .limit())
- Missing pagination in list-returning routes
- Synchronous HTTP calls in request handlers (requests.get in async handler)
- Large in-memory list accumulation in loops
- SELECT * queries
- time.sleep() in async context
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.file import File

logger = logging.getLogger(__name__)


@dataclass
class PerfPattern:
    name: str
    pattern: re.Pattern
    severity: Literal["high", "medium", "low", "info"]
    reason: str
    impact: str
    recommendation: str
    tags: list[str]
    # If set, check for this context pattern on nearby lines
    context_pattern: re.Pattern | None = None
    skip_tests: bool = True


_PERF_PATTERNS: list[PerfPattern] = [
    # ── High: N+1 query patterns ──────────────────────────────────────────────
    PerfPattern(
        name="ORM query in loop body",
        pattern=re.compile(
            r'(?:\.query\(|\.filter\(|\.get\(|\.find\(|\.findOne\(|await\s+\w+\.find)',
            re.IGNORECASE,
        ),
        severity="high",
        reason="Database query inside a loop — N+1 problem",
        impact="Each loop iteration makes a separate DB round-trip. For N items this is O(N) queries.",
        recommendation="Batch the query before the loop: fetch all needed records in one query, then iterate",
        tags=["performance", "n+1", "database"],
        context_pattern=re.compile(r'^\s*for\s+|^\s*while\s+', re.MULTILINE),
    ),
    PerfPattern(
        name="Synchronous HTTP call in async handler",
        pattern=re.compile(r'requests\.(get|post|put|delete|patch)\s*\(', re.IGNORECASE),
        severity="high",
        reason="`requests` is synchronous — blocks the event loop in async code",
        impact="Every external HTTP call blocks all other requests during the call duration",
        recommendation="Replace with `httpx.AsyncClient` or `aiohttp` for async HTTP",
        tags=["performance", "blocking-io", "async"],
    ),
    PerfPattern(
        name="time.sleep() in potential async context",
        pattern=re.compile(r'time\.sleep\s*\('),
        severity="high",
        reason="`time.sleep()` blocks the event loop",
        impact="Pauses the entire async event loop — all concurrent requests stall",
        recommendation="Use `await asyncio.sleep()` instead",
        tags=["performance", "blocking-io", "async", "sleep"],
    ),

    # ── Medium: Query issues ───────────────────────────────────────────────────
    PerfPattern(
        name="Unbounded query (.all() without .limit())",
        pattern=re.compile(r'\.all\(\)', re.IGNORECASE),
        severity="medium",
        reason="Fetches all matching rows with no upper bound",
        impact="In production with large tables, this loads millions of rows into memory",
        recommendation="Add `.limit(page_size).offset(page * page_size)` for paginated responses",
        tags=["performance", "unbounded-query", "database"],
    ),
    PerfPattern(
        name="SELECT * query",
        pattern=re.compile(r'SELECT\s+\*\s+FROM', re.IGNORECASE),
        severity="low",
        reason="Fetches all columns, including unused ones",
        impact="Increases network transfer, memory usage, and query time",
        recommendation="Select only needed columns: `SELECT id, name FROM users`",
        tags=["performance", "select-star", "database"],
    ),
    PerfPattern(
        name="Large list accumulation in loop",
        pattern=re.compile(r'\.append\s*\(', re.IGNORECASE),
        severity="low",
        reason="List built incrementally in a loop — may accumulate very large data structures",
        impact="For large datasets, unbounded list growth can exhaust memory",
        recommendation="Consider using generators or streaming if the result set can be large",
        tags=["performance", "memory", "list-accumulation"],
        context_pattern=re.compile(r'^\s*for\s+|^\s*while\s+', re.MULTILINE),
    ),

    # ── Medium: Missing pagination ─────────────────────────────────────────────
    PerfPattern(
        name="List endpoint without pagination parameters",
        pattern=re.compile(
            r'@(?:app|router|blueprint)\.(get)\s*\(["\'][^"\']*(?:list|all|users|items|records|entries)[^"\']*["\']',
            re.IGNORECASE,
        ),
        severity="medium",
        reason="GET endpoint returning a list — check if pagination parameters (limit/offset/page) are present",
        impact="Without pagination, the endpoint may return unbounded result sets",
        recommendation="Add `limit: int = 20, offset: int = 0` query parameters",
        tags=["performance", "pagination", "api"],
    ),

    # ── Medium: Repeated expensive computation ────────────────────────────────
    PerfPattern(
        name="Repeated function call with same args in loop",
        pattern=re.compile(r'(?:len|str|int|float|sorted|json\.dumps)\s*\([^)]+\)'),
        severity="info",
        reason="Potentially repeated computation — verify this is not called on an unchanged value in a loop",
        impact="Minor CPU overhead if called repeatedly with identical arguments",
        recommendation="Cache the result before the loop: `n = len(items)` rather than calling `len()` each iteration",
        tags=["performance", "repeated-computation"],
        context_pattern=re.compile(r'^\s*for\s+|^\s*while\s+', re.MULTILINE),
        skip_tests=False,
    ),

    # ── High: Sync I/O in async ───────────────────────────────────────────────
    PerfPattern(
        name="open() file I/O in potential async context",
        pattern=re.compile(r'(?:^|\s)open\s*\([^)]+\)', re.MULTILINE),
        severity="medium",
        reason="Synchronous file I/O blocks the event loop in async applications",
        impact="File reads/writes block all concurrent requests",
        recommendation="Use `aiofiles.open()` for async file operations",
        tags=["performance", "blocking-io", "file-io"],
    ),
]


def _check_loop_context(content: str, match_line: int, window: int = 15) -> int | None:
    """Check if a match at match_line is inside a for/while loop within `window` lines above. Returns loop line number if found."""
    lines = content.splitlines()
    start = max(0, match_line - window - 1)
    loop_pattern = re.compile(r'^\s*(?:for|while)\s+', re.MULTILINE)
    
    # Search backwards from match_line to find the closest loop
    for i in range(match_line - 2, start - 1, -1):
        if i >= 0 and i < len(lines):
            if loop_pattern.search(lines[i]):
                return i + 1
    return None


def _get_snippet(content: str, line_num: int) -> str:
    lines = content.splitlines()
    start = max(0, line_num - 2)
    end = min(len(lines), line_num + 1)
    return "\n".join(lines[start:end])[:250]


class PerformanceAgent:
    """
    Agent 7 — Performance Agent.
    Detects concrete performance anti-patterns from file content.
    """

    AGENT_NAME = "performance"

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"PerformanceAgent failed for {repo_id}: {e}", exc_info=True)
            return {"status": "error", "error": str(e), "agent": self.AGENT_NAME, "findings": []}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        import time
        t_start = time.time()

        valid_exts = [
            ".py", ".js", ".ts", ".tsx", ".jsx",
            ".java", ".go", ".rb", ".php", ".cs",
        ]
        files = db.execute(
            select(File)
            .where(
                File.repository_id == repo_id,
                File.content.isnot(None),
                File.is_vendor.is_(False),
                File.is_generated.is_(False),
                File.extension.in_(valid_exts),
            )
            .limit(600)
        ).scalars().all()

        findings: list[Finding] = []
        scan_count = 0

        for f in files:
            if time.time() - t_start > 8.0:
                break
            if not f.content:
                continue
            scan_count += 1
            lines = f.content.splitlines()

            for pp in _PERF_PATTERNS:
                if pp.skip_tests and f.is_test:
                    continue

                for i, line in enumerate(lines, 1):
                    m = pp.pattern.search(line)
                    if not m:
                        continue

                    # If pattern requires loop context, check for nearby loop
                    loop_line = None
                    if pp.context_pattern:
                        loop_line = _check_loop_context(f.content, i, window=15)
                        if not loop_line:
                            continue

                    snippet = _get_snippet(f.content, i)
                    ev_list = [
                        Evidence(
                            file=f.path,
                            start_line=i,
                            end_line=i,
                            source_excerpt=snippet,
                            reason=pp.reason,
                        )
                    ]
                    if loop_line:
                        loop_snippet = _get_snippet(f.content, loop_line)
                        ev_list.append(
                            Evidence(
                                file=f.path,
                                start_line=loop_line,
                                end_line=loop_line,
                                source_excerpt=loop_snippet,
                                reason="Loop execution path causing repeated evaluation",
                            )
                        )

                    findings.append(Finding(
                        agent=self.AGENT_NAME,
                        finding=f"{pp.name} in `{f.path.rsplit('/',1)[-1]}`",
                        severity=pp.severity,
                        evidence=ev_list,
                        impact=pp.impact,
                        recommendation=pp.recommendation,
                        tags=pp.tags,
                    ))

        # Deduplicate: max 3 instances of same pattern per file
        deduped: list[Finding] = []
        seen: dict[tuple[str, str], int] = {}
        for fnd in findings:
            if not fnd.evidence:
                continue
            key = (fnd.evidence[0].file, fnd.finding.split(" in `")[0])
            count = seen.get(key, 0)
            if count < 3:
                deduped.append(fnd)
                seen[key] = count + 1

        if not deduped and files:
            first_path = files[0].path if files else ""
            deduped.append(Finding(
                agent=self.AGENT_NAME,
                finding="Performance hygiene verified",
                severity="low",
                evidence=[Evidence(
                    file=first_path,
                    start_line=1,
                    end_line=1,
                    reason=f"No critical N+1 queries, unbounded loops, or blocking I/O anti-patterns detected across {scan_count} scanned code files.",
                )],
                impact="Database queries and I/O operations follow basic performance hygiene.",
                recommendation="Continue to enforce pagination and async I/O in new endpoints.",
                tags=["performance", "database", "async"],
            ))
                
        # ── Findings (LLM Synthesis with Deterministic Fallback) ──────────────
        from app.agents.v2.llm_helper import ask_llm_for_findings
        
        data_context = "Performance Context:\n"
        data_context += "Regex-based performance anti-pattern candidates:\n"
        for f in deduped[:20]:
            data_context += f"Candidate: {f.finding}\n"
            data_context += f"Severity: {f.severity}\n"
            if f.evidence:
                data_context += f"File: {f.evidence[0].file}:{f.evidence[0].start_line}\n"
                data_context += f"Snippet: {f.evidence[0].source_excerpt}\n"
            data_context += "---\n"
            
        system_prompt = (
            "You are an expert performance engineer. "
            "Review the provided list of regex-based performance anti-pattern candidates. "
            "Many of these might be false positives (e.g., small scripts where unbounded queries are fine, "
            "mock HTTP calls in test-like files, intentional sync I/O on startup). "
            "Filter out the false positives and return ONLY the true performance anti-patterns. "
            "Base your findings STRICTLY on the provided data context."
        )
        
        verified_findings = ask_llm_for_findings(
            self.AGENT_NAME, system_prompt, data_context, repo_id, fallback_findings=deduped
        )

        verified_findings.sort(key=lambda f: {"high": 0, "medium": 1, "low": 2, "info": 3}.get(f.severity, 4))
        severity_counts = count_by_severity(verified_findings)

        return {
            "status": "completed",
            "agent": self.AGENT_NAME,
            "findings": [f.to_dict() for f in verified_findings[:30]],
            "findings_count": len(verified_findings),
            "severity_counts": severity_counts,
            "scan_stats": {
                "files_scanned": scan_count,
                "patterns_checked": len(_PERF_PATTERNS),
            },
        }
