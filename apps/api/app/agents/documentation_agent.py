"""
documentation_agent.py — Analyzes documentation coverage in the repository.

Reads from DB: Files (language, path, parse_status).
No LLM required. Gemini used optionally for doc quality summary.
"""
from __future__ import annotations
import logging
from pathlib import PurePosixPath
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.db.models.file import File
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)


class DocumentationAgent:
    """Deterministic documentation coverage analysis agent."""

    def refine(self, base: dict, context: dict) -> dict:
        """Pass 2 — no cross-agent refinement needed for documentation."""
        return {**base, "collaboration_status": "skipped"}

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error("[DocumentationAgent] failed repo=%s: %s", repo_id, e, exc_info=True)
            return {"status": "error", "error": str(e), "summary": "Documentation analysis failed."}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        repo = db.get(Repository, repo_id)
        if not repo:
            return {"status": "error", "summary": "Repository not found."}

        # Fetch all non-generated, non-vendor files
        files = db.scalars(
            select(File).where(
                File.repository_id == repo_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
        ).all()

        if not files:
            return {"status": "no_data", "summary": "No files found for documentation analysis."}

        total = len(files)

        # Identify doc files (README, docs/, wiki, *.md, *.rst, *.txt in docs/)
        DOC_EXTENSIONS = {".md", ".rst", ".txt", ".adoc", ".wiki", ".org"}
        DOC_DIRS = {"docs", "doc", "documentation", "wiki", "guides", "manuals"}
        DOC_NAMES = {"readme", "changelog", "contributing", "license", "authors", "notice"}

        doc_files = []
        source_files = []
        undocumented_dirs: set[str] = set()
        documented_dirs: set[str] = set()

        for f in files:
            path = PurePosixPath(f.path or "")
            ext = path.suffix.lower()
            name = path.stem.lower()
            parts = path.parts

            is_doc = (
                ext in DOC_EXTENSIONS or
                name in DOC_NAMES or
                any(p.lower() in DOC_DIRS for p in parts)
            )

            if is_doc:
                doc_files.append(f.path)
                # Mark parent dirs as documented
                if len(parts) > 1:
                    documented_dirs.add(parts[0])
            else:
                source_files.append(f.path)
                if len(parts) > 1:
                    undocumented_dirs.add(parts[0])

        # Find dirs with source files but no doc files
        gaps = sorted(undocumented_dirs - documented_dirs)[:10]

        doc_coverage_pct = round(len(doc_files) / total * 100, 1) if total > 0 else 0.0

        has_readme = any(
            PurePosixPath(p).stem.lower() == "readme" for p in doc_files
        )
        has_changelog = any(
            PurePosixPath(p).stem.lower() in {"changelog", "changes", "history"} for p in doc_files
        )
        has_contributing = any(
            PurePosixPath(p).stem.lower() in {"contributing", "contribution"} for p in doc_files
        )

        if doc_coverage_pct >= 20 and has_readme:
            quality = "good"
        elif has_readme:
            quality = "partial"
        else:
            quality = "missing"

        summary = (
            f"{len(doc_files)} documentation files found ({doc_coverage_pct}% of total). "
            f"README: {'✓' if has_readme else '✗'}, "
            f"CHANGELOG: {'✓' if has_changelog else '✗'}, "
            f"CONTRIBUTING: {'✓' if has_contributing else '✗'}."
        )

        if gaps:
            summary += f" Modules without docs: {', '.join(gaps[:3])}."

        return {
            "status": "completed",
            "summary": summary,
            "doc_coverage_pct": doc_coverage_pct,
            "doc_file_count": len(doc_files),
            "source_file_count": len(source_files),
            "has_readme": has_readme,
            "has_changelog": has_changelog,
            "has_contributing": has_contributing,
            "quality": quality,
            "undocumented_modules": gaps,
            "doc_files": doc_files[:20],
        }
