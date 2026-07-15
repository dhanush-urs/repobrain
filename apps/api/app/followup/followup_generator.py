"""
followup_generator.py — Follow-up Generation system.

Every answer automatically generates follow-up questions:
- Show Authentication Flow
- Show Related APIs
- Explain AuthService
- Show Dependencies
- Open Source Files
- Explain JWT
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any
from enum import Enum

from app.graph.symbol_graph import SymbolGraph, SymbolType
from app.brain.repository_brain import RepositoryBrain
from app.workflow.workflow_extractor import Workflow
from app.router.query_router import QueryIntent

logger = __import__("logging").getLogger(__name__)


class FollowUpType(Enum):
    """Types of follow-up questions."""
    WORKFLOW = "workflow"
    API = "api"
    SYMBOL = "symbol"
    ARCHITECTURE = "architecture"
    DEPENDENCY = "dependency"
    FILE = "file"
    EXPLANATION = "explanation"
    COMPARISON = "comparison"


@dataclass
class FollowUpQuestion:
    """A follow-up question."""
    question: str
    type: FollowUpType
    confidence: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "question": self.question,
            "type": self.type.value,
            "confidence": self.confidence,
            "metadata": self.metadata,
        }


class FollowUpGenerator:
    """
    Generates contextual follow-up questions based on:
    - Current question intent
    - Answer content
    - Available intelligence
    - Repository structure
    """
    
    def __init__(
        self,
        repository_brain: Optional[RepositoryBrain] = None,
        symbol_graph: Optional[SymbolGraph] = None,
        workflows: Optional[List[Workflow]] = None,
    ):
        self.repository_brain = repository_brain
        self.symbol_graph = symbol_graph
        self.workflows = workflows or []
    
    def generate(
        self,
        question: str,
        intent: QueryIntent,
        answer: str,
        referenced_symbols: Optional[List[str]] = None
    ) -> List[FollowUpQuestion]:
        """
        Generate follow-up questions based on context.
        
        Args:
            question: The original question
            intent: The classified intent
            answer: The generated answer
            referenced_symbols: Symbols referenced in the answer
        
        Returns:
            List of follow-up questions
        """
        follow_ups = []
        
        # Generate intent-specific follow-ups
        if intent == QueryIntent.REPOSITORY:
            follow_ups.extend(self._generate_repository_followups())
        elif intent == QueryIntent.ARCHITECTURE:
            follow_ups.extend(self._generate_architecture_followups())
        elif intent == QueryIntent.API:
            follow_ups.extend(self._generate_api_followups())
        elif intent == QueryIntent.WORKFLOW:
            follow_ups.extend(self._generate_workflow_followups())
        elif intent == QueryIntent.DATABASE:
            follow_ups.extend(self._generate_database_followups())
        elif intent in [QueryIntent.FUNCTION, QueryIntent.CLASS]:
            follow_ups.extend(self._generate_symbol_followups(referenced_symbols))
        elif intent == QueryIntent.DEPENDENCY:
            follow_ups.extend(self._generate_dependency_followups())
        elif intent == QueryIntent.SECURITY:
            follow_ups.extend(self._generate_security_followups())
        elif intent == QueryIntent.DEPLOYMENT:
            follow_ups.extend(self._generate_deployment_followups())
        
        # Generate general follow-ups
        follow_ups.extend(self._generate_general_followups())
        
        # Sort by confidence and limit to top 5
        follow_ups.sort(key=lambda x: x.confidence, reverse=True)
        return follow_ups[:5]
    
    def _generate_repository_followups(self) -> List[FollowUpQuestion]:
        """Generate follow-ups for repository questions."""
        follow_ups = []
        
        if self.repository_brain:
            # Architecture
            follow_ups.append(FollowUpQuestion(
                question="Explain the architecture in detail",
                type=FollowUpType.ARCHITECTURE,
                confidence=0.95,
                metadata={"source": "repository_brain"},
            ))
            
            # APIs
            if self.repository_brain.api_summary.total_endpoints > 0:
                follow_ups.append(FollowUpQuestion(
                    question="Show all API endpoints",
                    type=FollowUpType.API,
                    confidence=0.90,
                    metadata={"source": "repository_brain"},
                ))
            
            # Database
            if self.repository_brain.database_summary.total_tables > 0:
                follow_ups.append(FollowUpQuestion(
                    question="Show the database schema",
                    type=FollowUpType.EXPLANATION,
                    confidence=0.85,
                    metadata={"source": "repository_brain"},
                ))
            
            # Workflows
            if self.repository_brain.workflow_summary.total_workflows > 0:
                follow_ups.append(FollowUpQuestion(
                    question="Show key workflows",
                    type=FollowUpType.WORKFLOW,
                    confidence=0.85,
                    metadata={"source": "repository_brain"},
                ))
        
        return follow_ups
    
    def _generate_architecture_followups(self) -> List[FollowUpQuestion]:
        """Generate follow-ups for architecture questions."""
        follow_ups = []
        
        follow_ups.append(FollowUpQuestion(
            question="Show the key components",
            type=FollowUpType.ARCHITECTURE,
            confidence=0.90,
        ))
        
        follow_ups.append(FollowUpQuestion(
            question="Explain the data flow",
            type=FollowUpType.WORKFLOW,
            confidence=0.85,
        ))
        
        follow_ups.append(FollowUpQuestion(
            question="Show dependencies between components",
            type=FollowUpType.DEPENDENCY,
            confidence=0.80,
        ))
        
        return follow_ups
    
    def _generate_api_followups(self) -> List[FollowUpQuestion]:
        """Generate follow-ups for API questions."""
        follow_ups = []
        
        follow_ups.append(FollowUpQuestion(
            question="Show authentication flow",
            type=FollowUpType.WORKFLOW,
            confidence=0.90,
        ))
        
        follow_ups.append(FollowUpQuestion(
            question="Explain related APIs",
            type=FollowUpType.API,
            confidence=0.85,
        ))
        
        if self.repository_brain:
            follow_ups.append(FollowUpQuestion(
                question="Show API endpoints by category",
                type=FollowUpType.API,
                confidence=0.80,
                metadata={"categories": self.repository_brain.api_summary.endpoint_categories},
            ))
        
        return follow_ups
    
    def _generate_workflow_followups(self) -> List[FollowUpQuestion]:
        """Generate follow-ups for workflow questions."""
        follow_ups = []
        
        follow_ups.append(FollowUpQuestion(
            question="Show related workflows",
            type=FollowUpType.WORKFLOW,
            confidence=0.90,
        ))
        
        follow_ups.append(FollowUpQuestion(
            question="Explain the execution path",
            type=FollowUpType.WORKFLOW,
            confidence=0.85,
        ))
        
        follow_ups.append(FollowUpQuestion(
            question="Show dependencies in this workflow",
            type=FollowUpType.DEPENDENCY,
            confidence=0.80,
        ))
        
        return follow_ups
    
    def _generate_database_followups(self) -> List[FollowUpQuestion]:
        """Generate follow-ups for database questions."""
        follow_ups = []
        
        if self.repository_brain:
            for table in self.repository_brain.database_summary.tables[:3]:
                follow_ups.append(FollowUpQuestion(
                    question=f"Explain the {table['name']} table",
                    type=FollowUpType.EXPLANATION,
                    confidence=0.85,
                    metadata={"table": table},
                ))
            
            if self.repository_brain.database_summary.relationships:
                follow_ups.append(FollowUpQuestion(
                    question="Show table relationships",
                    type=FollowUpType.DEPENDENCY,
                    confidence=0.80,
                ))
        
        return follow_ups
    
    def _generate_symbol_followups(self, referenced_symbols: Optional[List[str]]) -> List[FollowUpQuestion]:
        """Generate follow-ups for symbol questions."""
        follow_ups = []
        
        if referenced_symbols:
            for symbol in referenced_symbols[:2]:
                follow_ups.append(FollowUpQuestion(
                    question=f"Show where {symbol} is used",
                    type=FollowUpType.SYMBOL,
                    confidence=0.90,
                    metadata={"symbol": symbol},
                ))
                
                follow_ups.append(FollowUpQuestion(
                    question=f"Explain {symbol} in detail",
                    type=FollowUpType.EXPLANATION,
                    confidence=0.85,
                    metadata={"symbol": symbol},
                ))
        
        follow_ups.append(FollowUpQuestion(
            question="Show related files",
            type=FollowUpType.FILE,
            confidence=0.80,
        ))
        
        follow_ups.append(FollowUpQuestion(
            question="Show dependencies",
            type=FollowUpType.DEPENDENCY,
            confidence=0.75,
        ))
        
        return follow_ups
    
    def _generate_dependency_followups(self) -> List[FollowUpQuestion]:
        """Generate follow-ups for dependency questions."""
        follow_ups = []
        
        follow_ups.append(FollowUpQuestion(
            question="Show reverse dependencies",
            type=FollowUpType.DEPENDENCY,
            confidence=0.85,
        ))
        
        follow_ups.append(FollowUpQuestion(
            question="Explain the dependency graph",
            type=FollowUpType.DEPENDENCY,
            confidence=0.80,
        ))
        
        return follow_ups
    
    def _generate_security_followups(self) -> List[FollowUpQuestion]:
        """Generate follow-ups for security questions."""
        follow_ups = []
        
        if self.repository_brain:
            for auth_method in self.repository_brain.security_summary.authentication_methods[:2]:
                follow_ups.append(FollowUpQuestion(
                    question=f"Explain {auth_method} implementation",
                    type=FollowUpType.EXPLANATION,
                    confidence=0.85,
                    metadata={"auth_method": auth_method},
                ))
        
        follow_ups.append(FollowUpQuestion(
            question="Show security middleware",
            type=FollowUpType.SYMBOL,
            confidence=0.80,
        ))
        
        return follow_ups
    
    def _generate_deployment_followups(self) -> List[FollowUpQuestion]:
        """Generate follow-ups for deployment questions."""
        follow_ups = []
        
        if self.repository_brain:
            for deployment_method in self.repository_brain.deployment_summary.deployment_methods[:2]:
                follow_ups.append(FollowUpQuestion(
                    question=f"Explain {deployment_method} setup",
                    type=FollowUpType.EXPLANATION,
                    confidence=0.85,
                    metadata={"deployment_method": deployment_method},
                ))
        
        follow_ups.append(FollowUpQuestion(
            question="Show CI/CD pipeline",
            type=FollowUpType.WORKFLOW,
            confidence=0.80,
        ))
        
        return follow_ups
    
    def _generate_general_followups(self) -> List[FollowUpQuestion]:
        """Generate general follow-ups."""
        follow_ups = []
        
        # Always offer to show source files
        follow_ups.append(FollowUpQuestion(
            question="Open source files",
            type=FollowUpType.FILE,
            confidence=0.75,
        ))
        
        # Offer to explore other topics
        follow_ups.append(FollowUpQuestion(
            question="Explore the codebase structure",
            type=FollowUpType.ARCHITECTURE,
            confidence=0.70,
        ))
        
        return follow_ups
    
    def generate_from_context(
        self,
        context_items: List[Any],
        max_followups: int = 5
    ) -> List[FollowUpQuestion]:
        """
        Generate follow-ups from retrieved context items.
        
        Args:
            context_items: Retrieved context items
            max_followups: Maximum number of follow-ups to generate
        
        Returns:
            List of follow-up questions
        """
        follow_ups = []
        
        for item in context_items[:max_followups]:
            # Generate follow-up based on context item type
            if hasattr(item, 'metadata'):
                if 'symbol_name' in item.metadata:
                    symbol_name = item.metadata['symbol_name']
                    follow_ups.append(FollowUpQuestion(
                        question=f"Explain {symbol_name} in detail",
                        type=FollowUpType.EXPLANATION,
                        confidence=0.85,
                        metadata={"symbol": symbol_name},
                    ))
                
                if 'section' in item.metadata:
                    section = item.metadata['section']
                    follow_ups.append(FollowUpQuestion(
                        question=f"Show more about {section}",
                        type=FollowUpType.EXPLANATION,
                        confidence=0.80,
                        metadata={"section": section},
                    ))
        
        return follow_ups[:max_followups]
