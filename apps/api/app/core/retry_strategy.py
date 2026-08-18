"""
Retry strategy with exponential backoff.

Implements intelligent retry logic for transient failures while avoiding
retries for permanent errors (400-404).
"""
import time
import logging
from typing import Optional, Callable, Any
from functools import wraps

logger = logging.getLogger(__name__)


class RetryStrategy:
    """Retry strategy configuration."""
    
    # Status codes that should NOT be retried (permanent errors)
    NO_RETRY_STATUS_CODES = {400, 401, 403, 404, 405, 406, 409, 410, 411, 413, 415, 422, 423, 426, 429}
    
    # Status codes that SHOULD be retried (transient errors)
    RETRY_STATUS_CODES = {429, 500, 502, 503, 504}
    
    # Default retry configuration
    MAX_RETRIES = 3
    INITIAL_BACKOFF = 1.0  # seconds
    MAX_BACKOFF = 32.0  # seconds
    BACKOFF_MULTIPLIER = 2.0


def should_retry(status_code: int, error: Optional[Exception] = None) -> bool:
    """
    Determine if a request should be retried based on status code or error type.
    
    Returns True if retry is appropriate, False otherwise.
    """
    # Check status codes
    if status_code in RetryStrategy.NO_RETRY_STATUS_CODES:
        return False
    
    if status_code in RetryStrategy.RETRY_STATUS_CODES:
        return True
    
    # Check for specific error types that should be retried
    if error:
        error_name = type(error).__name__.lower()
        
        # Retry on connection errors, timeouts, and temporary failures
        retryable_errors = {
            "connectionerror",
            "timeout",
            "timeouterror",
            "connecttimeout",
            "readtimeout",
            "httperror",
            "temporaryfailure",
            "servicedisconnected",
        }
        
        if any(err in error_name for err in retryable_errors):
            return True
    
    return False


def calculate_backoff(attempt: int) -> float:
    """
    Calculate exponential backoff delay.
    
    Returns delay in seconds.
    """
    backoff = min(
        RetryStrategy.INITIAL_BACKOFF * (RetryStrategy.BACKOFF_MULTIPLIER ** attempt),
        RetryStrategy.MAX_BACKOFF
    )
    
    # Add jitter to avoid thundering herd
    import random
    jitter = random.uniform(0.8, 1.2)
    
    return backoff * jitter


def retry_with_backoff(
    max_retries: int = RetryStrategy.MAX_RETRIES,
    initial_backoff: float = RetryStrategy.INITIAL_BACKOFF,
    max_backoff: float = RetryStrategy.MAX_BACKOFF,
    backoff_multiplier: float = RetryStrategy.BACKOFF_MULTIPLIER,
):
    """
    Decorator for retrying functions with exponential backoff.
    
    Only retries on transient failures (429, 500-504).
    Never retries on permanent errors (400-404).
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            last_exception = None
            
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                    
                except Exception as e:
                    last_exception = e
                    
                    # Extract status code if available
                    status_code = getattr(e, "status_code", None)
                    
                    if not should_retry(status_code, e):
                        logger.warning(
                            f"Non-retryable error in {func.__name__}: "
                            f"Status: {status_code}, Error: {type(e).__name__}: {str(e)}"
                        )
                        raise
                    
                    if attempt == max_retries:
                        logger.error(
                            f"Max retries ({max_retries}) exceeded for {func.__name__}: "
                            f"Error: {type(e).__name__}: {str(e)}"
                        )
                        raise
                    
                    # Calculate backoff and wait
                    backoff = calculate_backoff(attempt)
                    logger.info(
                        f"Retry {attempt + 1}/{max_retries} for {func.__name__} "
                        f"after {backoff:.2f}s (Error: {type(e).__name__}: {str(e)})"
                    )
                    
                    time.sleep(backoff)
            
            # This should never be reached, but kept for safety
            raise last_exception
        
        return wrapper
    return decorator


async def async_retry_with_backoff(
    max_retries: int = RetryStrategy.MAX_RETRIES,
    initial_backoff: float = RetryStrategy.INITIAL_BACKOFF,
    max_backoff: float = RetryStrategy.MAX_BACKOFF,
    backoff_multiplier: float = RetryStrategy.BACKOFF_MULTIPLIER,
):
    """
    Async decorator for retrying functions with exponential backoff.
    
    Only retries on transient failures (429, 500-504).
    Never retries on permanent errors (400-404).
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            last_exception = None
            
            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                    
                except Exception as e:
                    last_exception = e
                    
                    # Extract status code if available
                    status_code = getattr(e, "status_code", None)
                    
                    if not should_retry(status_code, e):
                        logger.warning(
                            f"Non-retryable error in {func.__name__}: "
                            f"Status: {status_code}, Error: {type(e).__name__}: {str(e)}"
                        )
                        raise
                    
                    if attempt == max_retries:
                        logger.error(
                            f"Max retries ({max_retries}) exceeded for {func.__name__}: "
                            f"Error: {type(e).__name__}: {str(e)}"
                        )
                        raise
                    
                    # Calculate backoff and wait
                    backoff = calculate_backoff(attempt)
                    logger.info(
                        f"Retry {attempt + 1}/{max_retries} for {func.__name__} "
                        f"after {backoff:.2f}s (Error: {type(e).__name__}: {str(e)})"
                    )
                    
                    import asyncio
                    await asyncio.sleep(backoff)
            
            # This should never be reached, but kept for safety
            raise last_exception
        
        return wrapper
    return decorator
