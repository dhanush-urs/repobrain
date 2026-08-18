"""
knowledge_storage.py — Persistent Knowledge storage layer.

Everything generated during indexing must be stored:
- Repository Brain
- Symbol Graph
- Workflow Graph
- API Graph
- Architecture
- Technology
- Domains
- Database

No regeneration on every Ask Repo request.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any
from datetime import datetime
import json

from sqlalchemy.orm import Session
from sqlalchemy import and_

from app.graph.symbol_graph import SymbolGraph, SymbolNode, Edge, SymbolType, Visibility, EdgeType
from app.brain.repository_brain import RepositoryBrain
from app.workflow.workflow_extractor import Workflow, WorkflowStep, WorkflowType
from app.db.models.intelligence_symbol_node import IntelligenceSymbolNode
from app.db.models.intelligence_symbol_edge import IntelligenceSymbolEdge
from app.db.models.intelligence_workflow import IntelligenceWorkflow
from app.db.models.intelligence_workflow_step import IntelligenceWorkflowStep
from app.db.models.intelligence_brain_summary import IntelligenceBrainSummary
from app.db.models.intelligence_version import IntelligenceVersion

logger = __import__("logging").getLogger(__name__)


@dataclass
class StorageMetadata:
    """Metadata for stored knowledge."""
    repository_id: str
    stored_at: str
    version: str
    intelligence_components: List[str]
    total_size_bytes: int
    indexing_duration_seconds: float
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "stored_at": self.stored_at,
            "version": self.version,
            "intelligence_components": self.intelligence_components,
            "total_size_bytes": self.total_size_bytes,
            "indexing_duration_seconds": self.indexing_duration_seconds,
        }


class KnowledgeStorage:
    """
    Persistent storage layer for repository intelligence.
    
    Stores:
    - Symbol Graph (nodes and edges)
    - Repository Brain (all summaries)
    - Workflows (execution paths)
    - Metadata (versioning, timestamps)
    
    All intelligence is generated once during indexing and retrieved
    many times during queries.
    """
    
    def __init__(self, db_session):
        self.db_session: Session = db_session
        self.current_version = "1.0.0"
        self._cache: Dict[str, Dict[str, Any]] = {}  # Simple in-memory cache for now
    
    def store_intelligence(
        self,
        repository_id: str,
        symbol_graph: SymbolGraph,
        repository_brain: RepositoryBrain,
        workflows: List[Workflow],
        indexing_duration: float
    ) -> StorageMetadata:
        """
        Store complete repository intelligence in a single transaction.
        
        Args:
            repository_id: Repository identifier
            symbol_graph: Complete symbol graph
            repository_brain: Repository brain with all summaries
            workflows: Extracted workflows
            indexing_duration: Time taken to generate intelligence
        
        Returns:
            Storage metadata
        """
        start_time = datetime.utcnow()
        
        try:
            # Get next version number
            next_version = self._get_next_version(repository_id)
            
            # Begin transaction
            # Store symbol graph
            self._store_symbol_graph(repository_id, symbol_graph, next_version)
            
            # Store repository brain
            self._store_repository_brain(repository_id, repository_brain, next_version)
            
            # Store workflows
            self._store_workflows(repository_id, workflows, next_version)
            
            # Store version record
            self._store_version_record(
                repository_id,
                next_version,
                indexing_duration,
                symbol_graph,
                repository_brain,
                workflows
            )
            
            # Commit transaction
            self.db_session.commit()
            
            # Invalidate cache
            self._invalidate_cache(repository_id)
            
            # Calculate storage size
            total_size = self._calculate_storage_size(
                symbol_graph, repository_brain, workflows
            )
            
            # Create metadata
            metadata = StorageMetadata(
                repository_id=repository_id,
                stored_at=datetime.utcnow().isoformat(),
                version=str(next_version),
                intelligence_components=[
                    "symbol_graph",
                    "repository_brain",
                    "workflows",
                ],
                total_size_bytes=total_size,
                indexing_duration_seconds=indexing_duration,
            )
            
            logger.info(f"Successfully stored intelligence for {repository_id} in version {next_version}")
            return metadata
            
        except Exception as e:
            # Rollback on error
            self.db_session.rollback()
            logger.error(f"Failed to store intelligence for {repository_id}: {e}")
            raise
    
    def _load_metadata(self, repository_id: str):
        from app.db.models.intelligence_version import IntelligenceVersion
        version_record = self.db_session.query(IntelligenceVersion).filter(
            IntelligenceVersion.repository_id == repository_id,
            IntelligenceVersion.is_active == 1
        ).first()
        if not version_record:
            return None
        return StorageMetadata(
            repository_id=repository_id,
            stored_at=version_record.created_at.isoformat() if version_record.created_at else "",
            version=str(version_record.version_number),
            intelligence_components=version_record.components_stored.split(","),
            total_size_bytes=version_record.total_size_bytes,
            indexing_duration_seconds=version_record.indexing_duration_seconds,
        )

    def load_intelligence(self, repository_id: str):
        intelligence = {
            "repository_id": repository_id,
            "symbol_graph": None,
            "repository_brain": None,
            "workflows": [],
            "metadata": None,
        }
        
        # Load metadata
        metadata = self._load_metadata(repository_id)
        if metadata:
            intelligence["metadata"] = metadata.to_dict()
        
        # Load symbol graph
        symbol_graph = self._load_symbol_graph(repository_id)
        if symbol_graph:
            intelligence["symbol_graph"] = symbol_graph
        
        # Load repository brain
        repository_brain = self._load_repository_brain(repository_id)
        if repository_brain:
            intelligence["repository_brain"] = repository_brain
        
        # Load workflows
        workflows = self._load_workflows(repository_id)
        if workflows:
            intelligence["workflows"] = workflows
        
        self._cache[f"intelligence:{repository_id}"] = intelligence
        return intelligence
    
    def _store_symbol_graph(
        self,
        repository_id: str,
        symbol_graph: SymbolGraph,
        version: int
    ) -> None:
        """Store symbol graph nodes and edges in database."""
        # Store nodes
        for node in symbol_graph.nodes.values():
            db_node = IntelligenceSymbolNode(
                repository_id=repository_id,
                node_id=node.id,
                name=node.name,
                qualified_name=node.qualified_name,
                type=node.type.value,
                language=node.language,
                file_path=node.file_path,
                line_start=node.line_start,
                line_end=node.line_end,
                signature=node.signature,
                documentation=node.documentation,
                visibility=node.visibility.value,
                annotations=json.dumps(node.annotations) if node.annotations else None,
                framework=node.framework,
                extra_data=json.dumps(node.metadata) if node.metadata else None,
                intelligence_version=version,
            )
            self.db_session.add(db_node)
        
        # Store edges
        for edge in symbol_graph.edges:
            db_edge = IntelligenceSymbolEdge(
                repository_id=repository_id,
                source_id=edge.source_id,
                target_id=edge.target_id,
                edge_type=edge.edge_type.value,
                extra_data=json.dumps(edge.metadata) if edge.metadata else None,
                confidence=edge.confidence,
                intelligence_version=version,
            )
            self.db_session.add(db_edge)
        
        logger.info(f"Stored {len(symbol_graph.nodes)} nodes and {len(symbol_graph.edges)} edges for repository {repository_id}")
    
    def _load_symbol_graph(
        self,
        repository_id: str,
        version: Optional[int] = None
    ) -> Optional[SymbolGraph]:
        """Load symbol graph from database."""
        # Get active version if not specified
        if version is None:
            version = self._get_active_version(repository_id)
            if version is None:
                return None
        
        # Query nodes
        nodes_query = self.db_session.query(IntelligenceSymbolNode).filter(
            and_(
                IntelligenceSymbolNode.repository_id == repository_id,
                IntelligenceSymbolNode.intelligence_version == version
            )
        )
        
        # Query edges
        edges_query = self.db_session.query(IntelligenceSymbolEdge).filter(
            and_(
                IntelligenceSymbolEdge.repository_id == repository_id,
                IntelligenceSymbolEdge.intelligence_version == version
            )
        )
        
        # Build graph
        graph = SymbolGraph(repository_id)
        
        for db_node in nodes_query.all():
            node = SymbolNode(
                id=db_node.node_id,
                repository_id=db_node.repository_id,
                name=db_node.name,
                qualified_name=db_node.qualified_name,
                type=SymbolType(db_node.type),
                language=db_node.language,
                file_path=db_node.file_path,
                line_start=db_node.line_start,
                line_end=db_node.line_end,
                signature=db_node.signature,
                documentation=db_node.documentation,
                visibility=Visibility(db_node.visibility),
                annotations=json.loads(db_node.annotations) if db_node.annotations else [],
                framework=db_node.framework,
                metadata=json.loads(db_node.extra_data) if db_node.extra_data else {},
            )
            graph.add_node(node)
        
        for db_edge in edges_query.all():
            edge = Edge(
                repository_id=db_edge.repository_id,
                source_id=db_edge.source_id,
                target_id=db_edge.target_id,
                edge_type=EdgeType(db_edge.edge_type),
                metadata=json.loads(db_edge.extra_data) if db_edge.extra_data else {},
                confidence=db_edge.confidence,
            )
            graph.add_edge(edge)
        
        logger.info(f"Loaded {len(graph.nodes)} nodes and {len(graph.edges)} edges for repository {repository_id}")
        return graph
    
    def _store_repository_brain(
        self,
        repository_id: str,
        repository_brain: RepositoryBrain,
        version: int
    ) -> None:
        """Store repository brain summaries in database."""
        # Store each summary separately
        summaries = [
            ("repository", repository_brain.repository_summary),
            ("architecture", repository_brain.architecture_summary),
            ("api", repository_brain.api_summary),
            ("database", repository_brain.database_summary),
            ("workflow", repository_brain.workflow_summary),
            ("domain", repository_brain.domain_summary),
            ("security", repository_brain.security_summary),
            ("deployment", repository_brain.deployment_summary),
        ]
        
        for summary_type, summary in summaries:
            db_summary = IntelligenceBrainSummary(
                repository_id=repository_id,
                summary_type=summary_type,
                summary_data=json.dumps(summary.to_dict()),
                confidence=summary.confidence,
                evidence=json.dumps(summary.evidence) if summary.evidence else None,
                intelligence_version=version,
            )
            self.db_session.add(db_summary)
        
        logger.info(f"Stored 8 repository brain summaries for repository {repository_id}")
    
    def _load_repository_brain(
        self,
        repository_id: str,
        version: Optional[int] = None
    ) -> Optional[RepositoryBrain]:
        """Load repository brain from database."""
        from app.brain.repository_brain import (
            RepositorySummary, ArchitectureSummary, APISummary, DatabaseSummary,
            WorkflowSummary, DomainSummary, SecuritySummary, DeploymentSummary
        )
        
        # Get active version if not specified
        if version is None:
            version = self._get_active_version(repository_id)
            if version is None:
                return None
        
        # Query summaries
        summaries_query = self.db_session.query(IntelligenceBrainSummary).filter(
            and_(
                IntelligenceBrainSummary.repository_id == repository_id,
                IntelligenceBrainSummary.intelligence_version == version
            )
        )
        
        summaries_map = {}
        for db_summary in summaries_query.all():
            summaries_map[db_summary.summary_type] = json.loads(db_summary.summary_data)
        
        # Reconstruct summaries
        summary_classes = {
            "repository": RepositorySummary,
            "architecture": ArchitectureSummary,
            "api": APISummary,
            "database": DatabaseSummary,
            "workflow": WorkflowSummary,
            "domain": DomainSummary,
            "security": SecuritySummary,
            "deployment": DeploymentSummary,
        }
        
        reconstructed_summaries = {}
        for summary_type, summary_class in summary_classes.items():
            if summary_type in summaries_map:
                reconstructed_summaries[summary_type] = summary_class(**summaries_map[summary_type])
        
        if len(reconstructed_summaries) < 8:
            logger.warning(f"Only loaded {len(reconstructed_summaries)}/8 summaries for repository {repository_id}")
            return None
        
        brain = RepositoryBrain(
            repository_id=repository_id,
            repository_summary=reconstructed_summaries["repository"],
            architecture_summary=reconstructed_summaries["architecture"],
            api_summary=reconstructed_summaries["api"],
            database_summary=reconstructed_summaries["database"],
            workflow_summary=reconstructed_summaries["workflow"],
            domain_summary=reconstructed_summaries["domain"],
            security_summary=reconstructed_summaries["security"],
            deployment_summary=reconstructed_summaries["deployment"],
            generated_at=datetime.utcnow().isoformat(),
        )
        
        logger.info(f"Loaded repository brain for repository {repository_id}")
        return brain
    
    def _store_workflows(
        self,
        repository_id: str,
        workflows: List[Workflow],
        version: int
    ) -> None:
        """Store workflows and their steps in database."""
        for workflow in workflows:
            # Store workflow
            db_workflow = IntelligenceWorkflow(
                repository_id=repository_id,
                workflow_id=workflow.id,
                name=workflow.name,
                workflow_type=workflow.workflow_type.value,
                description=workflow.description,
                entry_point=workflow.entry_point,
                exit_points=json.dumps(workflow.exit_points) if workflow.exit_points else None,
                confidence=workflow.confidence,
                evidence=json.dumps(workflow.evidence) if workflow.evidence else None,
                extra_data=json.dumps(workflow.metadata) if workflow.metadata else None,
                intelligence_version=version,
            )
            self.db_session.add(db_workflow)
            self.db_session.flush()
            
            # Store steps
            for step_order, step in enumerate(workflow.steps):
                db_step = IntelligenceWorkflowStep(
                    repository_id=repository_id,
                    workflow_id=db_workflow.id,
                    symbol_id=step.symbol_id,
                    symbol_name=step.symbol_name,
                    symbol_type=step.symbol_type.value,
                    file_path=step.file_path,
                    line_number=step.line_number,
                    step_type=step.step_type,
                    step_order=step_order,
                    extra_data=json.dumps(step.metadata) if step.metadata else None,
                    intelligence_version=version,
                )
                self.db_session.add(db_step)
        
        logger.info(f"Stored {len(workflows)} workflows for repository {repository_id}")
    
    def _load_workflows(
        self,
        repository_id: str,
        version: Optional[int] = None
    ) -> List[Workflow]:
        """Load workflows from database."""
        # Get active version if not specified
        if version is None:
            version = self._get_active_version(repository_id)
            if version is None:
                return []
        
        # Query workflows
        workflows_query = self.db_session.query(IntelligenceWorkflow).filter(
            and_(
                IntelligenceWorkflow.repository_id == repository_id,
                IntelligenceWorkflow.intelligence_version == version
            )
        )
        
        workflows = []
        for db_workflow in workflows_query.all():
            # Query steps for this workflow
            steps_query = self.db_session.query(IntelligenceWorkflowStep).filter(
                IntelligenceWorkflowStep.workflow_id == db_workflow.id
            ).order_by(IntelligenceWorkflowStep.step_order)
            
            steps = []
            for db_step in steps_query.all():
                step = WorkflowStep(
                    symbol_id=db_step.symbol_id,
                    symbol_name=db_step.symbol_name,
                    symbol_type=SymbolType(db_step.symbol_type),
                    file_path=db_step.file_path,
                    line_number=db_step.line_number,
                    step_type=db_step.step_type,
                    metadata=json.loads(db_step.extra_data) if db_step.extra_data else {},
                )
                steps.append(step)
            
            workflow = Workflow(
                id=db_workflow.workflow_id,
                repository_id=db_workflow.repository_id,
                name=db_workflow.name,
                workflow_type=WorkflowType(db_workflow.workflow_type),
                description=db_workflow.description,
                steps=steps,
                entry_point=db_workflow.entry_point,
                exit_points=json.loads(db_workflow.exit_points) if db_workflow.exit_points else [],
                confidence=db_workflow.confidence,
                evidence=json.loads(db_workflow.evidence) if db_workflow.evidence else [],
                metadata=json.loads(db_workflow.extra_data) if db_workflow.extra_data else {},
            )
            workflows.append(workflow)
        
        logger.info(f"Loaded {len(workflows)} workflows for repository {repository_id}")
        return workflows
    
    def _store_version_record(
        self,
        repository_id: str,
        version: int,
        indexing_duration: float,
        symbol_graph: SymbolGraph,
        repository_brain: RepositoryBrain,
        workflows: List[Workflow]
    ) -> None:
        """Store version record in database."""
        # Deactivate previous versions
        self.db_session.query(IntelligenceVersion).filter(
            IntelligenceVersion.repository_id == repository_id
        ).update({"is_active": False})
        
        # Calculate total size
        total_size = self._calculate_storage_size(
            symbol_graph, repository_brain, workflows
        )
        
        # Create new version record
        version_record = IntelligenceVersion(
            repository_id=repository_id,
            version_number=version,
            is_active=True,
            indexing_duration_seconds=indexing_duration,
            total_size_bytes=total_size,
            components_stored="symbol_graph,repository_brain,workflows",
        )
        self.db_session.add(version_record)
        
        logger.info(f"Stored version record {version} for repository {repository_id}")
    
    def _get_active_version(self, repository_id: str) -> Optional[int]:
        """Get active intelligence version for repository."""
        version_record = self.db_session.query(IntelligenceVersion).filter(
            and_(
                IntelligenceVersion.repository_id == repository_id,
                IntelligenceVersion.is_active == 1
            )
        ).first()
        
        return version_record.version_number if version_record else None
    
    def _get_next_version(self, repository_id: str) -> int:
        """Get next version number for repository."""
        latest_version = self.db_session.query(IntelligenceVersion).filter(
            IntelligenceVersion.repository_id == repository_id
        ).order_by(IntelligenceVersion.version_number.desc()).first()
        
        if latest_version:
            return latest_version.version_number + 1
        return 1
    
    def _calculate_storage_size(
        self,
        symbol_graph: SymbolGraph,
        repository_brain: RepositoryBrain,
        workflows: List[Workflow]
    ) -> int:
        """Calculate total storage size in bytes."""
        size = 0
        
        # Symbol graph size
        graph_data = symbol_graph.to_dict()
        size += len(json.dumps(graph_data).encode('utf-8'))
        
        # Repository brain size
        brain_data = repository_brain.to_dict()
        size += len(json.dumps(brain_data).encode('utf-8'))
        
        # Workflows size
        for workflow in workflows:
            workflow_data = workflow.to_dict()
            size += len(json.dumps(workflow_data).encode('utf-8'))
        
        return size
    
    def update_intelligence(
        self,
        repository_id: str,
        component: str,
        data: Any
    ) -> None:
        """
        Update a specific intelligence component.
        
        Args:
            repository_id: Repository identifier
            component: Component to update (symbol_graph, repository_brain, workflows)
            data: New data for the component
        """
        if component == "symbol_graph":
            self._store_symbol_graph(repository_id, data)
        elif component == "repository_brain":
            self._store_repository_brain(repository_id, data)
        elif component == "workflows":
            self._store_workflows(repository_id, data)
        else:
            raise ValueError(f"Unknown component: {component}")
        
        # Update metadata timestamp
        # (Would load, update, and re-store metadata)
    
    def delete_intelligence(self, repository_id: str) -> None:
        """
        Delete all intelligence for a repository.
        
        Args:
            repository_id: Repository identifier
        """
        try:
            # Delete workflow steps (cascade will handle workflows)
            self.db_session.query(IntelligenceWorkflowStep).filter(
                IntelligenceWorkflowStep.repository_id == repository_id
            ).delete()
            
            # Delete workflows
            self.db_session.query(IntelligenceWorkflow).filter(
                IntelligenceWorkflow.repository_id == repository_id
            ).delete()
            
            # Delete brain summaries
            self.db_session.query(IntelligenceBrainSummary).filter(
                IntelligenceBrainSummary.repository_id == repository_id
            ).delete()
            
            # Delete symbol edges
            self.db_session.query(IntelligenceSymbolEdge).filter(
                IntelligenceSymbolEdge.repository_id == repository_id
            ).delete()
            
            # Delete symbol nodes
            self.db_session.query(IntelligenceSymbolNode).filter(
                IntelligenceSymbolNode.repository_id == repository_id
            ).delete()
            
            # Delete version records
            self.db_session.query(IntelligenceVersion).filter(
                IntelligenceVersion.repository_id == repository_id
            ).delete()
            
            # Commit
            self.db_session.commit()
            
            # Invalidate cache
            self._invalidate_cache(repository_id)
            
            logger.info(f"Deleted all intelligence for repository {repository_id}")
            
        except Exception as e:
            self.db_session.rollback()
            logger.error(f"Failed to delete intelligence for {repository_id}: {e}")
            raise
    
    def get_storage_statistics(self, repository_id: str) -> Dict[str, Any]:
        """Get storage statistics for a repository."""
        version_record = self.db_session.query(IntelligenceVersion).filter(
            and_(
                IntelligenceVersion.repository_id == repository_id,
                IntelligenceVersion.is_active == 1
            )
        ).first()
        
        if not version_record:
            return {
                "repository_id": repository_id,
                "stored": False,
            }
        
        # Count nodes, edges, workflows
        node_count = self.db_session.query(IntelligenceSymbolNode).filter(
                IntelligenceSymbolNode.repository_id == repository_id
            ).filter(
                IntelligenceSymbolNode.intelligence_version == version_record.version_number
            ).count()
        
        edge_count = self.db_session.query(IntelligenceSymbolEdge).filter(
                IntelligenceSymbolEdge.repository_id == repository_id
            ).filter(
                IntelligenceSymbolEdge.intelligence_version == version_record.version_number
            ).count()
        
        workflow_count = self.db_session.query(IntelligenceWorkflow).filter(
                IntelligenceWorkflow.repository_id == repository_id
            ).filter(
                IntelligenceWorkflow.intelligence_version == version_record.version_number
            ).count()
        
        return {
            "repository_id": repository_id,
            "stored": True,
            "version": str(version_record.version_number),
            "stored_at": version_record.created_at.isoformat(),
            "components": version_record.components_stored.split(","),
            "total_size_bytes": version_record.total_size_bytes,
            "indexing_duration_seconds": version_record.indexing_duration_seconds,
            "symbol_nodes": node_count,
            "symbol_edges": edge_count,
            "workflows": workflow_count,
        }
    
    def has_intelligence(self, repository_id: str) -> bool:
        """Check if intelligence exists for a repository."""
        version = self._get_active_version(repository_id)
        return version is not None
    
    def get_intelligence_age(self, repository_id: str) -> Optional[float]:
        """Get age of stored intelligence in seconds."""
        version_record = self.db_session.query(IntelligenceVersion).filter(
            and_(
                IntelligenceVersion.repository_id == repository_id,
                IntelligenceVersion.is_active == 1
            )
        ).first()
        
        if not version_record:
            return None
        
        age = (datetime.utcnow() - version_record.created_at).total_seconds()
        return age
    
    def _invalidate_cache(self, repository_id: str) -> None:
        """Invalidate cache for a repository."""
        cache_key = f"intelligence:{repository_id}"
        if cache_key in self._cache:
            del self._cache[cache_key]
            logger.info(f"Invalidated cache for {repository_id}")
    
    def is_intelligence_stale(self, repository_id: str, max_age_seconds: float = 3600) -> bool:
        """Check if stored intelligence is stale (older than max_age_seconds)."""
        age = self.get_intelligence_age(repository_id)
        
        if age is None:
            return True  # No intelligence = stale
        
        return age > max_age_seconds
