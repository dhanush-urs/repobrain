"""
repo_brain_service.py — Repository Brain: persistent summaries for Ask Repo.

Generates 8 domain summaries after indexing completes.
Stored as EmbeddingChunk rows with chunk_type='brain_summary'.
Retrieved before vector search — higher priority, more reliable context.

No LLM required for generation (deterministic from DB).
LLM used only to synthesize final answers.

NOTE: Uses symbol_name column to store brain_type (avoids schema migration).
"""
from __future__ import annotations
import logging
import re as _re
from collections import defaultdict
from pathlib import PurePosixPath
from sqlalchemy.orm import Session
from sqlalchemy import select, func, delete

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.embedding_chunk import EmbeddingChunk

logger = logging.getLogger(__name__)

_BRAIN_CHUNK_TYPE = "brain_summary"

# Route pattern matching — works across Python (Flask/FastAPI), Node (Express/Koa), Go (gin/mux)
_ROUTE_RE = _re.compile(
    r"""(?:router|app|Blueprint|APIRouter|Router|mux|gin\.Engine)\s*\.\s*"""
    r"""(?:get|post|put|delete|patch|handle|HandleFunc)\s*\(\s*['"/]([^'"]+)['"]""",
    _re.IGNORECASE,
)
_MODEL_RE = _re.compile(r"class\s+([A-Z][a-zA-Z]+?)(?:Model|Schema|Entity|Table)\b")
_SERVICE_RE = _re.compile(
    r"class\s+([A-Z][a-zA-Z]+?)(?:Service|Manager|Handler|Controller|Repository)\b"
)
_AUTH_KEYWORDS = frozenset([
    "auth", "login", "logout", "jwt", "token", "oauth", "session",
    "password", "permission", "role", "bearer", "middleware",
])
_DB_KEYWORDS = frozenset([
    "database", "db", "sqlalchemy", "prisma", "mongoose", "sequelize",
    "typeorm", "drizzle", "model", "migrate", "schema", "table",
    "query", "insert", "select", "update", "delete",
])


