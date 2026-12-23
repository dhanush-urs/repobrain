from __future__ import annotations

from datetime import datetime, timezone
from typing import List
from urllib.parse import urlparse
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.models.repository import Repository
from app.schemas.repository import RepoCreateRequest, RepoResponse
from app.core.url_validator import validate_git_url, sanitize_url_for_display


# In-memory fallback store for Module 1 / degraded mode
_IN_MEMORY_REPOS: List[RepoResponse] = []

class RepositoryExistsError(Exception):
    def __init__(self, repo: Union[Repository, RepoResponse]):
        self.repo = repo
        super().__init__(f"Repository already exists.")



def _parse_github_repo_url(repo_url: str) -> tuple[str, str, str]:
    """
    Accepts:
    - https://github.com/owner/name
    - https://github.com/owner/name.git
    - git@github.com:owner/name.git

    Raises ValueError for any URL that is not a valid GitHub URL.
    Returns: owner, name, canonical_url
    """
    # Validate URL for SSRF prevention
    is_valid, error = validate_git_url(repo_url)
    if not is_valid:
        raise ValueError(f"Invalid repository URL: {error}")
    
    cleaned = repo_url.strip()
    
    if cleaned.startswith("git@github.com:"):
        path_part = cleaned.replace("git@github.com:", "")
        path_parts = [part for part in path_part.strip("/").split("/") if part]
    else:
        parsed = urlparse(cleaned)
        if parsed.scheme not in ("http", "https"):
            raise ValueError(
                f"Invalid repository URL: expected an https://github.com/... or git@github.com:... URL, "
                f"got scheme='{parsed.scheme}'. Received: {repo_url!r}"
            )
        if "github.com" not in (parsed.netloc or "").lower():
            raise ValueError(
                f"Invalid repository URL: only github.com repositories are supported. "
                f"Received: {cleaned!r}"
            )
        path_parts = [part for part in parsed.path.strip("/").split("/") if part]

    if len(path_parts) < 2:
        raise ValueError("Invalid GitHub repository URL: expected https://github.com/owner/repo")

    owner = path_parts[0]
    name = path_parts[1].removesuffix(".git")
    canonical_url = f"https://github.com/{owner}/{name}"

    return owner, name, canonical_url


