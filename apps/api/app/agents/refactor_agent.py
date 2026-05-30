"""
refactor_agent.py — Identifies refactoring opportunities from structural signals.

Reads from DB: Files (line_count, parse_status), Symbols (symbol_type, start_line, end_line),
DependencyEdge (source_ref, target_ref). No LLM required.
"""
from __future__ import annotations
import logging
from sqlalchemy.orm import Session
from sqlalchemy import select, func

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)

_LARGE_FILE_LINES = 500
_LARGE_SYMBOL_LINES = 80   # lines = end_line - start_line
_HIGH_FAN_IN = 8            # imported by many modules
_HIGH_FAN_OUT = 12          # imports many modules


class RefactorAgent:
    """Deterministic refactoring opportunity detection agent."""

    def refine(self, base: dict, context: dict) -> dict:
        """Pass 2 — cross-reference refactor opportunities against risk files."""
        try:
            risk = context.get("risk", {})
            top_risks = risk.get("top_risks", [])
            risk_files = {r.get("path", r.get("file", "")) for r in top_risks if r.get("path") or r.get("file")}

            # Mark opportunities that overlap with risk files as higher priority
            for opp in base.get("opportunities", []):
                if opp.get("file") in risk_files:
                    opp["also_high_risk"] = True
                    opp["priority"] = "high"

            return {**base, "collaboration_status": "refined"}
        except Exception as e:
            logger.warning(f"RefactorAgent.refine failed: {e}")
            return {**base, "collaboration_status": "error", "collaboration_error": str(e)}

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error("[RefactorAgent] failed repo=%s: %s", repo_id, e, exc_info=True)
            return {"status": "error", "error": str(e), "summary": "Refactor analysis failed."}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        repo = db.get(Repository, repo_id)
        if not repo:
            return {"status": "error", "summary": "Repository not found."}

        # Large files
        large_files = db.execute(
            select(File.path, File.line_count)
            .where(
                File.repository_id == repo_id,
                File.line_count >= _LARGE_FILE_LINES,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
                File.file_kind == "source",
            )
            .order_by(File.line_count.desc())
            .limit(10)
        ).all()

        # Large symbols (long functions/classes) — use end_line - start_line as proxy for length
        large_symbols = db.execute(
            select(
                Symbol.name,
                File.path,
                (Symbol.end_line - Symbol.start_line).label("sym_lines"),
                Symbol.symbol_type,
            )
            .join(File, Symbol.file_id == File.id)
            .where(
                Symbol.repository_id == repo_id,
                (Symbol.end_line - Symbol.start_line) >= _LARGE_SYMBOL_LINES,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
            .order_by((Symbol.end_line - Symbol.start_line).desc())
            .limit(10)
        ).all()

        # High fan-in files (many things depend on them — central coupling risk)
        fan_in = db.execute(
            select(DependencyEdge.target_ref, func.count(DependencyEdge.id).label("cnt"))
            .where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.target_ref.isnot(None),
            )
            .group_by(DependencyEdge.target_ref)
            .having(func.count(DependencyEdge.id) >= _HIGH_FAN_IN)
            .order_by(func.count(DependencyEdge.id).desc())
            .limit(8)
        ).all()

        # High fan-out files (import many things — god file / poor cohesion)
        fan_out = db.execute(
            select(DependencyEdge.source_ref, func.count(DependencyEdge.id).label("cnt"))
            .where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.source_ref.isnot(None),
            )
            .group_by(DependencyEdge.source_ref)
            .having(func.count(DependencyEdge.id) >= _HIGH_FAN_OUT)
            .order_by(func.count(DependencyEdge.id).desc())
            .limit(8)
        ).all()

        opportunities = []

        for path, lines in large_files:
            opportunities.append({
                "type": "large_file",
                "file": path,
                "detail": f"{lines} lines — consider splitting into smaller modules",
                "priority": "high" if lines > 1000 else "medium",
            })

        for name, fpath, sym_lines, sym_type in large_symbols:
            opportunities.append({
                "type": "large_function",
                "file": fpath,
                "symbol": name,
                "detail": f"{sym_type} `{name}` is ~{sym_lines} lines — consider extracting sub-functions",
                "priority": "high" if sym_lines > 200 else "medium",
            })

        for target, cnt in fan_in:
            opportunities.append({
                "type": "high_fan_in",
                "file": target,
                "detail": f"Imported by {cnt} modules — high coupling risk, consider dependency injection or abstraction",
                "priority": "high" if cnt > 15 else "medium",
            })

        for source, cnt in fan_out:
            opportunities.append({
                "type": "high_fan_out",
                "file": source,
                "detail": f"Imports {cnt} modules — possible god file, consider splitting responsibilities",
                "priority": "medium",
            })

        # Sort by priority
        priority_order = {"high": 0, "medium": 1, "low": 2}
        opportunities.sort(key=lambda x: priority_order.get(x["priority"], 2))

        if not opportunities:
            summary = "No significant refactoring opportunities detected. Codebase structure is clean."
        else:
            high_count = sum(1 for o in opportunities if o["priority"] == "high")
            summary = (
                f"{len(opportunities)} refactoring opportunities found "
                f"({high_count} high priority). "
                f"Top issue: {opportunities[0]['detail'][:80]}."
            )

        return {
            "status": "completed",
            "summary": summary,
            "opportunities": opportunities[:15],
            "large_file_count": len(large_files),
            "large_symbol_count": len(large_symbols),
            "high_fan_in_count": len(fan_in),
            "high_fan_out_count": len(fan_out),
        }