class RepoBrainService:
    def __init__(self, db: Session):
        self.db = db

    # ─── Public API ────────────────────────────────────────────────────────────

    def build_brain(self, repository_id: str) -> dict[str, str]:
        """
        Generate all 8 brain summaries and persist them.
        Called at end of indexing pipeline.
        Returns dict of {summary_type: summary_text}.
        """
        # Clear any existing brain summaries for this repo
        self.db.execute(
            delete(EmbeddingChunk).where(
                EmbeddingChunk.repository_id == repository_id,
                EmbeddingChunk.chunk_type == _BRAIN_CHUNK_TYPE,
            )
        )
        self.db.flush()

        summaries = {
            "repository":   self._build_repository_summary(repository_id),
            "architecture": self._build_architecture_summary(repository_id),
            "api":          self._build_api_summary(repository_id),
            "database":     self._build_database_summary(repository_id),
            "security":     self._build_security_summary(repository_id),
            "services":     self._build_services_summary(repository_id),
            "dependencies": self._build_dependency_summary(repository_id),
            "workflow":     self._build_workflow_summary(repository_id),
        }

        # Persist each summary as an EmbeddingChunk
        # Use symbol_name to store the brain_type (no migration needed)
        for summary_type, text in summaries.items():
            if not text:
                continue
            chunk = EmbeddingChunk(
                repository_id=repository_id,
                file_id=None,
                chunk_type=_BRAIN_CHUNK_TYPE,
                content=text,
                start_line=0,
                end_line=0,
                embedding_model="brain",
                symbol_name=summary_type,  # brain_type stored here
            )
            self.db.add(chunk)

        self.db.commit()
        logger.info(
            "[RepoBrain] Built %d summaries for repo=%s",
            sum(1 for t in summaries.values() if t),
            repository_id,
        )
        return summaries

    def get_brain(self, repository_id: str) -> dict[str, str]:
        """Retrieve persisted brain summaries. Returns {brain_type: content}."""
        rows = self.db.execute(
            select(EmbeddingChunk.content, EmbeddingChunk.symbol_name)
            .where(
                EmbeddingChunk.repository_id == repository_id,
                EmbeddingChunk.chunk_type == _BRAIN_CHUNK_TYPE,
            )
        ).all()

        result: dict[str, str] = {}
        for content, symbol_name in rows:
            if symbol_name:
                result[symbol_name] = content or ""
        return result

    def needs_rebuild(self, repository_id: str) -> bool:
        """True if no brain summaries exist for this repo."""
        count = self.db.scalar(
            select(func.count(EmbeddingChunk.id)).where(
                EmbeddingChunk.repository_id == repository_id,
                EmbeddingChunk.chunk_type == _BRAIN_CHUNK_TYPE,
            )
        ) or 0
        return count == 0

    # ─── Summary builders (all deterministic — no LLM) ───────────────────────

    def _build_repository_summary(self, repo_id: str) -> str:
        from app.db.models.repository import Repository
        repo = self.db.get(Repository, repo_id)
        if not repo:
            return ""

        lang_rows = self.db.execute(
            select(File.language, func.count(File.id))
            .where(
                File.repository_id == repo_id,
                File.language.isnot(None),
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
            .group_by(File.language)
            .order_by(func.count(File.id).desc())
            .limit(5)
        ).all()
        langs = [f"{lang} ({cnt})" for lang, cnt in lang_rows]

        total_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repo_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
        ) or 0

        return (
            f"Repository: {repo.name or repo.repo_url}\n"
            f"URL: {repo.repo_url}\n"
            f"Total Files: {total_files}\n"
            f"Primary Languages: {', '.join(langs) if langs else 'Unknown'}\n"
            f"Detected Frameworks: {repo.detected_frameworks or 'Not detected'}\n"
        )

    def _build_api_summary(self, repo_id: str) -> str:
        """Extract all API routes from source files."""
        files = self.db.execute(
            select(File.path, File.content, File.file_kind)
            .where(
                File.repository_id == repo_id,
                File.file_kind.in_(["route", "controller", "entrypoint", "source"]),
                File.content.isnot(None),
                File.is_generated.is_(False),
            )
            .limit(100)
        ).all()

        routes: list[str] = []
        for path, content, _ in files:
            if not content:
                continue
            for m in _ROUTE_RE.finditer(content):
                route = m.group(1).strip()
                if route and len(route) > 1:
                    routes.append(f"{route} (in {PurePosixPath(path).name})")

        if not routes:
            return ""

        unique_routes = list(dict.fromkeys(routes))[:30]
        return (
            f"API Routes ({len(unique_routes)} found):\n"
            + "\n".join(f"  - {r}" for r in unique_routes)
        )

    def _build_database_summary(self, repo_id: str) -> str:
        """Extract database models and schema information."""
        model_files = self.db.execute(
            select(File.path, File.content)
            .where(
                File.repository_id == repo_id,
                File.file_kind.in_(["model", "schema"]),
                File.content.isnot(None),
                File.is_generated.is_(False),
            )
            .limit(30)
        ).all()

        models: list[str] = []
        for path, content in model_files:
            if not content:
                continue
            for m in _MODEL_RE.finditer(content):
                models.append(f"{m.group(1)} (in {PurePosixPath(path).name})")

        # Detect DB packages from imports
        db_packages: set[str] = set()
        all_source = self.db.execute(
            select(File.path, File.content)
            .where(
                File.repository_id == repo_id,
                File.content.isnot(None),
                File.is_generated.is_(False),
            )
            .limit(50)
        ).all()

        for _, content in all_source:
            if not content:
                continue
            lower = content.lower()
            if "sqlalchemy" in lower:
                db_packages.add("SQLAlchemy (ORM)")
            if "prisma" in lower:
                db_packages.add("Prisma (ORM)")
            if "mongoose" in lower:
                db_packages.add("Mongoose (MongoDB)")
            if "sqlite3" in lower or "sqlite" in lower:
                db_packages.add("SQLite")
            if "postgres" in lower or "psycopg" in lower:
                db_packages.add("PostgreSQL")
            if "mysql" in lower:
                db_packages.add("MySQL")
            if "mongodb" in lower:
                db_packages.add("MongoDB")
            if "redis" in lower:
                db_packages.add("Redis")

        lines = []
        if db_packages:
            lines.append(f"Databases/ORMs: {', '.join(sorted(db_packages))}")
        if models:
            lines.append(f"Models ({len(models)} found):")
            lines.extend(f"  - {m}" for m in models[:20])
        return "\n".join(lines) if lines else ""

    def _build_security_summary(self, repo_id: str) -> str:
        """Extract authentication and security patterns."""
        files = self.db.execute(
            select(File.path, File.content, File.file_kind)
            .where(
                File.repository_id == repo_id,
                File.content.isnot(None),
                File.is_generated.is_(False),
            )
            .limit(200)
        ).all()

        auth_files: list[str] = []
        auth_patterns: set[str] = set()

        for path, content, _ in files:
            if not content:
                continue
            lower = content.lower()
            path_lower = (path or "").lower()
            is_auth_file = any(kw in path_lower for kw in _AUTH_KEYWORDS)

            if is_auth_file or any(
                kw in lower for kw in ["jwt.sign", "bcrypt", "passport", "oauth2"]
            ):
                if path:
                    auth_files.append(PurePosixPath(path).name)
            if "jwt" in lower:
                auth_patterns.add("JWT")
            if "bcrypt" in lower or "password_hash" in lower:
                auth_patterns.add("Password Hashing")
            if "oauth" in lower:
                auth_patterns.add("OAuth")
            if "session" in lower:
                auth_patterns.add("Sessions")
            if ("rbac" in lower or "permission" in lower or "role" in lower):
                auth_patterns.add("RBAC")
            if "middleware" in lower and "auth" in lower:
                auth_patterns.add("Auth Middleware")

        if not auth_patterns and not auth_files:
            return ""

        lines = []
        if auth_patterns:
            lines.append(f"Security Patterns: {', '.join(sorted(auth_patterns))}")
        if auth_files:
            unique = list(dict.fromkeys(auth_files))[:10]
            lines.append(f"Auth Files: {', '.join(unique)}")
        return "\n".join(lines)

    def _build_services_summary(self, repo_id: str) -> str:
        """Extract service classes and their responsibilities."""
        files = self.db.execute(
            select(File.path, File.content)
            .where(
                File.repository_id == repo_id,
                File.file_kind.in_(["service", "source"]),
                File.content.isnot(None),
                File.is_generated.is_(False),
            )
            .limit(100)
        ).all()

        services: list[str] = []
        for path, content in files:
            if not content:
                continue
            for m in _SERVICE_RE.finditer(content):
                services.append(f"{m.group(1)}Service (in {PurePosixPath(path).name})")

        if not services:
            return ""
        unique = list(dict.fromkeys(services))[:20]
        return f"Services ({len(unique)} found):\n" + "\n".join(f"  - {s}" for s in unique)

    def _build_dependency_summary(self, repo_id: str) -> str:
        """Extract top dependency relationships (most-depended-on files)."""
        fan_in = self.db.execute(
            select(DependencyEdge.target_ref, func.count(DependencyEdge.id).label("cnt"))
            .where(DependencyEdge.repository_id == repo_id)
            .group_by(DependencyEdge.target_ref)
            .order_by(func.count(DependencyEdge.id).desc())
            .limit(10)
        ).all()

        if not fan_in:
            return ""

        lines = ["Most Depended-On Files (high coupling):"]
        for target, cnt in fan_in:
            if target:
                name = PurePosixPath(target).name
                lines.append(f"  - {name}: {cnt} dependents")
        return "\n".join(lines)

    def _build_architecture_summary(self, repo_id: str) -> str:
        """Build architecture summary from file distribution."""
        from app.db.models.repository import Repository
        repo = self.db.get(Repository, repo_id)

        kind_counts = self.db.execute(
            select(File.file_kind, func.count(File.id))
            .where(
                File.repository_id == repo_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
            .group_by(File.file_kind)
            .order_by(func.count(File.id).desc())
        ).all()
        kind_map = {k: v for k, v in kind_counts if k}

        files = self.db.execute(
            select(File.path)
            .where(File.repository_id == repo_id, File.is_generated.is_(False))
            .limit(500)
        ).scalars().all()

        top_dirs: set[str] = set()
        for path in files:
            parts = PurePosixPath(path or "").parts
            if len(parts) > 1:
                top_dirs.add(parts[0])

        lines = []
        if repo and repo.detected_frameworks:
            lines.append(f"Detected Frameworks: {repo.detected_frameworks}")
        if kind_map:
            lines.append("File distribution by role:")
            for kind, cnt in sorted(kind_map.items(), key=lambda x: x[1], reverse=True)[:6]:
                lines.append(f"  - {kind}: {cnt} files")
        if top_dirs:
            meaningful = [d for d in sorted(top_dirs) if len(d) > 1][:10]
            lines.append(f"Top-level structure: {', '.join(meaningful)}")
        return "\n".join(lines) if lines else ""

    def _build_workflow_summary(self, repo_id: str) -> str:
        """Build workflow summary from entrypoints."""
        entrypoints = self.db.execute(
            select(File.path, File.file_kind)
            .where(
                File.repository_id == repo_id,
                File.file_kind == "entrypoint",
                File.is_generated.is_(False),
            )
            .limit(5)
        ).all()

        if not entrypoints:
            return ""

        lines = ["Application Entry Points:"]
        for path, _ in entrypoints:
            if path:
                lines.append(f"  - {path}")
        return "\n".join(lines)
