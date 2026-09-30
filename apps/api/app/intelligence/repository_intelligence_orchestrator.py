"""
repository_intelligence_orchestrator.py — Main integration orchestrator for Repository Intelligence.

Ties together all intelligence components:
- Symbol Graph
- Repository Brain
- Workflow Extraction
- Query Router
- Evidence Engine
- Confidence Calculator
- Symbol Intelligence
- Graph RAG
- Follow-up Generator
- Flow Visualizer
- Knowledge Storage

This is the main entry point for the intelligence system.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any
from pathlib import Path
from datetime import datetime
import logging

from app.graph.symbol_graph import SymbolGraph
from app.graph.symbol_parsers import get_parser_for_language
from app.brain.repository_brain import RepositoryBrain, RepositoryBrainGenerator
from app.workflow.workflow_extractor import WorkflowExtractor, Workflow
from app.router.query_router import QueryRouter, QueryIntent
from app.evidence.evidence_engine import EvidenceEngine, EvidenceSet
from app.evidence.confidence_calculator import ConfidenceCalculator, ConfidenceScore
from app.intelligence.symbol_intelligence import SymbolIntelligence
from app.rag.graph_rag import GraphRAG, GraphRAGResponse
from app.followup.followup_generator import FollowUpGenerator
from app.visualization.flow_visualizer import FlowVisualizer, ExecutionFlow
from app.storage.knowledge_storage import KnowledgeStorage, StorageMetadata

logger = logging.getLogger(__name__)


@dataclass
class IntelligencePipelineResult:
    """Result of the intelligence pipeline."""
    repository_id: str
    success: bool
    duration_seconds: float
    symbol_graph: Optional[SymbolGraph] = None
    repository_brain: Optional[RepositoryBrain] = None
    workflows: List[Workflow] = field(default_factory=list)
    metadata: Optional[StorageMetadata] = None
    errors: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "success": self.success,
            "duration_seconds": self.duration_seconds,
            "symbol_graph_stats": self.symbol_graph.get_statistics() if self.symbol_graph else None,
            "repository_brain_summary": self.repository_brain.repository_summary.to_dict() if self.repository_brain else None,
            "workflow_count": len(self.workflows),
            "metadata": self.metadata.to_dict() if self.metadata else None,
            "errors": self.errors,
        }


@dataclass
class QueryResult:
    """Result of a query to the intelligence system."""
    repository_id: str
    question: str
    answer: str
    intent: QueryIntent
    evidence: EvidenceSet
    confidence: float
    follow_ups: List[str]
    retrieval_method: str
    execution_flow: Optional[ExecutionFlow] = None
    duration_seconds: float = 0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "question": self.question,
            "answer": self.answer,
            "intent": self.intent.value,
            "evidence": self.evidence.to_dict(),
            "confidence": self.confidence,
            "follow_ups": self.follow_ups,
            "retrieval_method": self.retrieval_method,
            "execution_flow": self.execution_flow.to_dict() if self.execution_flow else None,
            "duration_seconds": self.duration_seconds,
        }


class RepositoryIntelligenceOrchestrator:
    """
    Main orchestrator for Repository Intelligence system.
    
    Coordinates:
    1. Indexing pipeline (symbol extraction, brain generation, workflow extraction)
    2. Query pipeline (routing, retrieval, evidence extraction, answer generation)
    3. Storage (persistence of all intelligence)
    4. Visualization (flow diagrams)
    
    Performance target: <2 seconds for queries
    """
    
    def __init__(self, db_session):
        self.db_session = db_session
        self.storage = KnowledgeStorage(db_session)
        
        # Initialize components
        self.query_router = QueryRouter()
        self.confidence_calculator = ConfidenceCalculator()
        self.flow_visualizer = FlowVisualizer()
        
        # Runtime components (loaded per repository)
        self.symbol_graph: Optional[SymbolGraph] = None
        self.repository_brain: Optional[RepositoryBrain] = None
        self.workflows: List[Workflow] = []
        
        # Intelligence components
        self.symbol_intelligence: Optional[SymbolIntelligence] = None
        self.evidence_engine: Optional[EvidenceEngine] = None
        self.graph_rag: Optional[GraphRAG] = None
        self.followup_generator: Optional[FollowUpGenerator] = None
    
    def index_repository(
        self,
        repository_id: str,
        repository_path: Path,
        force_reindex: bool = False
    ) -> IntelligencePipelineResult:
        """
        Index a repository and generate all intelligence.
        
        Args:
            repository_id: Repository identifier
            repository_path: Path to repository
            force_reindex: Whether to force reindex even if intelligence exists
        
        Returns:
            Intelligence pipeline result
        """
        start_time = datetime.utcnow()
        errors = []
        
        try:
            # Check if intelligence already exists
            if not force_reindex and self.storage.has_intelligence(repository_id):
                logger.info(f"Intelligence already exists for {repository_id}, skipping indexing")
                return IntelligencePipelineResult(
                    repository_id=repository_id,
                    success=True,
                    duration_seconds=0.0,
                    metadata=self.storage.get_storage_statistics(repository_id),
                )
            
            logger.info(f"Starting intelligence indexing for {repository_id}")
            
            # Phase 1: Build Symbol Graph
            logger.info("Phase 1: Building Symbol Graph")
            symbol_graph, graph_errors = self._build_symbol_graph(repository_id, repository_path)
            errors.extend(graph_errors)
            
            if not symbol_graph:
                raise Exception("Failed to build symbol graph")
            
            self.symbol_graph = symbol_graph
            
            # Phase 2: Generate Repository Brain
            logger.info("Phase 2: Generating Repository Brain")
            repository_brain, brain_errors = self._generate_repository_brain(
                repository_id, repository_path, symbol_graph
            )
            errors.extend(brain_errors)
            
            self.repository_brain = repository_brain
            
            # Phase 3: Extract Workflows
            logger.info(" Phase 3: Extracting Workflows")
            workflow_extractor = WorkflowExtractor(repository_id, symbol_graph)
            workflows = workflow_extractor.extract_all()
            self.workflows = workflows
            
            # Phase 4: Store Intelligence
            logger.info("Phase 4: Storing Intelligence")
            duration = (datetime.utcnow() - start_time).total_seconds()
            metadata = self.storage.store_intelligence(
                repository_id,
                symbol_graph,
                repository_brain,
                workflows,
                duration
            )
            
            # Initialize runtime components
            self._initialize_runtime_components()
            
            logger.info(f"Indexing completed in {duration:.2f}s")
            
            return IntelligencePipelineResult(
                repository_id=repository_id,
                success=True,
                duration_seconds=duration,
                symbol_graph=symbol_graph,
                repository_brain=repository_brain,
                workflows=workflows,
                metadata=metadata,
                errors=errors,
            )
            
        except Exception as e:
            duration = (datetime.utcnow() - start_time).total_seconds()
            logger.error(f"Indexing failed for {repository_id}: {e}")
            errors.append(str(e))
            
            return IntelligencePipelineResult(
                repository_id=repository_id,
                success=False,
                duration_seconds=duration,
                errors=errors,
            )
    
    def _build_symbol_graph(
        self,
        repository_id: str,
        repository_path: Path
    ) -> Tuple[Optional[SymbolGraph], List[str]]:
        """Build symbol graph from existing AST nodes in DB."""
        errors = []
        try:
            from app.db.models.file import File
            from app.db.models.symbol import Symbol
            from app.db.models.symbol_edge import SymbolEdge
            from app.graph.symbol_graph import SymbolNode, Edge, SymbolType, Visibility, EdgeType
            
            symbol_graph = SymbolGraph(repository_id)
            
            # 1. Fetch all symbols from DB
            db_symbols = self.db_session.query(Symbol, File.path, File.language).join(
                File, Symbol.file_id == File.id
            ).filter(Symbol.repository_id == repository_id).all()
            
            # Map symbol.id to node_id
            sym_id_to_node_id = {}
            for sym, fpath, lang in db_symbols:
                stype = sym.symbol_type.upper() if sym.symbol_type else "VARIABLE"
                try:
                    mapped_type = SymbolType[stype]
                except KeyError:
                    mapped_type = SymbolType.VARIABLE
                    
                node_id = f"{repository_id}:{mapped_type.value}:{sym.qualified_name or sym.name}"
                sym_id_to_node_id[sym.id] = node_id
                
                node = SymbolNode(
                    id=node_id,
                    repository_id=repository_id,
                    name=sym.name,
                    qualified_name=sym.qualified_name,
                    type=mapped_type,
                    language=lang,
                    file_path=str(fpath),
                    line_start=sym.start_line,
                    line_end=sym.end_line,
                    signature=sym.signature,
                )
                symbol_graph.add_node(node)
                
            # 2. Fetch all resolved dependency edges from DB
            db_edges = self.db_session.query(SymbolEdge).filter(
                SymbolEdge.repository_id == repository_id,
            ).all()
            
            for dep in db_edges:
                if dep.source_symbol_id not in sym_id_to_node_id or dep.target_symbol_id not in sym_id_to_node_id:
                    continue
                    
                source_id = sym_id_to_node_id[dep.source_symbol_id]
                target_id = sym_id_to_node_id[dep.target_symbol_id]
                
                edge_type_str = dep.edge_type.upper()
                try:
                    etype = EdgeType[edge_type_str]
                except KeyError:
                    etype = EdgeType.USES
                    
                edge = Edge(
                    repository_id=repository_id,
                    source_id=source_id,
                    target_id=target_id,
                    edge_type=etype,
                )
                symbol_graph.add_edge(edge)
                
            logger.info(f"Built symbol graph from DB with {len(symbol_graph.nodes)} nodes and {len(symbol_graph.edges)} edges")
            return symbol_graph, []
            
        except Exception as e:
            import traceback
            error_msg = f"Failed to build symbol graph: {e}\n{traceback.format_exc()}"
            logger.error(error_msg)
            errors.append(error_msg)
            return None, errors
    def _detect_primary_language(self, repository_path: Path) -> str:
        """Detect primary language from repository."""
        # Check for manifest files
        manifest_priority = [
            ("go.mod", "Go"),
            ("Cargo.toml", "Rust"),
            ("pom.xml", "Java"),
            ("build.gradle", "Java"),
            ("composer.json", "PHP"),
            ("package.json", "JavaScript"),
            ("pyproject.toml", "Python"),
            ("requirements.txt", "Python"),
        ]
        
        for manifest, language in manifest_priority:
            if (repository_path / manifest).exists():
                return language
        
        # Fallback to file extension analysis
        file_counts = {}
        for ext in [".py", ".js", ".ts", ".go", ".java", ".rs", ".php"]:
            count = len(list(repository_path.rglob(f"*{ext}")))
            if count > 0:
                file_counts[ext] = count
        
        if file_counts:
            ext_map = {
                ".py": "Python",
                ".js": "JavaScript",
                ".ts": "TypeScript",
                ".go": "Go",
                ".java": "Java",
                ".rs": "Rust",
                ".php": "PHP",
            }
            return ext_map.get(max(file_counts.items(), key=lambda x: x[1])[0], "Python")
        
        return "Python"  # Default fallback
    
    def _generate_repository_brain(
        self,
        repository_id: str,
        repository_path: Path,
        symbol_graph: SymbolGraph
    ) -> Tuple[Optional[RepositoryBrain], List[str]]:
        """Generate repository brain from symbol graph and repository structure."""
        errors = []
        
        try:
            # Extract folder structure
            folder_structure = self._extract_folder_structure(repository_path)
            
            # Extract configuration files
            config_files = self._extract_config_files(repository_path)
            
            # Generate brain
            brain_generator = RepositoryBrainGenerator(repository_id, repository_path)
            repository_brain = brain_generator.generate(
                symbol_graph,
                folder_structure,
                config_files
            )
            
            logger.info("Generated repository brain with all summaries")
            
            return repository_brain, []
            
        except Exception as e:
            error_msg = f"Failed to generate repository brain: {e}"
            logger.error(error_msg)
            errors.append(error_msg)
            return None, errors
    
    def _extract_folder_structure(self, repository_path: Path) -> Dict[str, List[str]]:
        """Extract folder structure from repository."""
        folder_structure = {}
        
        for item in repository_path.iterdir():
            if item.is_dir() and not item.name.startswith('.'):
                files = []
                for file in item.rglob("*"):
                    if file.is_file() and not file.name.startswith('.'):
                        files.append(str(file.relative_to(repository_path)))
                folder_structure[item.name] = files
        
        return folder_structure
    
    def _extract_config_files(self, repository_path: Path) -> Dict[str, str]:
        """Extract configuration files from repository."""
        config_files = {}
        
        config_names = [
            "package.json", "requirements.txt", "go.mod", "Cargo.toml",
            "pom.xml", "build.gradle", "composer.json", "pyproject.toml",
            "Dockerfile", "docker-compose.yml", ".env.example",
            "README.md", "config.yml", "config.yaml"
        ]
        
        for config_name in config_names:
            config_path = repository_path / config_name
            if config_path.exists():
                try:
                    content = config_path.read_text(encoding="utf-8")
                    config_files[config_name] = content
                except Exception as e:
                    logger.warning(f"Failed to read {config_name}: {e}")
        
        return config_files
    
    def _initialize_runtime_components(self) -> None:
        """Initialize runtime components for querying."""
        if self.symbol_graph:
            self.symbol_intelligence = SymbolIntelligence(self.symbol_graph)
        
        self.evidence_engine = EvidenceEngine(
            self.symbol_graph,
            self.repository_brain,
            self.workflows
        )
        
        self.graph_rag = GraphRAG(
            self.repository_brain,
            self.symbol_graph,
            self.workflows
        )
        
        self.followup_generator = FollowUpGenerator(
            self.repository_brain,
            self.symbol_graph,
            self.workflows
        )
    
    def load_intelligence(self, repository_id: str) -> bool:
        """
        Load intelligence from storage for querying.
        
        Args:
            repository_id: Repository identifier
        
        Returns:
            True if loaded successfully, False otherwise
        """
        try:
            intelligence = self.storage.load_intelligence(repository_id)
            
            if not intelligence["symbol_graph"]:
                logger.warning(f"No symbol graph found for {repository_id}")
                return False
            
            self.symbol_graph = intelligence["symbol_graph"]
            self.repository_brain = intelligence["repository_brain"]
            self.workflows = intelligence["workflows"]
            
            # Initialize runtime components
            self._initialize_runtime_components()
            
            logger.info(f"Loaded intelligence for {repository_id}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to load intelligence for {repository_id}: {e}")
            return False
    
    def query(
        self,
        repository_id: str,
        question: str,
        include_execution_flow: bool = False
    ) -> QueryResult:
        """
        Query the intelligence system.
        
        Args:
            repository_id: Repository identifier
            question: User's question
            include_execution_flow: Whether to include execution flow visualization
        
        Returns:
            Query result with answer, evidence, and follow-ups
        """
        start_time = datetime.utcnow()
        
        # Load intelligence if not already loaded
        if not self.symbol_graph or not self.repository_brain:
            if not self.load_intelligence(repository_id):
                return QueryResult(
                    repository_id=repository_id,
                    question=question,
                    answer="UNKNOWN - Repository intelligence not available",
                    intent=QueryIntent.GENERAL,
                    evidence=EvidenceSet(),
                    confidence=0.0,
                    follow_ups=[],
                    retrieval_method="none",
                    duration_seconds=0,
                )
        
        try:
            # Use GraphRAG to process query
            graph_rag_response = self.graph_rag.query(question)
            
            # Extract execution flow if requested
            execution_flow = None
            if include_execution_flow:
                execution_flow = self._extract_execution_flow(
                    question,
                    graph_rag_response.retrieval_result.intent
                )
            
            duration = (datetime.utcnow() - start_time).total_seconds()
            
            return QueryResult(
                repository_id=repository_id,
                question=question,
                answer=graph_rag_response.answer,
                intent=graph_rag_response.retrieval_result.intent,
                evidence=graph_rag_response.evidence_set,
                confidence=graph_rag_response.confidence,
                follow_ups=graph_rag_response.follow_up_questions,
                retrieval_method=graph_rag_response.retrieval_result.retrieval_method,
                execution_flow=execution_flow,
                duration_seconds=duration,
            )
            
        except Exception as e:
            logger.error(f"Query failed for {repository_id}: {e}")
            duration = (datetime.utcnow() - start_time).total_seconds()
            
            return QueryResult(
                repository_id=repository_id,
                question=question,
                answer="UNKNOWN - Query processing failed",
                intent=QueryIntent.GENERAL,
                evidence=EvidenceSet(),
                confidence=0.0,
                follow_ups=[],
                retrieval_method="error",
                duration_seconds=duration,
            )
    
    def _extract_execution_flow(
        self,
        question: str,
        intent: QueryIntent
    ) -> Optional[ExecutionFlow]:
        """Extract execution flow for visualization based on question and intent."""
        if intent == QueryIntent.WORKFLOW:
            # Find relevant workflow
            for workflow in self.workflows:
                if workflow.name.lower() in question.lower():
                    return self.flow_visualizer.visualize_workflow(workflow)
        
        elif intent == QueryIntent.API:
            # Extract API flow from question
            # Try to find route in question
            for node in self.symbol_graph.nodes.values():
                if node.type == SymbolType.ROUTE and node.name.lower() in question.lower():
                    return self.flow_visualizer.visualize_api_flow(node.name)
        
        elif intent in [QueryIntent.FUNCTION, QueryIntent.CLASS]:
            # Extract symbol path
            entities = self.query_router.classify(question).entities
            if entities:
                from_entity = entities[0]
                to_entity = entities[1] if len(entities) > 1 else None
                if to_entity:
                    return self.flow_visualizer.visualize_symbol_path(from_entity, to_entity)
        
        return None
    
    def get_repository_summary(self, repository_id: str) -> Optional[Dict[str, Any]]:
        """Get repository summary for quick display."""
        if not self.repository_brain:
            if not self.load_intelligence(repository_id):
                return None
        
        return self.repository_brain.repository_summary.to_dict()
    
    def get_architecture_summary(self, repository_id: str) -> Optional[Dict[str, Any]]:
        """Get architecture summary."""
        if not self.repository_brain:
            if not self.load_intelligence(repository_id):
                return None
        
        return self.repository_brain.architecture_summary.to_dict()
    
    def get_api_summary(self, repository_id: str) -> Optional[Dict[str, Any]]:
        """Get API summary."""
        if not self.repository_brain:
            if not self.load_intelligence(repository_id):
                return None
        
        return self.repository_brain.api_summary.to_dict()
    
    def get_workflow_summary(self, repository_id: str) -> Optional[Dict[str, Any]]:
        """Get workflow summary."""
        if not self.workflows:
            if not self.load_intelligence(repository_id):
                return None
        
        return {
            "total_workflows": len(self.workflows),
            "workflow_types": self._extract_workflow_types(),
        }
    
    def _extract_workflow_types(self) -> Dict[str, int]:
        """Extract workflow type counts."""
        type_counts = {}
        for workflow in self.workflows:
            type_counts[workflow.workflow_type.value] = type_counts.get(workflow.workflow_type.value, 0) + 1
        return type_counts
    
    def get_statistics(self, repository_id: str) -> Dict[str, Any]:
        """Get comprehensive statistics for repository intelligence."""
        storage_stats = self.storage.get_storage_statistics(repository_id)
        
        stats = {
            "repository_id": repository_id,
            "storage": storage_stats,
        }
        
        if self.symbol_graph:
            stats["symbol_graph"] = self.symbol_graph.get_statistics()
        
        if self.repository_brain:
            stats["repository_brain"] = {
                "repository_summary": self.repository_brain.repository_summary.to_dict(),
                "architecture_summary": self.repository_brain.architecture_summary.to_dict(),
                "api_summary": self.repository_brain.api_summary.to_dict(),
                "database_summary": self.repository_brain.database_summary.to_dict(),
                "workflow_summary": self.repository_brain.workflow_summary.to_dict(),
            }
        
        if self.workflows:
            stats["workflows"] = {
                "total_workflows": len(self.workflows),
                "workflow_types": self._extract_workflow_types(),
            }
        
        return stats
    
    def delete_intelligence(self, repository_id: str) -> bool:
        """Delete all intelligence for a repository."""
        try:
            self.storage.delete_intelligence(repository_id)
            
            # Clear runtime components
            self.symbol_graph = None
            self.repository_brain = None
            self.workflows = []
            self.symbol_intelligence = None
            self.evidence_engine = None
            self.graph_rag = None
            self.followup_generator = None
            
            logger.info(f"Deleted intelligence for {repository_id}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to delete intelligence for {repository_id}: {e}")
            return False
