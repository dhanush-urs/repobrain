from datetime import datetime
from urllib.parse import urlparse
from pydantic import BaseModel, Field, field_validator


class RepoCreateRequest(BaseModel):
    repo_url: str = Field(..., min_length=1, max_length=500)
    branch: str | None = Field(default=None, max_length=255)

    @field_validator("repo_url")
    @classmethod
    def validate_repo_url(cls, v: str) -> str:
        url = (v or "").strip()
        if not url or url.startswith("-"):
            raise ValueError("Invalid repository URL.")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("Only http:// or https:// repository URLs with a valid hostname are allowed.")
        if parsed.username or parsed.password:
            raise ValueError("Repository URLs must not contain embedded credentials.")
        return url

    @field_validator("branch", mode="before")
    @classmethod
    def validate_branch(cls, v: str | None) -> str | None:
        if v is None:
            return None
        br = str(v).strip()
        if not br:
            return None
        if br.startswith("-") or ".." in br or "\x00" in br:
            raise ValueError("Invalid branch or tag name.")
        return br


# Maps raw pipeline status values to human-readable stage labels
_STAGE_LABELS: dict[str, str] = {
    "pending":              "Queued",
    "connected":            "Connected",
    "indexing":             "Indexing",
    "cloning":              "Cloning repository",
    "classifying":          "Detecting language & frameworks",
    "ingesting":            "Scanning files",
    "parsing":              "Parsing symbols & dependencies",
    "embedding":            "Generating embeddings",
    "indexed":              "Files indexed",
    "parsed":               "Symbols extracted",
    "parsed_with_errors":   "Parsing (with errors)",
    "embedded":             "Embeddings generated",
    "embedded_with_errors": "Embeddings (with errors)",
    "retrying":             "Retrying",
    "ready":                "Ready",
    "failed":               "Failed",
    "error":                "Error",
}


class RepoResponse(BaseModel):
    id: str
    repo_url: str
    name: str
    owner: str
    default_branch: str | None = None
    status: str
    # Human-readable pipeline stage label (derived from status)
    current_stage: str | None = None
    # Accumulated file count — persisted after INGEST stage
    total_files: int = 0
    primary_language: str | None = None
    framework: str | None = None
    languages_used: list[str] = []
    created_at: datetime
    # Self-healing metadata
    failure_type: str | None = None
    last_error: str | None = None
    # Alias for last_error — cleaner field name for frontend consumption
    failure_reason: str | None = None
    retry_count: int = 0
    indexing_mode: str | None = None


class RepoListResponse(BaseModel):
    items: list[RepoResponse]
    total: int

