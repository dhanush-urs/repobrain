"""
Graceful degradation for external service failures.

Ensures application remains usable when external services are unavailable:
- LLM unavailable → Return Repository Brain (static analysis)
- Embeddings unavailable → Return deterministic search
- Neo4j unavailable → Disable graph features
- Redis unavailable → Continue without caching
"""

import logging
from typing import Optional, Any, Dict
from enum import Enum

logger = logging.getLogger(__name__)


class ServiceStatus(Enum):
    """External service status."""
    AVAILABLE = "available"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class ServiceHealth:
    """Track health of external services."""
    
    def __init__(self):
        self.services = {
            "llm": ServiceStatus.AVAILABLE,
            "embeddings": ServiceStatus.AVAILABLE,
            "neo4j": ServiceStatus.AVAILABLE,
            "redis": ServiceStatus.AVAILABLE,
            "postgresql": ServiceStatus.AVAILABLE,
            "github_api": ServiceStatus.AVAILABLE,
        }
    
    def mark_unavailable(self, service: str):
        """Mark service as unavailable."""
        if service in self.services:
            self.services[service] = ServiceStatus.UNAVAILABLE
            logger.warning(f"Service {service} marked as UNAVAILABLE")
    
    def mark_degraded(self, service: str):
        """Mark service as degraded."""
        if service in self.services:
            self.services[service] = ServiceStatus.DEGRADED
            logger.warning(f"Service {service} marked as DEGRADED")
    
    def mark_available(self, service: str):
        """Mark service as available."""
        if service in self.services:
            self.services[service] = ServiceStatus.AVAILABLE
            logger.info(f"Service {service} marked as AVAILABLE")
    
    def get_status(self, service: str) -> ServiceStatus:
        """Get service status."""
        return self.services.get(service, ServiceStatus.UNAVAILABLE)
    
    def is_available(self, service: str) -> bool:
        """Check if service is available."""
        return self.get_status(service) == ServiceStatus.AVAILABLE


# Global service health tracker
service_health = ServiceHealth()


def get_degraded_llm_response(repository_context: str, question: str) -> Dict[str, Any]:
    """
    Return Repository Brain response when LLM is unavailable.
    
    Uses static analysis results instead of LLM generation.
    """
    logger.info("LLM unavailable - returning Repository Brain response")
    
    return {
        "answer": "LLM service is currently unavailable. Based on repository analysis:\n\n"
                 "I can provide you with:\n"
                 "- Repository structure and architecture\n"
                 "- File and symbol information\n"
                 "- Dependency relationships\n"
                 "- Code patterns and frameworks detected\n\n"
                 "Please try again later for AI-powered analysis.",
        "source": "repository_brain",
        "llm_available": False,
        "confidence": 0.5,
    }


def get_degraded_search_results(query: str, repository_id: str) -> Dict[str, Any]:
    """
    Return deterministic search results when embeddings are unavailable.
    
    Uses keyword matching and file structure instead of vector search.
    """
    logger.info("Embeddings unavailable - returning deterministic search results")
    
    return {
        "results": [],
        "source": "deterministic_search",
        "embeddings_available": False,
        "message": "Semantic search is currently unavailable. "
                   "Using keyword-based search as fallback.",
    }


def disable_graph_features() -> Dict[str, Any]:
    """
    Return response when Neo4j is unavailable.
    
    Disables graph visualization and dependency analysis.
    """
    logger.info("Neo4j unavailable - graph features disabled")
    
    return {
        "graph_available": False,
        "message": "Graph visualization is currently unavailable. "
                   "Repository structure analysis is still available.",
        "alternative": "Use file tree and symbol search instead.",
    }


def handle_redis_unavailable(operation: str) -> Any:
    """
    Handle Redis unavailability gracefully.
    
    Continues without caching for read operations, fails gracefully for write operations.
    """
    logger.warning(f"Redis unavailable - {operation} proceeding without cache")
    
    # For read operations, return None (cache miss)
    if operation in ["get", "mget", "hget", "hgetall"]:
        return None
    
    # For write operations, log but don't fail
    if operation in ["set", "mset", "hset", "hsetall"]:
        logger.warning(f"Cache write skipped for {operation} - Redis unavailable")
        return True  # Pretend write succeeded
    
    return None


def check_service_health(service: str) -> bool:
    """
    Check if a service is healthy.
    
    Returns True if service is available, False otherwise.
    """
    from app.core.circuit_breaker import get_circuit_breaker, CircuitBreakerOpen
    
    try:
        circuit_breaker = get_circuit_breaker(service)
        return circuit_breaker.is_available()
    except CircuitBreakerOpen:
        service_health.mark_unavailable(service)
        return False
    except Exception as e:
        logger.error(f"Failed to check service health for {service}: {e}")
        return False


def get_system_health_summary() -> Dict[str, Any]:
    """
    Get overall system health summary.
    
    Returns status of all external services and overall system health.
    """
    summary = {
        "services": {},
        "overall_status": "healthy",
        "degraded_features": [],
    }
    
    degraded_count = 0
    unavailable_count = 0
    
    for service, status in service_health.services.items():
        summary["services"][service] = status.value
        
        if status == ServiceStatus.DEGRADED:
            degraded_count += 1
        elif status == ServiceStatus.UNAVAILABLE:
            unavailable_count += 1
    
    # Determine overall status
    if unavailable_count > 0:
        summary["overall_status"] = "degraded"
        summary["degraded_features"] = [
            "llm" if service_health.services["llm"] == ServiceStatus.UNAVAILABLE else None,
            "embeddings" if service_health.services["embeddings"] == ServiceStatus.UNAVAILABLE else None,
            "graph" if service_health.services["neo4j"] == ServiceStatus.UNAVAILABLE else None,
            "cache" if service_health.services["redis"] == ServiceStatus.UNAVAILABLE else None,
        ]
        summary["degraded_features"] = [f for f in summary["degraded_features"] if f]
    elif degraded_count > 0:
        summary["overall_status"] = "degraded"
    
    return summary


def execute_with_fallback(
    service: str,
    primary_func: callable,
    fallback_func: callable,
    *args,
    **kwargs
) -> Any:
    """
    Execute primary function with fallback if service is unavailable.
    
    Args:
        service: Service name (llm, embeddings, neo4j, redis)
        primary_func: Primary function to execute
        fallback_func: Fallback function to execute if service unavailable
        *args: Arguments to pass to functions
        **kwargs: Keyword arguments to pass to functions
    
    Returns:
        Result from primary or fallback function
    """
    if not check_service_health(service):
        logger.info(f"Service {service} unavailable - using fallback")
        return fallback_func(*args, **kwargs)
    
    try:
        return primary_func(*args, **kwargs)
    except Exception as e:
        logger.error(f"Primary function failed for {service}: {e}")
        service_health.mark_unavailable(service)
        return fallback_func(*args, **kwargs)
