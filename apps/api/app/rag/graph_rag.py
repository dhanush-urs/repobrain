"""
graph_rag.py — Hybrid Graph RAG architecture.

Implements GraphRAG combining multiple intelligence sources:
- Repository Brain
- Symbol Graph
- Dependency Graph
- Workflow Graph
- Vector Search (fallback only)

The LLM receives structured context instead of random chunks.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any, Tuple
from enum import Enum

from app.graph.symbol_graph import SymbolGraph, SymbolType, EdgeType
from app.brain.repository_brain import RepositoryBrain
from app.workflow.workflow_extractor import Workflow
from app.router.query_router import QueryRouter, QueryIntent
from app.intelligence.symbol_intelligence import SymbolIntelligence
from app.evidence.evidence_engine import EvidenceEngine, EvidenceSet

logger = __import__("logging").getLogger(__name__)


class ContextSource(Enum):
    """Sources for context retrieval."""
    REPOSITORY_BRAIN = "repository_brain"
    SYMBOL_GRAPH = "symbol_graph"
    WORKFLOW_GRAPH = "workflow_graph"
    DEPENDENCY_GRAPH = "dependency_graph"
    VECTOR_SEARCH = "vector_search"


@dataclass
class ContextItem:
    """A single context item from a source."""
    source: ContextSource
    content: str
    relevance_score: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source.value,
            "content": self.content,
            "relevance_score": self.relevance_score,
            "metadata": self.metadata,
        }


@dataclass
class RetrievalResult:
    """Result of context retrieval."""
    query: str
    intent: QueryIntent
    context_items: List[ContextItem]
    sources_used: List[ContextSource]
    total_context_length: int
    retrieval_method: str
    confidence: float
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "query": self.query,
            "intent": self.intent.value,
            "context_items": [item.to_dict() for item in self.context_items],
            "sources_used": [source.value for source in self.sources_used],
            "total_context_length": self.total_context_length,
            "retrieval_method": self.retrieval_method,
            "confidence": self.confidence,
        }


@dataclass
class GraphRAGResponse:
    """Complete GraphRAG response."""
    answer: str
    retrieval_result: RetrievalResult
    evidence_set: EvidenceSet
    follow_up_questions: List[str]
    confidence: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    @property
    def evidence(self) -> EvidenceSet:
        """Expose evidence_set as evidence for backwards compatibility."""
        return self.evidence_set
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "answer": self.answer,
            "retrieval_result": self.retrieval_result.to_dict(),
            "evidence_set": self.evidence_set.to_dict(),
            "evidence": self.evidence_set.to_dict(),
            "follow_up_questions": self.follow_up_questions,
            "confidence": self.confidence,
            "metadata": self.metadata,
        }


class GraphRAG:
    """
    Hybrid Graph RAG implementation.
    
    Routes queries to appropriate intelligence sources based on intent:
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
    
    def __init__(
        self,
        repository_brain: Optional[RepositoryBrain] = None,
        symbol_graph: Optional[SymbolGraph] = None,
        workflows: Optional[List[Workflow]] = None,
        vector_search_client: Optional[Any] = None,
    ):
        self.repository_brain = repository_brain
        self.symbol_graph = symbol_graph
        self.workflows = workflows or []
        self.vector_search_client = vector_search_client
        
        self.query_router = QueryRouter()
        self.symbol_intelligence = SymbolIntelligence(symbol_graph) if symbol_graph else None
        self.evidence_engine = EvidenceEngine(symbol_graph, repository_brain, workflows)
    
    def query(self, question: str) -> GraphRAGResponse:
        """
        Process a query using GraphRAG.
        
        Args:
            question: The user's question
        
        Returns:
            Complete GraphRAG response with answer, evidence, and follow-ups
        """
        # 1. Classify query intent
        classification = self.query_router.classify(question)
        
        # 2. Retrieve context based on intent
        retrieval_result = self._retrieve_context(question, classification)
        
        # 3. Generate answer from context
        answer = self._generate_answer(question, retrieval_result)
        
        # 4. Extract evidence
        evidence_set = self._extract_evidence(answer, retrieval_result)
        
        # 5. Calculate confidence
        confidence = self._calculate_confidence(evidence_set, retrieval_result)
        
        # 6. Generate follow-up questions
        follow_ups = self._generate_follow_ups(question, classification, retrieval_result)
        
        return GraphRAGResponse(
            answer=answer,
            retrieval_result=retrieval_result,
            evidence_set=evidence_set,
            follow_up_questions=follow_ups,
            confidence=confidence,
            metadata={
                "classification": classification.to_dict(),
            },
        )
    
    def _retrieve_context(
        self,
        question: str,
        classification
    ) -> RetrievalResult:
        """Retrieve context based on query classification."""
        context_items = []
        sources_used = []
        
        # Route to appropriate intelligence source
        if classification.intent == QueryIntent.REPOSITORY:
            context_items, sources_used = self._retrieve_from_repository_brain(question)
        elif classification.intent == QueryIntent.ARCHITECTURE:
            context_items, sources_used = self._retrieve_from_architecture_summary(question)
        elif classification.intent == QueryIntent.API:
            context_items, sources_used = self._retrieve_from_api_graph(question)
        elif classification.intent == QueryIntent.WORKFLOW:
            context_items, sources_used = self._retrieve_from_workflow_graph(question)
        elif classification.intent == QueryIntent.DATABASE:
            context_items, sources_used = self._retrieve_from_database_schema(question)
        elif classification.intent in [QueryIntent.FUNCTION, QueryIntent.CLASS, QueryIntent.FILE]:
            context_items, sources_used = self._retrieve_from_symbol_graph(question, classification)
        elif classification.intent == QueryIntent.DEPENDENCY:
            context_items, sources_used = self._retrieve_from_dependency_graph(question)
        elif classification.intent == QueryIntent.SECURITY:
            context_items, sources_used = self._retrieve_from_security_summary(question)
        elif classification.intent == QueryIntent.DEPLOYMENT:
            context_items, sources_used = self._retrieve_from_deployment_summary(question)
        else:
            # Fallback to vector search
            context_items, sources_used = self._retrieve_from_vector_search(question)
        
        # Calculate total context length
        total_length = sum(len(item.content) for item in context_items)
        
        # Calculate retrieval confidence
        confidence = self._calculate_retrieval_confidence(context_items, sources_used)
        
        return RetrievalResult(
            query=question,
            intent=classification.intent,
            context_items=context_items,
            sources_used=sources_used,
            total_context_length=total_length,
            retrieval_method=self._get_retrieval_method(classification.intent),
            confidence=confidence,
        )
    
    def _retrieve_from_repository_brain(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Repository Brain."""
        if not self.repository_brain:
            return [], []
        
        context_items = []
        
        # Add repository summary
        repo_summary = self.repository_brain.repository_summary
        context_items.append(ContextItem(
            source=ContextSource.REPOSITORY_BRAIN,
            content=f"Repository: {repo_summary.name}\nDescription: {repo_summary.description}\n"
                      f"Primary Language: {repo_summary.primary_language}\n"
                      f"Technologies: {', '.join(repo_summary.technologies)}\n"
                      f"Total Files: {repo_summary.total_files}\n"
                      f"Total Symbols: {repo_summary.total_symbols}",
            relevance_score=1.0,
            metadata={"section": "repository_summary"},
        ))
        
        # Add architecture summary
        arch_summary = self.repository_brain.architecture_summary
        # Safely get iterable attributes
        arch_patterns = getattr(arch_summary, 'architecture_patterns', [])
        if not hasattr(arch_patterns, '__iter__') or isinstance(arch_patterns, (str, bytes)):
            arch_patterns = []
        key_components = getattr(arch_summary, 'key_components', [])
        if not hasattr(key_components, '__iter__') or isinstance(key_components, (str, bytes)):
            key_components = []
        context_items.append(ContextItem(
            source=ContextSource.REPOSITORY_BRAIN,
            content=f"Architecture: {getattr(arch_summary, 'primary_architecture', 'Unknown')}\n"
                      f"Patterns: {', '.join(arch_patterns)}\n"
                      f"Key Components: {', '.join(key_components)}",
            relevance_score=0.9,
            metadata={"section": "architecture_summary"},
        ))
        
        # Add domain summary
        domain_summary = getattr(self.repository_brain, 'domain_summary', None)
        if domain_summary:
            domains = getattr(domain_summary, 'domains', [])
            if not hasattr(domains, '__iter__') or isinstance(domains, (str, bytes)):
                domains = []
            domain_names = []
            for domain in domains:
                if isinstance(domain, dict) and 'name' in domain:
                    domain_names.append(domain['name'])
                elif isinstance(domain, str):
                    domain_names.append(domain)
            if domain_names:
                context_items.append(ContextItem(
                    source=ContextSource.REPOSITORY_BRAIN,
                    content=f"Major Domains: {', '.join(domain_names)}",
                    relevance_score=0.95,
                    metadata={"section": "domain_summary"},
                ))
        
        return context_items, [ContextSource.REPOSITORY_BRAIN]
    
    def _retrieve_from_architecture_summary(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Architecture Summary."""
        if not self.repository_brain:
            return [], []
        
        context_items = []
        arch_summary = self.repository_brain.architecture_summary
        
        # Safely get iterable attributes
        arch_patterns = getattr(arch_summary, 'architecture_patterns', [])
        if not hasattr(arch_patterns, '__iter__') or isinstance(arch_patterns, (str, bytes)):
            arch_patterns = []
        key_components = getattr(arch_summary, 'key_components', [])
        if not hasattr(key_components, '__iter__') or isinstance(key_components, (str, bytes)):
            key_components = []
        data_flow = getattr(arch_summary, 'data_flow', [])
        if not hasattr(data_flow, '__iter__') or isinstance(data_flow, (str, bytes)):
            data_flow = []
        layer_structure = getattr(arch_summary, 'layer_structure', {})
        if not isinstance(layer_structure, dict):
            layer_structure = {}
        
        context_items.append(ContextItem(
            source=ContextSource.REPOSITORY_BRAIN,
            content=f"Architecture: {getattr(arch_summary, 'primary_architecture', 'Unknown')}\n"
                      f"Patterns: {', '.join(arch_patterns)}\n"
                      f"Layer Structure: {layer_structure}\n"
                      f"Key Components: {', '.join(key_components)}\n"
                      f"Data Flow: {', '.join(data_flow)}",
            relevance_score=1.0,
            metadata={"section": "architecture_summary"},
        ))
        
        return context_items, [ContextSource.REPOSITORY_BRAIN]
    
    def _retrieve_from_api_graph(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from API Graph (Symbol Graph filtered by ROUTE type)."""
        if not self.symbol_graph:
            return [], []
        
        context_items = []
        route_nodes = self.symbol_graph.get_nodes_by_type(SymbolType.ROUTE)
        
        for node in route_nodes[:20]:  # Limit to 20 routes
            context_items.append(ContextItem(
                source=ContextSource.SYMBOL_GRAPH,
                content=f"Route: {node.name}\nFile: {node.file_path}\nLine: {node.line_start}",
                relevance_score=0.8,
                metadata={"node_id": node.id, "type": "ROUTE"},
            ))
        
        return context_items, [ContextSource.SYMBOL_GRAPH]
    
    def _retrieve_from_workflow_graph(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Workflow Graph."""
        if not self.workflows:
            return [], []
        
        context_items = []
        
        for workflow in self.workflows[:10]:  # Limit to 10 workflows
            steps_str = " → ".join([step.symbol_name for step in workflow.steps])
            context_items.append(ContextItem(
                source=ContextSource.WORKFLOW_GRAPH,
                content=f"Workflow: {workflow.name}\nType: {workflow.workflow_type.value}\n"
                          f"Steps: {steps_str}\nEntry: {workflow.entry_point}",
                relevance_score=0.9,
                metadata={"workflow_id": workflow.id},
            ))
        
        return context_items, [ContextSource.WORKFLOW_GRAPH]
    
    def _retrieve_from_database_schema(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Database Schema."""
        if not self.repository_brain:
            return [], []
        
        context_items = []
        db_summary = self.repository_brain.database_summary
        
        context_items.append(ContextItem(
            source=ContextSource.REPOSITORY_BRAIN,
            content=f"Database Type: {db_summary.database_type}\n"
                      f"Total Tables: {db_summary.total_tables}\n"
                      f"ORM: {db_summary.orm_framework or 'None'}\n"
                      f"Migration System: {db_summary.migration_system or 'None'}",
            relevance_score=1.0,
            metadata={"section": "database_summary"},
        ))
        
        # Add table information
        for table in db_summary.tables[:10]:
            context_items.append(ContextItem(
                source=ContextSource.REPOSITORY_BRAIN,
                content=f"Table: {table['name']}\nFile: {table['file']}",
                relevance_score=0.8,
                metadata={"section": "database_tables"},
            ))
        
        # Add repository information if available
        if hasattr(db_summary, 'repositories') and db_summary.repositories:
            repo_lines = []
            for repo in db_summary.repositories[:10]:
                repo_lines.append(f"Repository: {repo['name']} (Entity: {repo['entity']}, Methods: {', '.join(repo['methods'])})")
            context_items.append(ContextItem(
                source=ContextSource.REPOSITORY_BRAIN,
                content="Repositories:\n" + "\n".join(repo_lines),
                relevance_score=0.9,
                metadata={"section": "database_repositories"},
            ))
        
        return context_items, [ContextSource.REPOSITORY_BRAIN]
    
    def _retrieve_from_symbol_graph(
        self,
        question: str,
        classification
    ) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Symbol Graph."""
        if not self.symbol_graph or not self.symbol_intelligence:
            return [], []
        
        context_items = []
        
        # Extract entities from question
        entities = classification.entities
        
        for entity in entities[:10]:  # Limit to 10 entities
            # Get symbol intelligence
            intel = self.symbol_intelligence.get_complete_intelligence(entity)
            
            if intel.definition:
                context_items.append(ContextItem(
                    source=ContextSource.SYMBOL_GRAPH,
                    content=f"Symbol: {intel.definition.name}\n"
                              f"Type: {intel.definition.type.value}\n"
                              f"File: {intel.definition.file_path}\n"
                              f"Line: {intel.definition.line_start}\n"
                              f"Signature: {intel.definition.signature or 'N/A'}",
                    relevance_score=1.0,
                    metadata={"symbol_name": entity},
                ))
            
            # Add relationships
            if intel.calls:
                calls_str = ", ".join([r.related_symbol_name for r in intel.calls[:5]])
                context_items.append(ContextItem(
                    source=ContextSource.SYMBOL_GRAPH,
                    content=f"Calls: {calls_str}",
                    relevance_score=0.7,
                    metadata={"symbol_name": entity, "relation": "calls"},
                ))
        
        return context_items, [ContextSource.SYMBOL_GRAPH]
    
    def _retrieve_from_dependency_graph(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Dependency Graph (Symbol Graph filtered by DEPENDS_ON edges)."""
        if not self.symbol_graph:
            return [], []
        
        context_items = []
        
        # Get all DEPENDS_ON edges
        for edge in self.symbol_graph.edges[:50]:  # Limit to 50 edges
            if edge.edge_type == EdgeType.DEPENDS_ON:
                source = self.symbol_graph.get_node(edge.source_id)
                target = self.symbol_graph.get_node(edge.target_id)
                
                if source and target:
                    context_items.append(ContextItem(
                        source=ContextSource.DEPENDENCY_GRAPH,
                        content=f"{source.name} depends on {target.name}",
                        relevance_score=0.7,
                        metadata={"source": source.name, "target": target.name},
                    ))
        
        return context_items, [ContextSource.DEPENDENCY_GRAPH]
    
    def _retrieve_from_security_summary(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Security Summary."""
        if not self.repository_brain:
            return [], []
        
        context_items = []
        sec_summary = self.repository_brain.security_summary
        
        context_items.append(ContextItem(
            source=ContextSource.REPOSITORY_BRAIN,
            content=f"Authentication Methods: {', '.join(sec_summary.authentication_methods)}\n"
                      f"Authorization Patterns: {', '.join(sec_summary.authorization_patterns)}\n"
                      f"Security Middleware: {', '.join(sec_summary.security_middleware)}\n"
                      f"Encryption: {', '.join(sec_summary.encryption_used)}",
            relevance_score=1.0,
            metadata={"section": "security_summary"},
        ))
        
        return context_items, [ContextSource.REPOSITORY_BRAIN]
    
    def _retrieve_from_deployment_summary(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Deployment Summary."""
        if not self.repository_brain:
            return [], []
        
        context_items = []
        deploy_summary = self.repository_brain.deployment_summary
        
        context_items.append(ContextItem(
            source=ContextSource.REPOSITORY_BRAIN,
            content=f"Deployment Methods: {', '.join(deploy_summary.deployment_methods)}\n"
                      f"Containerization: {', '.join(deploy_summary.containerization)}\n"
                      f"Cloud Platforms: {', '.join(deploy_summary.cloud_platforms)}\n"
                      f"CI/CD: {', '.join(deploy_summary.ci_cd_systems)}",
            relevance_score=1.0,
            metadata={"section": "deployment_summary"},
        ))
        
        return context_items, [ContextSource.REPOSITORY_BRAIN]
    
    def _retrieve_from_vector_search(self, question: str) -> Tuple[List[ContextItem], List[ContextSource]]:
        """Retrieve context from Vector Search (fallback only)."""
        if not self.vector_search_client:
            return [], []
        
        context_items = []
        
        # This would call the actual vector search client
        # For now, return empty as vector search is fallback only
        logger.warning("Vector search requested but not implemented")
        
        return context_items, [ContextSource.VECTOR_SEARCH]
    
    def _generate_answer(self, question: str, retrieval_result: RetrievalResult) -> str:
        """Generate answer from retrieved context, using the LLM when available."""
        if not retrieval_result.context_items:
            return "UNKNOWN - Insufficient evidence to answer this question."

        # Format context
        context_parts = [item.content for item in retrieval_result.context_items]
        context_str = "\n\n".join(context_parts)

        # Try to call the configured LLM provider
        try:
            from app.llm.providers import get_chat_provider
            provider = get_chat_provider()
        except Exception:
            provider = None

        if provider:
            system_prompt = (
                "You are a repository intelligence assistant.\n"
                "Answer the question using ONLY the provided repository context.\n"
                "Do NOT invent files, functions, or services that are not shown.\n"
                "If evidence is insufficient, reply with: "
                "\"UNKNOWN - Insufficient evidence to answer this question.\"\n"
                "Be concise and cite sources where possible."
            )
            user_prompt = f"Question: {question}\n\nRepository context:\n{context_str}"
            try:
                answer = provider.answer(system_prompt, user_prompt)
                if answer and len(answer.strip()) >= 10:
                    return answer.strip()
            except Exception as exc:
                logger.warning("GraphRAG LLM call failed, using deterministic fallback: %s", exc)

        # Deterministic fallback: concatenate context
        answer = "Based on the repository intelligence:\n\n"
        answer += context_str
        return answer

    
    def _extract_evidence(self, answer: str, retrieval_result: RetrievalResult) -> EvidenceSet:
        """Extract evidence from answer and retrieval result."""
        # Extract entities from context items
        referenced_symbols = []
        referenced_files = []
        
        for item in retrieval_result.context_items:
            if "symbol_name" in item.metadata:
                referenced_symbols.append(item.metadata["symbol_name"])
            if "node_id" in item.metadata:
                # Extract file from symbol graph node
                node = self.symbol_graph.get_node(item.metadata["node_id"]) if self.symbol_graph else None
                if node:
                    referenced_files.append(node.file_path)
        
        return self.evidence_engine.extract_evidence(answer, referenced_symbols, referenced_files)
    
    def _calculate_confidence(self, evidence_set: EvidenceSet, retrieval_result: RetrievalResult) -> float:
        """Calculate overall confidence."""
        # Combine retrieval confidence with evidence confidence
        retrieval_conf = retrieval_result.confidence
        evidence_conf = evidence_set.overall_confidence
        
        # Weighted average
        return (retrieval_conf * 0.6) + (evidence_conf * 0.4)
    
    def _generate_follow_ups(
        self,
        question: str,
        classification,
        retrieval_result: RetrievalResult
    ) -> List[str]:
        """Generate follow-up questions based on context."""
        follow_ups = []
        
        # Generate follow-ups based on intent
        if classification.intent == QueryIntent.REPOSITORY:
            follow_ups.extend([
                "Show architecture details",
                "Explain API structure",
                "Show database schema",
            ])
        elif classification.intent == QueryIntent.ARCHITECTURE:
            follow_ups.extend([
                "Show key components",
                "Explain data flow",
                "Show dependencies",
            ])
        elif classification.intent == QueryIntent.API:
            follow_ups.extend([
                "Show authentication flow",
                "Explain API endpoints",
                "Show related workflows",
            ])
        elif classification.intent == QueryIntent.WORKFLOW:
            follow_ups.extend([
                "Show related workflows",
                "Explain execution path",
                "Show dependencies",
            ])
        elif classification.intent in [QueryIntent.FUNCTION, QueryIntent.CLASS]:
            follow_ups.extend([
                "Show related files",
                "Explain dependencies",
                "Show usage examples",
            ])
        
        return follow_ups[:5]  # Limit to 5 follow-ups
    
    def _get_retrieval_method(self, intent: QueryIntent) -> str:
        """Get retrieval method name for intent."""
        method_map = {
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
            QueryIntent.GENERAL: "vector_search",
        }
        
        return method_map.get(intent, "vector_search")
    
    def _calculate_retrieval_confidence(self, context_items: List[ContextItem], sources_used: List[ContextSource]) -> float:
        """Calculate confidence in retrieval results."""
        if not context_items:
            return 0.0
        
        # Base confidence from having context
        confidence = 0.5
        
        # Boost for multiple sources
        if len(sources_used) > 1:
            confidence += 0.2
        
        # Boost for high relevance items
        high_relevance = sum(1 for item in context_items if item.relevance_score > 0.8)
        if high_relevance > 0:
            confidence += 0.1 * min(high_relevance / len(context_items), 1.0)
        
        return min(confidence, 1.0)
