"""
query_router.py — Query Router with intent classification.

Routes questions to appropriate intelligence sources based on intent:
- Repository → Repository Brain
- Architecture → Architecture Summary
- API → API Graph
- Workflow → Workflow Graph
- Database → Database Schema
- Function → Symbol Graph
- Dependency → Dependency Graph
- Security → Security Summary
- Fallback → Vector Search

Never uses vector search as the default.
"""
from __future__ import annotations

from enum import Enum
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Any
import re

logger = __import__("logging").getLogger(__name__)


class QueryIntent(Enum):
    """Query intent types."""
    REPOSITORY = "repository"
    ARCHITECTURE = "architecture"
    API = "api"
    WORKFLOW = "workflow"
    DATABASE = "database"
    SECURITY = "security"
    DEPLOYMENT = "deployment"
    DEPENDENCY = "dependency"
    FUNCTION = "function"
    CLASS = "class"
    FILE = "file"
    BUG = "bug"
    PERFORMANCE = "performance"
    CONFIGURATION = "configuration"
    INFRASTRUCTURE = "infrastructure"
    GENERAL = "general"


@dataclass
class QueryClassification:
    """Result of query classification."""
    intent: QueryIntent
    confidence: float
    keywords: List[str]
    entities: List[str]
    routing_target: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "intent": self.intent.value,
            "confidence": self.confidence,
            "keywords": self.keywords,
            "entities": self.entities,
            "routing_target": self.routing_target,
        }


