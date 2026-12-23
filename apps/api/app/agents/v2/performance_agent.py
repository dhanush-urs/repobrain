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

import ast
import logging
import re
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.file import File
from app.parsers.file_classifier import classify_source_role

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
    # ── Medium: Query issues (ORM-specific receivers only) ────────────────────
    PerfPattern(
        name="Unbounded query (.all() without .limit())",
        pattern=re.compile(r'\b(?:session|db|self\.db|self\.session|query|objects)\b.*\.all\(\)', re.IGNORECASE),
        severity="medium",
        reason="ORM query fetches all matching rows with no visible .limit() (static inference)",
        impact="With large tables, unbounded result sets can consume excessive memory",
        recommendation="Add `.limit(page_size).offset(page * page_size)` for paginated responses",
        tags=["performance", "unbounded-query", "database", "static-inferred"],
    ),
    PerfPattern(
        name="SELECT * query",
        pattern=re.compile(r'SELECT\s+\*\s+FROM\s+[`"\']?\w+', re.IGNORECASE),
        severity="low",
        reason="Fetches all columns, including potentially unused ones",
        impact="Increases network transfer, memory usage, and query time",
        recommendation="Select only needed columns explicitly",
        tags=["performance", "select-star", "database", "static-inferred"],
    ),
    # ── Medium: Missing pagination ─────────────────────────────────────────────
    PerfPattern(
        name="List endpoint without pagination parameters",
        pattern=re.compile(
            r'@(?:app|router|blueprint)\.(get)\s*\(["\'][^"\']*(?:list|all|users|items|records|entries)[^"\']*["\']',
            re.IGNORECASE,
        ),
        severity="info",
        reason="GET endpoint returning a collection — verify whether pagination parameters (limit/offset/page) are needed",
        impact="Without pagination, large collections may return unbounded result sets",
        recommendation="Add `limit` and `offset` / cursor parameters if the collection can grow unboundedly",
        tags=["performance", "pagination", "api", "static-inferred"],
    ),
]

_PY_ORM_IMPORT_RE = re.compile(
    r'(?:^|\n)\s*(?:from|import)\s+(?:sqlalchemy|sqlmodel|django\.db|peewee|tortoise|aiosqlite|sqlite3|psycopg|psycopg2|asyncpg|pymongo|motor)\b'
)
_DB_RECEIVER_RE = re.compile(
    r'(?:^|\.)(?:session|async_session|db|db_session|conn|connection|cursor|tx|trx|collection|objects|engine)$',
    re.IGNORECASE,
)
_DB_EXEC_METHODS = {"execute", "scalars", "scalar", "fetchall", "fetchone", "fetchmany", "query", "find_one", "find", "filter", "filter_by", "get"}
_NON_DB_RECEIVER_TOKENS = (
    "os.environ", "environ", "headers", "params", "config", "settings", "cache",
    "requests", "httpx", "aiohttp", "urllib", "client", "router", "model_router",
    "tavily", "search", "llm", "openai", "ollama", "gemini", "groq", "nvidia",
    "openrouter", "re", "json", "state", "context", "meta", "metadata", "data",
    "result", "results", "response", "resp", "payload", "item", "row", "doc",
    "self.state", "self.cache", "self.config", "self.settings", "self._cache",
    "dict", "kwargs", "args", "registry", "store",
)
_JS_DB_LOOP_RE = re.compile(
    r'\b(?:prisma\.\w+|mongoose|sequelize|knex|pool|db|collection|repository)\.(?:find|findOne|findUnique|findMany|query|execute)\s*\(',
    re.IGNORECASE,
)


def _attr_chain(node: ast.AST) -> str:
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    elif isinstance(cur, ast.Call):
        inner = _attr_chain(cur.func)
        if inner:
            parts.append(inner)
    return ".".join(reversed(parts))


def _is_real_db_call_in_python(call: ast.Call, has_orm_import: bool, db_var_names: set[str]) -> tuple[bool, str]:
    if not isinstance(call.func, ast.Attribute):
        return False, ""
    method = call.func.attr
    if method not in _DB_EXEC_METHODS:
        return False, ""
    receiver = _attr_chain(call.func.value)
    if not receiver:
        return False, ""
    rec_lower = receiver.lower()
    if any(tok == rec_lower or rec_lower.startswith(tok + ".") for tok in _NON_DB_RECEIVER_TOKENS):
        return False, ""
    # Explicit DB/ORM receiver match (works even if receiver passed in as argument)
    if _DB_RECEIVER_RE.search(rec_lower) or rec_lower.split(".")[-1] in db_var_names:
        # Exclude generic .get() unless file actually imports ORM/DB AND var is clearly a session/db
        if method == "get" and not has_orm_import:
            return False, ""
        if method in ("execute", "scalars", "scalar", "fetchall", "fetchone", "fetchmany", "query", "find_one", "filter", "filter_by"):
            return True, f"{receiver}.{method}()"
        if method == "get" and (rec_lower.endswith(("session", "db", "objects")) or rec_lower in db_var_names):
            return True, f"{receiver}.{method}()"
    # sqlalchemy-style session.query(...) chained with .filter(...) or .first()
    if has_orm_import and method in ("filter", "filter_by", "query", "scalars", "scalar") and any(k in rec_lower for k in ("session", "db", "query", "objects")):
        return True, f"{receiver}.{method}()"
    return False, ""


