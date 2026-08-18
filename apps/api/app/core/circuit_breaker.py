"""
Circuit breaker pattern for external services.

Protects against cascading failures by automatically degrading when external
services (Gemini, Neo4j, Redis, PostgreSQL) become unavailable.
"""
import time
import logging
from typing import Optional, Callable, Any
from enum import Enum

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    """Circuit breaker states."""
    CLOSED = "closed"  # Normal operation
    OPEN = "open"      # Service failing, requests blocked
    HALF_OPEN = "half_open"  # Testing if service recovered


class CircuitBreaker:
    """Circuit breaker for external service calls."""
    
    def __init__(
        self,
        service_name: str,
        failure_threshold: int = 5,
        recovery_timeout: int = 60,
        expected_exception: Exception = Exception
    ):
        self.service_name = service_name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.expected_exception = expected_exception
        
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time = 0
        self.success_count = 0
        
    def is_available(self) -> bool:
        """Check if service is available (circuit not open)."""
        if self.state == CircuitState.CLOSED:
            return True
        
        if self.state == CircuitState.OPEN:
            if time.time() - self.last_failure_time >= self.recovery_timeout:
                logger.info(f"Circuit breaker for {self.service_name} transitioning to HALF_OPEN")
                self.state = CircuitState.HALF_OPEN
                self.success_count = 0
                return True
            return False
        
        if self.state == CircuitState.HALF_OPEN:
            return True
        
        return False
    
    def record_success(self):
        """Record a successful call."""
        if self.state == CircuitState.HALF_OPEN:
            self.success_count += 1
            if self.success_count >= 3:  # Need 3 consecutive successes
                logger.info(f"Circuit breaker for {self.service_name} transitioning to CLOSED")
                self.state = CircuitState.CLOSED
                self.failure_count = 0
        elif self.state == CircuitState.CLOSED:
            self.failure_count = 0
    
    def record_failure(self, exc: Exception):
        """Record a failed call."""
        self.failure_count += 1
        self.last_failure_time = time.time()
        
        if self.state == CircuitState.HALF_OPEN:
            logger.warning(f"Circuit breaker for {self.service_name} transitioning to OPEN (half-open test failed)")
            self.state = CircuitState.OPEN
        elif self.failure_count >= self.failure_threshold:
            logger.warning(
                f"Circuit breaker for {self.service_name} transitioning to OPEN "
                f"(failures: {self.failure_count}, threshold: {self.failure_threshold})"
            )
            self.state = CircuitState.OPEN
    
    def call(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute function with circuit breaker protection.
        
        Raises CircuitBreakerOpen if circuit is open.
        """
        if not self.is_available():
            raise CircuitBreakerOpen(f"Circuit breaker for {self.service_name} is OPEN")
        
        try:
            result = func(*args, **kwargs)
            self.record_success()
            return result
        except self.expected_exception as e:
            self.record_failure(e)
            raise
        except Exception as e:
            # Unexpected exceptions don't trigger circuit breaker
            raise


class CircuitBreakerOpen(Exception):
    """Raised when circuit breaker is open."""
    pass


# Circuit breaker instances for each service
_circuit_breakers = {
    "gemini": CircuitBreaker("Gemini", failure_threshold=5, recovery_timeout=120),
    "neo4j": CircuitBreaker("Neo4j", failure_threshold=5, recovery_timeout=60),
    "redis": CircuitBreaker("Redis", failure_threshold=3, recovery_timeout=30),
    "postgresql": CircuitBreaker("PostgreSQL", failure_threshold=5, recovery_timeout=60),
    "github_api": CircuitBreaker("GitHub API", failure_threshold=5, recovery_timeout=120),
}


def get_circuit_breaker(service_name: str) -> CircuitBreaker:
    """Get circuit breaker for a service."""
    return _circuit_breakers.get(service_name.lower(), CircuitBreaker(service_name))


def reset_circuit_breaker(service_name: str):
    """Reset circuit breaker for a service (for testing/recovery)."""
    if service_name.lower() in _circuit_breakers:
        _circuit_breakers[service_name.lower()] = CircuitBreaker(
            service_name,
            failure_threshold=5,
            recovery_timeout=60
        )
        logger.info(f"Circuit breaker for {service_name} has been reset")
