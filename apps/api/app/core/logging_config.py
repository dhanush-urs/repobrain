"""
Enhanced logging configuration with request tracking.

Logs request ID, repository ID, user ID, latency, status, route, errors,
and LLM provider for comprehensive observability.
"""
import logging
import time
import uuid
from typing import Optional
from contextlib import contextmanager
from fastapi import Request
import json

logger = logging.getLogger(__name__)


class RequestLogger:
    """Enhanced request logger with structured logging."""
    
    def __init__(self, request: Request):
        self.request = request
        self.start_time = time.time()
        self.request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        self.repo_id: Optional[str] = None
        self.user_id: Optional[str] = None
        self.llm_provider: Optional[str] = None
        self.retrieval_source: Optional[str] = None
        self.errors: list = []
        self.warnings: list = []
        
    def set_repo_id(self, repo_id: str):
        """Set repository ID for logging."""
        self.repo_id = repo_id
    
    def set_user_id(self, user_id: str):
        """Set user ID for logging."""
        self.user_id = user_id
    
    def set_llm_provider(self, provider: str):
        """Set LLM provider for logging."""
        self.llm_provider = provider
    
    def set_retrieval_source(self, source: str):
        """Set retrieval source for logging."""
        self.retrieval_source = source
    
    def add_error(self, error: str):
        """Add error to log."""
        self.errors.append(error)
    
    def add_warning(self, warning: str):
        """Add warning to log."""
        self.warnings.append(warning)
    
    def log_request_start(self):
        """Log request start."""
        logger.info(
            json.dumps({
                "event": "request_start",
                "request_id": self.request_id,
                "method": self.request.method,
            "path": str(self.request.url.path),
            "query_params": dict(self.request.query_params),
            "user_agent": self.request.headers.get("user-agent", "unknown"),
            "repo_id": self.repo_id,
            "user_id": self.user_id,
        })
        )
    
    def log_request_end(self, status_code: int):
        """Log request end with metrics."""
        duration = time.time() - self.start_time
        
        log_data = {
            "event": "request_end",
            "request_id": self.request_id,
            "method": self.request.method,
            "path": str(self.request.url.path),
            "status_code": status_code,
            "duration_ms": round(duration * 1000, 2),
            "repo_id": self.repo_id,
            "user_id": self.user_id,
            "llm_provider": self.llm_provider,
            "retrieval_source": self.retrieval_source,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
        }
        
        if self.errors:
            log_data["errors"] = self.errors
        
        if self.warnings:
            log_data["warnings"] = self.warnings
        
        if status_code >= 500:
            logger.error(json.dumps(log_data))
        elif status_code >= 400:
            logger.warning(json.dumps(log_data))
        else:
            logger.info(json.dumps(log_data))
    
    def log_llm_call(self, model: str, prompt_tokens: int, completion_tokens: int, latency: float):
        """Log LLM call details."""
        logger.info(
            json.dumps({
                "event": "llm_call",
                "request_id": self.request_id,
                "repo_id": self.repo_id,
                "provider": self.llm_provider,
                "model": model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
                "latency_ms": round(latency * 1000, 2),
            })
        )
    
    def log_embedding_call(self, chunk_count: int, model: str, latency: float):
        """Log embedding generation details."""
        logger.info(
            json.dumps({
                "event": "embedding_call",
                "request_id": self.request_id,
                "repo_id": self.repo_id,
                "chunk_count": chunk_count,
                "model": model,
                "latency_ms": round(latency * 1000, 2),
            })
        )
    
    def log_database_query(self, operation: str, table: str, latency: float, record_count: Optional[int] = None):
        """Log database query details."""
        logger.debug(
            json.dumps({
                "event": "database_query",
                "request_id": self.request_id,
                "repo_id": self.repo_id,
                "operation": operation,
                "table": table,
                "record_count": record_count,
                "latency_ms": round(latency * 1000, 2),
            })
        )


@contextmanager
def request_logging(request: Request):
    """Context manager for request logging."""
    logger_instance = RequestLogger(request)
    logger_instance.log_request_start()
    
    try:
        yield logger_instance
    finally:
        # Get status code from response if available
        status_code = getattr(request.state, "status_code", 0)
        logger_instance.log_request_end(status_code)


def setup_structured_logging():
    """Configure structured logging for production."""
    # Configure JSON logging for production
    import sys
    
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter('%(message)s'))
    
    # Set log level based on environment
    import os
    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    
    logging.basicConfig(
        level=getattr(logging, log_level),
        handlers=[handler],
        force=True
    )
    
    # Suppress noisy third-party loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("redis").setLevel(logging.WARNING)
    logging.getLogger("neo4j").setLevel(logging.WARNING)