class RepositoryService:
    def __init__(self, db: Session | None = None):
        self.db = db

    def create_repository(self, payload: RepoCreateRequest) -> RepoResponse:
        owner, name, canonical_url = _parse_github_repo_url(payload.repo_url)
        full_name = f"{owner}/{name}"

        # Check if already exists
        if self.db:
            existing = self.db.scalar(select(Repository).where(Repository.full_name == full_name))
        else:
            existing = next((r for r in _IN_MEMORY_REPOS if getattr(r, "full_name", f"{r.owner}/{r.name}") == full_name), None)
            
        if existing:
            raise RepositoryExistsError(existing)

        resolved_branch = payload.branch
        if not resolved_branch:
            from app.utils.git_utils import resolve_default_branch
            resolved_branch = resolve_default_branch(canonical_url)

        repo_data = {
            "id": str(uuid4()),
            "repo_url": canonical_url,
            "name": name,
            "full_name": full_name,
            "owner": owner,
            "branch": resolved_branch,
            "status": "connected",
            "indexing_mode": None,
            "created_at": datetime.now(timezone.utc),
        }

        # Try DB first
        if self.db:
            try:
                db_repo = Repository(
                    id=repo_data["id"],
                    name=repo_data["name"],
                    full_name=repo_data["full_name"],
                    repo_url=repo_data["repo_url"],
                    default_branch=repo_data["branch"],
                    local_path=None,
                    status=repo_data["status"],
                )
                self.db.add(db_repo)
                self.db.commit()
                self.db.refresh(db_repo)
                
                return RepoResponse(
                    id=db_repo.id,
                    repo_url=db_repo.repo_url,
                    name=db_repo.name,
                    owner=owner,
                    default_branch=db_repo.default_branch,
                    status=db_repo.status,
                    indexing_mode=db_repo.indexing_mode,
                    primary_language=db_repo.primary_language,
                    framework=db_repo.detected_frameworks,
                    created_at=db_repo.created_at,
                )
            except Exception as e:
                self.db.rollback()
                raise ValueError(f"Failed to create repository in database: {str(e)}")

        # Fallback to in-memory only if no DB
        repo = RepoResponse(**repo_data)
        _IN_MEMORY_REPOS.append(repo)
        return repo

    def get_repository(self, repo_id: str) -> "RepoResponse | Repository | None":
        if self.db:
            try:
                repo = self.db.get(Repository, repo_id)
                if repo:
                    return repo
            except Exception:
                # Invalid UUID format or other DB error — treat as not found
                self.db.rollback()

        for r in _IN_MEMORY_REPOS:
            if r.id == repo_id:
                return r
        return None

    def get_repository_by_url(self, repo_url: str | None) -> Repository | None:
        if not repo_url or not self.db:
            return None

        # Try exact match, then case-insensitive if needed
        repo = self.db.scalar(
            select(Repository).where(Repository.repo_url == repo_url)
        )
        return repo

    def list_repositories(self) -> list[Repository]:
        if self.db:
            try:
                stmt = select(Repository).order_by(Repository.created_at.desc())
                return list(self.db.scalars(stmt).all())
            except Exception:
                pass

        return []

    def get_manifest(self, repo_id: str) -> dict:
        """
        Returns the canonical manifest for a repository, serving as the single
        source of truth for file counts and statuses.
        """
        if not self.db:
            return {"live_total": 0, "status": "unknown"}

        try:
            repo = self.db.get(Repository, repo_id)
            if not repo:
                return {"live_total": 0, "status": "unknown"}

            from sqlalchemy import func
            from app.db.models.file import File
            live_total = self.db.scalar(
                select(func.count(File.id)).where(File.repository_id == repo_id)
            ) or 0

            # Self-heal repo if count is disparate
            if getattr(repo, "total_files", 0) != live_total:
                repo.total_files = live_total
                self.db.commit()

            return {
                "id": repo.id,
                "name": repo.name,
                "status": repo.status,
                "live_total": live_total,
                "primary_language": getattr(repo, "primary_language", None),
                "frameworks": getattr(repo, "detected_frameworks", None)
            }
        except Exception:
            self.db.rollback()
            return {"live_total": 0, "status": "error"}

    def get_manifests(self, repo_ids: list[str]) -> dict[str, dict]:
        """
        Returns a dictionary of canonical manifests for a list of repository IDs.
        """
        if not self.db or not repo_ids:
            return {}
        
        try:
            from sqlalchemy import func
            from app.db.models.file import File
            
            rows = self.db.execute(
                select(File.repository_id, func.count(File.id))
                .where(File.repository_id.in_(repo_ids))
                .group_by(File.repository_id)
            ).all()
            
            live_totals = {r[0]: r[1] for r in rows}
            
            repos = self.db.execute(
                select(Repository).where(Repository.id.in_(repo_ids))
            ).scalars().all()
            
            manifests = {}
            for repo in repos:
                live_total = live_totals.get(repo.id, 0)
                if getattr(repo, "total_files", 0) != live_total:
                    repo.total_files = live_total
                
                manifests[repo.id] = {
                    "id": repo.id,
                    "name": repo.name,
                    "status": repo.status,
                    "live_total": live_total,
                    "primary_language": getattr(repo, "primary_language", None),
                    "frameworks": getattr(repo, "detected_frameworks", None)
                }
            self.db.commit()
            return manifests
        except Exception:
            self.db.rollback()
            return {}

# Module-level exports for backward compatibility
def create_repository(payload: RepoCreateRequest, db: Session | None = None) -> RepoResponse:
    return RepositoryService(db).create_repository(payload)


def get_repository(repo_id: str, db: Session | None = None) -> RepoResponse | Repository | None:
    return RepositoryService(db).get_repository(repo_id)


def list_repositories(db: Session | None = None) -> list[RepoResponse]:
    return RepositoryService(db).list_repositories()
