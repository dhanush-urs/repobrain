from functools import lru_cache
from typing import Annotated, Any

from pydantic import BeforeValidator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "RepoBrain API"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "postgresql+psycopg://repobrain:repobrain@postgres:5432/repobrain"
    REDIS_URL: str = "redis://redis:6379/0"

    CELERY_BROKER_URL: str = "redis://redis:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://redis:6379/2"

    GITHUB_TOKEN: str | None = None

    REPO_STORAGE_ROOT: str = "/app/data/repos"

    NEO4J_URI: str = "bolt://neo4j:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "repobrain123"

    # GitHub App
    GITHUB_APP_ID: str | None = None
    GITHUB_APP_PRIVATE_KEY: str | None = None
    GITHUB_WEBHOOK_SECRET: str | None = None

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        if not self.CORS_ORIGINS:
            return []
        if self.CORS_ORIGINS == "*":
            return ["*"]
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]

    # Provider selection
    LLM_PROVIDER: str = "gemini"           # gemini | nvidia | ollama | none
    EMBEDDING_PROVIDER: str = "local"      # local | gemini

    # Gemini
    ENABLE_GEMINI: bool = False
    GEMINI_API_KEY: str | None = None
    GEMINI_CHAT_MODEL: str = "gemini-1.5-flash"
    GEMINI_EMBEDDING_MODEL: str = "models/text-embedding-004"

    # NVIDIA NIM (OpenAI-compatible)
    NVIDIA_API_KEY: str | None = None
    NVIDIA_CHAT_MODEL: str = "meta/llama-3.3-70b-instruct"

    # Ollama (local)
    OLLAMA_BASE_URL: str = "http://host.docker.internal:11434"
    OLLAMA_MODEL: str = "gemma3:4b"
    OLLAMA_TIMEOUT: float = 600.0  # Generation timeout
    OLLAMA_CONNECT_TIMEOUT: float = 5.0 # Fast connect timeout

    model_config = SettingsConfigDict(
        # Do NOT load a physical .env file inside the container.
        # Docker Compose injects all vars via env_file: at the process level,
        # so pydantic-settings reads them from os.environ directly.
        # This avoids brittle file bind-mount issues on macOS Docker Desktop.
        env_file=None,
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()