"""Path utilities for normalizing repository snapshot paths and sanitizing user-facing text."""
import re
from pathlib import Path

_INTERNAL_REPO_ROOT_RE = re.compile(
    r"/app/data/repos/[0-9a-fA-F-]{8,64}/?"
)
_INTERNAL_DATA_PATH_RE = re.compile(
    r"/app/data/(?:tmp|cache|repos)/[^\s'\"`)\]>]*"
)
_INFRA_HOST_RE = re.compile(
    r"(?:postgresql(?:\+\w+)?|redis|bolt|neo4j)://[^\s'\"`)\]>]+",
    re.IGNORECASE,
)


def normalize_repo_snapshot_path(local_path: str | None) -> Path | None:
    """Normalize a repo snapshot local_path string into a Path object."""
    if not local_path:
        return None
    return Path(local_path)


def sanitize_repo_path(path: str | None, repo_id: str | None = None) -> str:
    """Strip any absolute container/repository root prefix from a single path."""
    if not path:
        return ""
    raw = str(path)
    cleaned = raw
    if repo_id:
        cleaned = cleaned.replace(f"/app/data/repos/{repo_id}/", "")
        cleaned = cleaned.replace(f"/app/data/repos/{repo_id}", "")
    cleaned = _INTERNAL_REPO_ROOT_RE.sub("", cleaned)
    cleaned = cleaned.replace("/app/data/repos/", "")
    return cleaned.lstrip("/") if cleaned.startswith("/") and "app/data" in raw else cleaned


def sanitize_user_text(text: str | None, repo_id: str | None = None) -> str:
    """Remove internal container paths, absolute repo roots, and DB/broker DSNs from user-facing output."""
    if not text:
        return ""
    cleaned = str(text)
    if repo_id:
        cleaned = cleaned.replace(f"/app/data/repos/{repo_id}/", "")
        cleaned = cleaned.replace(f"/app/data/repos/{repo_id}", "")
    cleaned = _INTERNAL_REPO_ROOT_RE.sub("", cleaned)
    cleaned = _INTERNAL_DATA_PATH_RE.sub("[internal-path]", cleaned)
    cleaned = _INFRA_HOST_RE.sub("[redacted-connection]", cleaned)
    return cleaned
