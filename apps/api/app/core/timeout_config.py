"""
Timeout configuration for all external operations.

Prevents indefinite hangs by enforcing strict timeouts on:
- Git clone operations
- Embedding generation
- LLM calls
- Graph generation
- Blueprint generation
- Background jobs
"""
import logging

logger = logging.getLogger(__name__)


class TimeoutConfig:
    """Timeout configuration for all operations."""
    
    # Git operations
    GIT_CLONE_TIMEOUT = 300  # 5 minutes
    GIT_FETCH_TIMEOUT = 180  # 3 minutes
    GIT_CHECKOUT_TIMEOUT = 60  # 1 minute
    
    # Embedding operations
    EMBEDDING_GENERATION_TIMEOUT = 600  # 10 minutes per batch
    EMBEDDING_QUERY_TIMEOUT = 30  # 30 seconds
    
    # LLM operations
    LLM_GENERATION_TIMEOUT = 120  # 2 minutes
    LLM_STREAMING_TIMEOUT = 180  # 3 minutes
    
    # Graph operations
    GRAPH_BUILD_TIMEOUT = 300  # 5 minutes
    GRAPH_QUERY_TIMEOUT = 30  # 30 seconds
    
    # Blueprint operations
    BLUEPRINT_GENERATION_TIMEOUT = 600  # 10 minutes
    
    # Database operations
    DB_QUERY_TIMEOUT = 30  # 30 seconds
    DB_TRANSACTION_TIMEOUT = 60  # 1 minute
    
    # External API calls
    EXTERNAL_API_TIMEOUT = 30  # 30 seconds
    
    # Background job execution
    JOB_EXECUTION_TIMEOUT = 3600  # 1 hour
    JOB_HEARTBEAT_TIMEOUT = 300  # 5 minutes
    
    # File operations
    FILE_READ_TIMEOUT = 10  # 10 seconds
    FILE_WRITE_TIMEOUT = 10  # 10 seconds
    
    # Cache operations
    CACHE_READ_TIMEOUT = 5  # 5 seconds
    CACHE_WRITE_TIMEOUT = 5  # 5 seconds


def get_timeout_for_operation(operation: str) -> int:
    """
    Get timeout for a specific operation.
    
    Returns timeout in seconds.
    """
    timeout_map = {
        "git_clone": TimeoutConfig.GIT_CLONE_TIMEOUT,
        "git_fetch": TimeoutConfig.GIT_FETCH_TIMEOUT,
        "git_checkout": TimeoutConfig.GIT_CHECKOUT_TIMEOUT,
        "embedding_generation": TimeoutConfig.EMBEDDING_GENERATION_TIMEOUT,
        "embedding_query": TimeoutConfig.EMBEDDING_QUERY_TIMEOUT,
        "llm_generation": TimeoutConfig.LLM_GENERATION_TIMEOUT,
        "llm_streaming": TimeoutConfig.LLM_STREAMING_TIMEOUT,
        "graph_build": TimeoutConfig.GRAPH_BUILD_TIMEOUT,
        "graph_query": TimeoutConfig.GRAPH_QUERY_TIMEOUT,
        "blueprint_generation": TimeoutConfig.BLUEPRINT_GENERATION_TIMEOUT,
        "db_query": TimeoutConfig.DB_QUERY_TIMEOUT,
        "db_transaction": TimeoutConfig.DB_TRANSACTION_TIMEOUT,
        "external_api": TimeoutConfig.EXTERNAL_API_TIMEOUT,
        "job_execution": TimeoutConfig.JOB_EXECUTION_TIMEOUT,
        "job_heartbeat": TimeoutConfig.JOB_HEARTBEAT_TIMEOUT,
        "file_read": TimeoutConfig.FILE_READ_TIMEOUT,
        "file_write": TimeoutConfig.FILE_WRITE_TIMEOUT,
        "cache_read": TimeoutConfig.CACHE_READ_TIMEOUT,
        "cache_write": TimeoutConfig.CACHE_WRITE_TIMEOUT,
    }
    
    return timeout_map.get(operation, TimeoutConfig.EXTERNAL_API_TIMEOUT)


def log_timeout_warning(operation: str, timeout: int):
    """Log a warning when an operation times out."""
    logger.warning(
        f"Operation '{operation}' timed out after {timeout} seconds. "
        f"This may indicate a slow external service or large dataset."
    )