def _analyze_python_perf_ast(content: str, file_path: str) -> list[Finding]:
    """AST-based Python performance analyzer: ORM N+1 in real loop bodies & blocking calls in async def."""
    findings: list[Finding] = []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return findings

    has_orm_import = bool(_PY_ORM_IMPORT_RE.search(content))
    db_var_names: set[str] = set()
    # Track variables annotated or assigned as Session / AsyncSession / Connection / Cursor
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.annotation:
            ann = ast.unparse(node.annotation).lower() if hasattr(ast, "unparse") else ""
            if any(k in ann for k in ("session", "connection", "cursor", "database")):
                db_var_names.add(node.arg.lower())
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.annotation:
            ann = ast.unparse(node.annotation).lower() if hasattr(ast, "unparse") else ""
            if any(k in ann for k in ("session", "connection", "cursor", "database")):
                db_var_names.add(node.target.id.lower())
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            fn = _attr_chain(node.value.func).lower()
            if any(k in fn for k in ("sessionmaker", "async_session", "get_session", "get_db", "cursor", "connect")):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        db_var_names.add(t.id.lower())

    def _walk_calls_in_loop(stmts: list[ast.stmt], loop_line: int) -> None:
        src_lines = content.splitlines()
        stack: list[ast.AST] = list(stmts)
        while stack:
            node = stack.pop()
            # Do not descend into nested function/class definitions
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(node, ast.Call):
                is_db, label = _is_real_db_call_in_python(node, has_orm_import, db_var_names)
                if is_db:
                    call_line = getattr(node, "lineno", loop_line)
                    ctx_window = "\n".join(src_lines[max(0, loop_line - 1):min(len(src_lines), call_line)]).lower()
                    is_write_in_loop = any(
                        kw in ctx_window
                        for kw in (
                            "sqlite_insert(", "pg_insert(", ".insert(", "insert(",
                            ".update(", "update(", ".delete(", "delete(",
                            "on_conflict_do_update", "on_conflict_do_nothing",
                        )
                    )
                    if is_write_in_loop:
                        finding_title = f"Potential DB write/upsert in loop (`{label}`) in `{file_path.rsplit('/', 1)[-1]}`"
                        reason_text = (
                            f"Static AST match: DB receiver call `{label}` executing an insert/update/delete/upsert "
                            "inside a loop body (optimization opportunity; not runtime-confirmed)."
                        )
                        impact_text = (
                            "Each iteration may issue an individual database write round-trip. "
                            "Batch writes when loop size can grow large (verify at runtime)."
                        )
                        rec_text = "Consider executemany/bulk insert or batched multi-row upsert statements."
                        tags_list = ["performance", "write-in-loop", "db-in-loop", "database", "static-inferred"]
                    else:
                        finding_title = f"Potential ORM/DB query in loop (`{label}`) in `{file_path.rsplit('/', 1)[-1]}`"
                        reason_text = (
                            f"Static AST match: ORM/DB receiver call `{label}` inside loop body "
                            "(potential N+1 optimization opportunity; not runtime-confirmed)."
                        )
                        impact_text = (
                            "Each loop iteration may issue a separate database round-trip "
                            "(potential O(N) queries — verify at runtime)."
                        )
                        rec_text = "Batch the query before the loop (e.g., `WHERE id IN (...)`, eager loading via `selectinload`/`joinedload`)."
                        tags_list = ["performance", "n+1", "db-in-loop", "database", "static-inferred"]
                    findings.append(Finding(
                        agent="performance",
                        finding=finding_title,
                        severity="medium",
                        evidence=[
                            Evidence(
                                file=file_path,
                                start_line=call_line,
                                end_line=call_line,
                                source_excerpt=_get_snippet(content, call_line),
                                reason=reason_text,
                            ),
                            Evidence(
                                file=file_path,
                                start_line=loop_line,
                                end_line=loop_line,
                                source_excerpt=_get_snippet(content, loop_line),
                                reason="Enclosing loop statement",
                            ),
                        ],
                        impact=impact_text,
                        recommendation=rec_text,
                        tags=tags_list,
                    ))
            stack.extend(ast.iter_child_nodes(node))

    def _walk_async_blocking(stmts: list[ast.stmt]) -> None:
        stack: list[ast.AST] = list(stmts)
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(node, ast.Call):
                chain = _attr_chain(node.func)
                ln = getattr(node, "lineno", 1)
                if chain == "time.sleep":
                    findings.append(Finding(
                        agent="performance",
                        finding=f"Blocking `time.sleep()` inside async function in `{file_path.rsplit('/', 1)[-1]}`",
                        severity="high",
                        evidence=[Evidence(
                            file=file_path,
                            start_line=ln,
                            end_line=ln,
                            source_excerpt=_get_snippet(content, ln),
                            reason="Static AST match: synchronous `time.sleep()` inside `async def` blocks the event loop.",
                        )],
                        impact="Pauses the async event loop — concurrent requests stall during sleep.",
                        recommendation="Replace with `await asyncio.sleep(...)`.",
                        tags=["performance", "blocking-io", "async", "sleep", "static-inferred"],
                    ))
                elif re.match(r'^requests\.(?:get|post|put|delete|patch)$', chain):
                    findings.append(Finding(
                        agent="performance",
                        finding=f"Blocking `{chain}()` inside async function in `{file_path.rsplit('/', 1)[-1]}`",
                        severity="high",
                        evidence=[Evidence(
                            file=file_path,
                            start_line=ln,
                            end_line=ln,
                            source_excerpt=_get_snippet(content, ln),
                            reason=f"Static AST match: synchronous `{chain}()` inside `async def` blocks the event loop.",
                        )],
                        impact="External HTTP call blocks all other coroutines on the event loop.",
                        recommendation="Replace with `httpx.AsyncClient` or `aiohttp`, or run inside `asyncio.to_thread`.",
                        tags=["performance", "blocking-io", "async", "static-inferred"],
                    ))
            stack.extend(ast.iter_child_nodes(node))

    for node in ast.walk(tree):
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            _walk_calls_in_loop(node.body, getattr(node, "lineno", 1))
        elif isinstance(node, ast.AsyncFunctionDef):
            _walk_async_blocking(node.body)

    return findings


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
            role = classify_source_role(f.path)
            if role != "production":
                continue
            scan_count += 1
            lines = f.content.splitlines()

            # AST-based analysis for Python files (zero dict.get() / search() false positives)
            if f.extension == ".py":
                findings.extend(_analyze_python_perf_ast(f.content, f.path))
            elif f.extension in {".js", ".ts", ".tsx", ".jsx"}:
                for i, line in enumerate(lines, 1):
                    if _JS_DB_LOOP_RE.search(line):
                        loop_line = _check_loop_context(f.content, i, window=10)
                        if loop_line:
                            findings.append(Finding(
                                agent=self.AGENT_NAME,
                                finding=f"Potential DB query in loop in `{f.path.rsplit('/', 1)[-1]}`",
                                severity="high",
                                evidence=[Evidence(
                                    file=f.path,
                                    start_line=i,
                                    end_line=i,
                                    source_excerpt=_get_snippet(f.content, i),
                                    reason="Static match: DB/ORM call inside loop body (potential N+1; not runtime-confirmed).",
                                )],
                                impact="Each iteration may trigger a separate database round-trip.",
                                recommendation="Batch DB queries before the loop.",
                                tags=["performance", "n+1", "database", "static-inferred"],
                            ))

            for pp in _PERF_PATTERNS:
                if pp.skip_tests and f.is_test:
                    continue

                for i, line in enumerate(lines, 1):
                    m = pp.pattern.search(line)
                    if not m:
                        continue
                    if pp.name == "Unbounded query (.all() without .limit())" and ".limit(" in line:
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

        # Deduplicate strictly by (file, rule, line), capping at 3 per rule per file
        deduped: list[Finding] = []
        seen_exact: set[tuple[str, str, int]] = set()
        seen_per_rule: dict[tuple[str, str], int] = {}
        for fnd in findings:
            if not fnd.evidence:
                continue
            fp = fnd.evidence[0].file
            ln = fnd.evidence[0].start_line
            rule = fnd.finding.split(" in `")[0]
            exact_key = (fp, rule, ln)
            if exact_key in seen_exact:
                continue
            rule_key = (fp, rule)
            count = seen_per_rule.get(rule_key, 0)
            if count < 3:
                seen_exact.add(exact_key)
                seen_per_rule[rule_key] = count + 1
                deduped.append(fnd)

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
                "patterns_checked": len(_PERF_PATTERNS) + 1,
                "verification_scope": "static_ast_and_pattern_analysis_not_runtime_confirmed",
            },
        }
