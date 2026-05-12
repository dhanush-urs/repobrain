"""
auto_debug.py — Root cause finder for repository issues.

Pipeline:
  1. Classify the issue type (error, null, missing, dependency, logic)
  2. CodeAgent retrieves relevant files
  3. FlowAgent traces execution path from entry points
  4. RiskAgent identifies high-risk nodes in the path
  5. Pattern matcher finds mismatch patterns (missing return, unhandled exception, etc.)
  6. Output: root_cause, confidence, affected_path, suggested_fix

All deterministic — no LLM required (LLM used optionally for fix suggestion).
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict, deque
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.embedding_chunk import EmbeddingChunk

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Issue type classifier
# ---------------------------------------------------------------------------

_ISSUE_PATTERNS: list[tuple[str, list[str]]] = [
    ("null_reference",   ["null", "none", "nonetype", "nullpointer", "attributeerror", "undefined"]),
    ("unhandled_exception", ["exception", "error", "traceback", "500", "crash", "uncaught", "unhandled"]),
    ("missing_return",   ["missing return", "no return", "returns none", "void"]),
    ("wrong_dependency", ["import error", "modulenotfound", "cannot import", "no module", "dependency"]),
    ("type_mismatch",    ["typeerror", "type mismatch", "expected str", "expected int", "wrong type"]),
    ("auth_failure",     ["401", "403", "unauthorized", "forbidden", "permission denied", "auth"]),
    ("timeout",          ["timeout", "timed out", "deadline exceeded", "slow", "performance"]),
]


def classify_issue(issue: str) -> str:
    """Return the most likely issue type for the given description."""
    lower = issue.lower()
    for issue_type, keywords in _ISSUE_PATTERNS:
        if any(kw in lower for kw in keywords):
            return issue_type
    return "general_error"


# ---------------------------------------------------------------------------
# Pattern detectors — scan chunk content for mismatch patterns
# ---------------------------------------------------------------------------

_MISSING_RETURN_RE = re.compile(
    r"def\s+\w+\([^)]*\)[^:]*:\s*\n(?:\s+(?!return)[^\n]+\n)*\s*$",
    re.MULTILINE,
)
_UNHANDLED_EXCEPT_RE = re.compile(r"except\s*:", re.MULTILINE)
_NULL_USE_RE = re.compile(r"\.\w+\s*\(", re.MULTILINE)  # method call that could be on None
_BARE_RAISE_RE = re.compile(r"^\s*raise\s*$", re.MULTILINE)


def _detect_patterns(content: str) -> list[str]:
    """Return list of detected mismatch pattern names in the given code."""
    patterns = []
    if _UNHANDLED_EXCEPT_RE.search(content):
        patterns.append("bare_except")
    if _BARE_RAISE_RE.search(content):
        patterns.append("bare_raise")
    # Heuristic: function with no return statement
    if "def " in content and "return " not in content and len(content) > 100:
        patterns.append("no_return_in_function")
    # Heuristic: potential null dereference
    if re.search(r"=\s*None", content) and _NULL_USE_RE.search(content):
        patterns.append("potential_null_dereference")
    return patterns


# ---------------------------------------------------------------------------
# AutoDebugService
# ---------------------------------------------------------------------------

class AutoDebugService:
    """
    Root cause finder for repository issues.

    Usage:
        svc = AutoDebugService(db)
        result = svc.debug(repo_id="...", issue="API returns 500 error")
    """

    def __init__(self, db: Session):
        self.db = db

    def debug(self, repo_id: str, issue: str) -> dict:
        """
        Run the full auto-debug pipeline.

        Returns:
            {
                "issue_type": str,
                "root_cause": str,
                "confidence": float,
                "affected_path": list[str],
                "patterns_found": list[str],
                "risk_files": list[dict],
                "suggested_fix": str,
                "debug_trace": dict,
            }
        """
        trace: dict = {"steps": []}

        # Step 1: Classify issue
        issue_type = classify_issue(issue)
        trace["steps"].append(f"Issue classified as: {issue_type}")

        # Step 2: Find relevant files via embedding search
        relevant_chunks = self._retrieve_relevant_chunks(repo_id, issue)
        trace["steps"].append(f"Retrieved {len(relevant_chunks)} relevant chunks.")

        if not relevant_chunks:
            return self._not_found(issue_type, issue, trace)

        # Step 3: Trace execution path via dependency graph
        relevant_file_ids = list(dict.fromkeys(
            c.file_id for c in relevant_chunks if c.file_id
        ))
        affected_path, path_trace = self._trace_execution_path(repo_id, relevant_file_ids)
        trace["steps"].append(f"Traced execution path: {len(affected_path)} files.")
        trace["path_trace"] = path_trace

        # Step 4: Detect mismatch patterns in relevant chunks
        all_patterns: list[str] = []
        pattern_locations: list[dict] = []
        for chunk in relevant_chunks[:10]:
            content = chunk.content or ""
            found = _detect_patterns(content)
            if found:
                all_patterns.extend(found)
                fp = self._get_file_path(chunk.file_id)
                pattern_locations.append({
                    "file": fp,
                    "line": chunk.start_line,
                    "patterns": found,
                    "snippet": content[:200],
                })
        trace["steps"].append(f"Patterns detected: {list(set(all_patterns))}")

        # Step 5: Identify high-risk nodes in the path
        risk_files = self._get_risk_files(repo_id, affected_path)
        trace["steps"].append(f"Risk files in path: {len(risk_files)}")

        # Step 6: Build root cause hypothesis
        root_cause, confidence, suggested_fix = self._build_hypothesis(
            issue=issue,
            issue_type=issue_type,
            patterns=all_patterns,
            pattern_locations=pattern_locations,
            affected_path=affected_path,
            risk_files=risk_files,
            top_chunk=relevant_chunks[0],
        )
        trace["steps"].append(f"Root cause: {root_cause[:80]}")

        return {
            "issue_type": issue_type,
            "root_cause": root_cause,
            "confidence": confidence,
            "affected_path": affected_path[:10],
            "patterns_found": list(set(all_patterns)),
            "pattern_locations": pattern_locations[:5],
            "risk_files": risk_files[:5],
            "suggested_fix": suggested_fix,
            "debug_trace": trace,
        }

    # ── Private helpers ──────────────────────────────────────────────────────

    def _retrieve_relevant_chunks(
        self, repo_id: str, issue: str, top_k: int = 8
    ) -> list[EmbeddingChunk]:
        """Retrieve embedding chunks most relevant to the issue description."""
        try:
            from app.services.embedding_service import EmbeddingService
            svc = EmbeddingService(self.db)
            results = svc.hybrid_search(
                repository_id=repo_id,
                query=issue,
                top_k=top_k,
            )
            if not results:
                return []
            # Fetch actual chunk objects for content access
            chunk_ids = [r["chunk_id"] for r in results if r.get("chunk_id")]
            if not chunk_ids:
                return []
            chunks = list(self.db.execute(
                select(EmbeddingChunk).where(EmbeddingChunk.id.in_(chunk_ids))
            ).scalars().all())
            # Preserve search order
            id_order = {cid: i for i, cid in enumerate(chunk_ids)}
            chunks.sort(key=lambda c: id_order.get(c.id, 999))
            return chunks
        except Exception as e:
            logger.warning(f"AutoDebug chunk retrieval failed: {e}")
            return []

    def _trace_execution_path(
        self, repo_id: str, start_file_ids: list[str], depth: int = 3
    ) -> tuple[list[str], list[dict]]:
        """BFS over dependency graph from start files. Returns (file_paths, trace)."""
        try:
            edge_rows = list(self.db.execute(
                select(
                    DependencyEdge.source_file_id,
                    DependencyEdge.target_file_id,
                    DependencyEdge.edge_type,
                ).where(
                    DependencyEdge.repository_id == repo_id,
                    DependencyEdge.source_file_id.isnot(None),
                    DependencyEdge.target_file_id.isnot(None),
                )
            ).all())

            if not edge_rows:
                return self._file_ids_to_paths(start_file_ids), []

            # Build adjacency
            outgoing: dict[str, list[tuple[str, str]]] = defaultdict(list)
            for src, tgt, etype in edge_rows:
                outgoing[src].append((tgt, etype))

            visited: set[str] = set()
            path_trace: list[dict] = []
            queue: deque[tuple[str, int]] = deque()

            for fid in start_file_ids[:3]:
                queue.append((fid, 0))
                visited.add(fid)

            while queue:
                fid, d = queue.popleft()
                if d >= depth:
                    continue
                for tgt, etype in outgoing.get(fid, [])[:5]:
                    if tgt not in visited:
                        visited.add(tgt)
                        path_trace.append({
                            "from": fid,
                            "to": tgt,
                            "edge_type": etype,
                            "depth": d + 1,
                        })
                        queue.append((tgt, d + 1))

            all_ids = list(visited)
            return self._file_ids_to_paths(all_ids), path_trace

        except Exception as e:
            logger.warning(f"AutoDebug path trace failed: {e}")
            return self._file_ids_to_paths(start_file_ids), []

    def _file_ids_to_paths(self, file_ids: list[str]) -> list[str]:
        if not file_ids:
            return []
        rows = list(self.db.execute(
            select(File.id, File.path).where(File.id.in_(file_ids))
        ).all())
        id_to_path = {r[0]: r[1] for r in rows}
        return [id_to_path[fid] for fid in file_ids if fid in id_to_path]

    def _get_file_path(self, file_id: str | None) -> str:
        if not file_id:
            return "unknown"
        row = self.db.execute(
            select(File.path).where(File.id == file_id)
        ).scalar_one_or_none()
        return row or "unknown"

    def _get_risk_files(self, repo_id: str, file_paths: list[str]) -> list[dict]:
        """Return risk info for files in the affected path."""
        try:
            from app.services.risk_service import RiskService
            svc = RiskService(self.db)
            hotspots = svc.get_hotspots(repo_id, limit=50)
            path_set = set(file_paths)
            return [
                h for h in hotspots
                if h.get("path") in path_set or h.get("path", "").split("/")[-1] in {
                    p.split("/")[-1] for p in file_paths
                }
            ][:10]
        except Exception as e:
            logger.warning(f"AutoDebug risk lookup failed: {e}")
            return []

    def _build_hypothesis(
        self,
        issue: str,
        issue_type: str,
        patterns: list[str],
        pattern_locations: list[dict],
        affected_path: list[str],
        risk_files: list[dict],
        top_chunk: EmbeddingChunk,
    ) -> tuple[str, float, str]:
        """
        Build root cause hypothesis from all evidence.
        Returns (root_cause, confidence, suggested_fix).
        """
        confidence = 0.0
        root_cause_parts: list[str] = []
        fix_parts: list[str] = []

        top_file = self._get_file_path(top_chunk.file_id)
        top_line = top_chunk.start_line or "?"

        # Pattern-based root cause (highest confidence)
        if "bare_except" in patterns and issue_type == "unhandled_exception":
            root_cause_parts.append(
                f"Bare `except:` clause in {top_file.split('/')[-1]} "
                f"(line {top_line}) silently swallows exceptions."
            )
            fix_parts.append(
                "Replace `except:` with `except SpecificException as e:` "
                "and log or re-raise the error."
            )
            confidence = 0.82

        elif "potential_null_dereference" in patterns and issue_type == "null_reference":
            root_cause_parts.append(
                f"Potential null dereference in {top_file.split('/')[-1]} "
                f"(line {top_line}): variable assigned None then used without null check."
            )
            fix_parts.append(
                "Add null check before method call: "
                "`if obj is not None: obj.method()`"
            )
            confidence = 0.78

        elif "no_return_in_function" in patterns and issue_type == "missing_return":
            root_cause_parts.append(
                f"Function in {top_file.split('/')[-1]} (line {top_line}) "
                "has no return statement — returns None implicitly."
            )
            fix_parts.append(
                "Add explicit return statement or change return type annotation."
            )
            confidence = 0.75

        elif "bare_raise" in patterns:
            root_cause_parts.append(
                f"Bare `raise` in {top_file.split('/')[-1]} (line {top_line}) "
                "re-raises without context."
            )
            fix_parts.append("Use `raise SpecificError('message') from e` for clarity.")
            confidence = 0.65

        # Risk-based root cause (medium confidence)
        if not root_cause_parts and risk_files:
            top_risk = risk_files[0]
            risk_name = top_risk.get("path", "?").split("/")[-1]
            inbound = top_risk.get("inbound_dependencies", 0)
            root_cause_parts.append(
                f"High-risk file `{risk_name}` (risk score: {top_risk.get('risk_score', 0):.1f}, "
                f"{inbound} dependents) is in the execution path and may be the source of the issue."
            )
            fix_parts.append(
                f"Inspect `{risk_name}` — it has {inbound} dependent files. "
                "A bug here would cascade broadly."
            )
            confidence = 0.55

        # Retrieval-based root cause (lower confidence)
        if not root_cause_parts:
            snippet = (top_chunk.content or "")[:150].strip()
            root_cause_parts.append(
                f"Most relevant code found in `{top_file.split('/')[-1]}` "
                f"(line {top_line}): `{snippet}`"
            )
            fix_parts.append(
                f"Review `{top_file.split('/')[-1]}` around line {top_line} "
                "for the reported issue."
            )
            confidence = 0.40

        # Boost confidence if multiple signals agree
        if len(patterns) >= 2:
            confidence = min(0.92, confidence + 0.08)
        if risk_files and root_cause_parts:
            confidence = min(0.92, confidence + 0.05)

        root_cause = " ".join(root_cause_parts)
        suggested_fix = " ".join(fix_parts)

        return root_cause, round(confidence, 2), suggested_fix

    def _not_found(self, issue_type: str, issue: str, trace: dict) -> dict:
        return {
            "issue_type": issue_type,
            "root_cause": "Not found in repository context",
            "confidence": 0.0,
            "affected_path": [],
            "patterns_found": [],
            "pattern_locations": [],
            "risk_files": [],
            "suggested_fix": "No relevant code found. Ensure the repository is indexed and embedded.",
            "debug_trace": trace,
        }