class QueryRouter:
    """
    Classifies queries and routes to appropriate intelligence sources.
    
    Uses keyword matching, entity extraction, and pattern recognition
    to determine query intent with high confidence.
    """
    
    def __init__(self):
        self.intent_patterns = self._build_intent_patterns()
        self.entity_patterns = self._build_entity_patterns()
    
    def classify(self, query: str) -> QueryClassification:
        """Classify a query and determine routing target."""
        query_lower = query.lower()
        
        # Extract keywords and entities
        keywords = self._extract_keywords(query_lower)
        entities = self._extract_entities(query_lower)
        
        # Determine intent
        intent, confidence = self._determine_intent(query_lower, keywords, entities)
        
        # Determine routing target
        routing_target = self._get_routing_target(intent)
        
        return QueryClassification(
            intent=intent,
            confidence=confidence,
            keywords=keywords,
            entities=entities,
            routing_target=routing_target,
        )
    
    def _build_intent_patterns(self) -> Dict[QueryIntent, List[str]]:
        """Build keyword patterns for each intent."""
        return {
            QueryIntent.REPOSITORY: [
                "what does this repository do",
                "what is this project",
                "describe this repository",
                "repository summary",
                "project overview",
                "what is this codebase",
                "explain the repository",
                "what type of system",
                "what kind of system",
                "what type of project",
                "what kind of project",
                "system type",
                "project type",
            ],
            QueryIntent.ARCHITECTURE: [
                "architecture",
                "design pattern",
                "layered",
                "microservices",
                "hexagonal",
                "clean architecture",
                "ddd",
                "domain driven",
                "structure",
                "component",
            ],
            QueryIntent.API: [
                "api",
                "endpoint",
                "route",
                "http",
                "rest",
                "graphql",
                "webhook",
                "authentication",
                "authorization",
                "how many apis",
            ],
            QueryIntent.WORKFLOW: [
                "workflow",
                "flow",
                "pipeline",
                "process",
                "lifecycle",
                "request flow",
                "execution path",
                "trace",
                "how does",
                "call chain",
            ],
            QueryIntent.DATABASE: [
                "database",
                "schema",
                "table",
                "model",
                "orm",
                "migration",
                "sql",
                "query",
                "data store",
                "persistence",
            ],
            QueryIntent.SECURITY: [
                "security",
                "authentication",
                "authorization",
                "jwt",
                "oauth",
                "encryption",
                "vulnerability",
                "permission",
                "access control",
            ],
            QueryIntent.DEPLOYMENT: [
                "deploy",
                "deployment",
                "docker",
                "kubernetes",
                "k8s",
                "container",
                "infrastructure",
                "ci/cd",
                "pipeline",
                "production",
            ],
            QueryIntent.DEPENDENCY: [
                "depend",
                "import",
                "require",
                "package",
                "library",
                "module",
                "uses",
                "relies on",
                "what depends on",
            ],
            QueryIntent.FUNCTION: [
                "function",
                "method",
                "where is",
                "implemented",
                "defined",
                "who calls",
                "call graph",
                "signature",
                "parameters",
            ],
            QueryIntent.CLASS: [
                "class",
                "interface",
                "struct",
                "implement",
                "extend",
                "inherit",
                "object",
                "type",
            ],
            QueryIntent.FILE: [
                "file",
                "where is the file",
                "which file",
                "location",
                "path",
                "directory",
                "folder",
            ],
            QueryIntent.BUG: [
                "bug",
                "error",
                "issue",
                "problem",
                "fix",
                "debug",
                "exception",
                "crash",
            ],
            QueryIntent.PERFORMANCE: [
                "performance",
                "slow",
                "optimize",
                "latency",
                "throughput",
                "cache",
                "bottleneck",
            ],
            QueryIntent.CONFIGURATION: [
                "config",
                "configuration",
                "environment",
                "setting",
                "env",
                "variable",
                "option",
            ],
            QueryIntent.INFRASTRUCTURE: [
                "infrastructure",
                "server",
                "hosting",
                "cloud",
                "aws",
                "gcp",
                "azure",
                "monitoring",
            ],
        }
    
    def _build_entity_patterns(self) -> Dict[str, List[str]]:
        """Build patterns for entity extraction."""
        return {
            "symbol_name": [
                r'\b[A-Z][a-zA-Z0-9]*\b',  # CamelCase
                r'\b[a-z_][a-z0-9_]*\b',  # snake_case
            ],
            "file_path": [
                r'[\w/]+\.py',
                r'[\w/]+\.js',
                r'[\w/]+\.go',
                r'[\w/]+\.java',
            ],
            "route": [
                r'/[a-zA-Z0-9/_-]+',
                r'[A-Z]+\s+[A-Z]+\s+/[a-zA-Z0-9/_-]+',  # GET /path
            ],
        }
    
    def _extract_keywords(self, query: str) -> List[str]:
        """Extract keywords from query."""
        keywords = []
        
        # Check against intent patterns
        for intent, patterns in self.intent_patterns.items():
            for pattern in patterns:
                if pattern in query:
                    keywords.append(pattern)
        
        return keywords
    
    def _extract_entities(self, query: str) -> List[str]:
        """Extract entities from query."""
        entities = []
        
        # Extract symbol names (CamelCase and snake_case)
        camel_case = re.findall(r'\b[A-Z][a-zA-Z0-9]*\b', query)
        snake_case = re.findall(r'\b[a-z_][a-z0-9_]{2,}\b', query)
        entities.extend(camel_case)
        entities.extend(snake_case)
        
        # Extract file paths
        file_paths = re.findall(r'[\w/]+\.(py|js|go|java|ts|tsx|jsx)', query)
        entities.extend(file_paths)
        
        # Extract routes
        routes = re.findall(r'/[a-zA-Z0-9/_-]+', query)
        entities.extend(routes)
        
        return list(set(entities))  # Remove duplicates
    
    def _determine_intent(
        self,
        query: str,
        keywords: List[str],
        entities: List[str]
    ) -> Tuple[QueryIntent, float]:
        """Determine query intent from keywords and entities."""
        intent_scores = {}
        
        # Score each intent based on keyword matches
        for intent, patterns in self.intent_patterns.items():
            score = 0
            for pattern in patterns:
                if pattern in query:
                    score += 1
            intent_scores[intent] = score
        
        # Boost scores based on entity types
        if any('.' in e for e in entities):  # File-like entities
            intent_scores[QueryIntent.FILE] += 2
        
        if any(e[0].isupper() for e in entities):  # Class-like entities
            intent_scores[QueryIntent.CLASS] += 2
        
        if any(e[0].islower() and '_' in e for e in entities):  # Function-like entities
            intent_scores[QueryIntent.FUNCTION] += 2
        
        if any(e.startswith('/') for e in entities):  # Route-like entities
            intent_scores[QueryIntent.API] += 2
        
        # Find highest scoring intent
        if not intent_scores:
            return QueryIntent.GENERAL, 0.5
        
        max_intent = max(intent_scores.items(), key=lambda x: x[1])
        
        # Calculate confidence
        total_score = sum(intent_scores.values())
        if total_score == 0:
            confidence = 0.5
        else:
            confidence = max_intent[1] / total_score
        
        # Boost confidence if we have entities
        if entities:
            confidence = min(confidence + 0.2, 1.0)
        
        return max_intent[0], confidence
    
    def _get_routing_target(self, intent: QueryIntent) -> str:
        """Get routing target for intent."""
        routing_map = {
            QueryIntent.REPOSITORY: "repository_brain",
            QueryIntent.ARCHITECTURE: "architecture_summary",
            QueryIntent.API: "api_graph",
            QueryIntent.WORKFLOW: "workflow_graph",
            QueryIntent.DATABASE: "database_schema",
            QueryIntent.SECURITY: "security_summary",
            QueryIntent.DEPLOYMENT: "deployment_summary",
            QueryIntent.DEPENDENCY: "dependency_graph",
            QueryIntent.FUNCTION: "symbol_graph",
            QueryIntent.CLASS: "symbol_graph",
            QueryIntent.FILE: "symbol_graph",
            QueryIntent.BUG: "symbol_graph",
            QueryIntent.PERFORMANCE: "symbol_graph",
            QueryIntent.CONFIGURATION: "repository_brain",
            QueryIntent.INFRASTRUCTURE: "deployment_summary",
            QueryIntent.GENERAL: "repository_brain",
        }
        
        return routing_map.get(intent, "repository_brain")
    
    def route_query(
        self,
        query: str,
        repository_brain: Optional[Any] = None,
        symbol_graph: Optional[Any] = None,
        workflow_graph: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Route a query to the appropriate intelligence source.
        
        Returns routing information with target and data source.
        """
        classification = self.classify(query)
        
        routing_info = {
            "query": query,
            "classification": classification.to_dict(),
            "target": classification.routing_target,
            "data_source": self._get_data_source(classification.routing_target),
            "requires_vector_search": self._requires_vector_search(classification.intent),
        }
        
        return routing_info
    
    def _get_data_source(self, routing_target: str) -> str:
        """Get data source for routing target."""
        source_map = {
            "repository_brain": "RepositoryBrain",
            "architecture_summary": "RepositoryBrain.architecture_summary",
            "api_graph": "SymbolGraph (filtered by ROUTE type)",
            "workflow_graph": "WorkflowGraph",
            "database_schema": "RepositoryBrain.database_summary",
            "security_summary": "RepositoryBrain.security_summary",
            "deployment_summary": "RepositoryBrain.deployment_summary",
            "dependency_graph": "SymbolGraph (filtered by DEPENDS_ON edges)",
            "symbol_graph": "SymbolGraph",
        }
        
        return source_map.get(routing_target, "Vector Search")
    
    def _requires_vector_search(self, intent: QueryIntent) -> bool:
        """Determine if vector search is required for this intent."""
        # Only use vector search as fallback for general queries
        return intent == QueryIntent.GENERAL
    
    def batch_classify(self, queries: List[str]) -> List[QueryClassification]:
        """Classify multiple queries."""
        return [self.classify(query) for query in queries]
    
    def get_routing_statistics(self, queries: List[str]) -> Dict[str, Any]:
        """Get routing statistics for a batch of queries."""
        classifications = self.batch_classify(queries)
        
        intent_counts = {}
        target_counts = {}
        total_confidence = 0
        
        for classification in classifications:
            intent_counts[classification.intent.value] = intent_counts.get(classification.intent.value, 0) + 1
            target_counts[classification.routing_target] = target_counts.get(classification.routing_target, 0) + 1
            total_confidence += classification.confidence
        
        return {
            "total_queries": len(queries),
            "intent_distribution": intent_counts,
            "target_distribution": target_counts,
            "average_confidence": total_confidence / len(queries) if queries else 0,
            "vector_search_ratio": sum(1 for c in classifications if c.intent == QueryIntent.GENERAL) / len(queries) if queries else 0,
        }
