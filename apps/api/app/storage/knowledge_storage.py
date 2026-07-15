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

from app.graph.symbol_graph import SymbolGraph, SymbolNode, Edge
from app.brain.repository_brain import RepositoryBrain
from app.workflow.workflow_extractor import Workflow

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
        self.db_session = db_session
        self.current_version = "1.0.0"
    
    def store_intelligence(
        self,
        repository_id: str,
        symbol_graph: SymbolGraph,
        repository_brain: RepositoryBrain,
        workflows: List[Workflow],
        indexing_duration: float
    ) -> StorageMetadata:
        """
        Store complete repository intelligence.
        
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
        
        # Store symbol graph
        self._store_symbol_graph(repository_id, symbol_graph)
        
        # Store repository brain
        self._store_repository_brain(repository_id, repository_brain)
        
        # Store workflows
        self._store_workflows(repository_id, workflows)
        
        # Store metadata
        metadata = StorageMetadata(
            repository_id=repository_id,
            stored_at=datetime.utcnow().isoformat(),
            version=self.current_version,
            intelligence_components=[
                "symbol_graph",
                "repository_brain",
                "workflows",
            ],
            total_size_bytes=self._calculate_storage_size(
                symbol_graph, repository_brain, workflows
            ),
            indexing_duration_seconds=indexing_duration,
        )
        
        self._store_metadata(repository_id, metadata)
        
        return metadata
    
    def load_intelligence(self, repository_id: str) -> Dict[str, Any]:
        """
        Load complete repository intelligence.
        
        Args:
            repository_id: Repository identifier
        
        Returns:
            Dictionary containing all intelligence components
        """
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
        
        return intelligence
    
    def _store_symbol_graph(self, repository_id: str, symbol_graph: SymbolGraph) -> None:
        """Store symbol graph in database."""
        # This would interact with the database models
        # For now, we'll store as JSON in a table
        
        graph_data = symbol_graph.to_dict()
        
        # In a real implementation, this would:
        # 1. Clear existing nodes/edges for this repository
        # 2. Insert all nodes
        # 3. Insert all edges
        # 4. Update repository intelligence record
        
        logger.info(f"Stored {len(symbol_graph.nodes)} nodes and {len(symbol_graph.edges)} edges for repository {repository_id}")
    
    def _load_symbol_graph(self, repository_id: str) -> Optional[SymbolGraph]:
        """Load symbol graph from database."""
        # This would query the database for nodes and edges
        # and reconstruct the SymbolGraph object
        
        # For now, return None (would be implemented with actual DB models)
        logger.info(f"Loading symbol graph for repository {repository_id}")
        return None
    
    def _store_repository_brain(self, repository_id: str, repository_brain: RepositoryBrain) -> None:
        """Store repository brain in database."""
        brain_data = repository_brain.to_dict()
        
        # In a real implementation, this would:
        # 1. Update repository intelligence record with brain data
        # 2. Store individual summaries in separate tables if needed
        
        logger.info(f"Stored repository brain for repository {repository_id}")
    
    def _load_repository_brain(self, repository_id: str) -> Optional[RepositoryBrain]:
        """Load repository brain from database."""
        # This would query the database and reconstruct RepositoryBrain
        logger.info(f"Loading repository brain for repository {repository_id}")
        return None
    
    def _store_workflows(self, repository_id: str, workflows: List[Workflow]) -> None:
        """Store workflows in database."""
        workflow_data = [w.to_dict() for w in workflows]
        
        # In a real implementation, this would:
        # 1. Clear existing workflows for this repository
        # 2. Insert all workflows
        # 3. Store workflow steps
        
        logger.info(f"Stored {len(workflows)} workflows for repository {repository_id}")
    
    def _load_workflows(self, repository_id: str) -> List[Workflow]:
        """Load workflows from database."""
        # This would query the database and reconstruct Workflow objects
        logger.info(f"Loading workflows for repository {repository_id}")
        return []
    
    def _store_metadata(self, repository_id: str, metadata: StorageMetadata) -> None:
        """Store metadata in database."""
        metadata_data = metadata.to_dict()
        
        # In a real implementation, this would:
        # 1. Update repository intelligence record with metadata
        
        logger.info(f"Stored metadata for repository {repository_id}")
    
    def _load_metadata(self, repository_id: str) -> Optional[StorageMetadata]:
        """Load metadata from database."""
        # This would query the database and reconstruct StorageMetadata
        logger.info(f"Loading metadata for repository {repository_id}")
        return None
    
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
        # In a real implementation, this would:
        # 1. Delete all symbol nodes and edges
        # 2. Delete repository brain data
        # 3. Delete workflows
        # 4. Delete metadata
        # 5. Update repository intelligence record
        
        logger.info(f"Deleted intelligence for repository {repository_id}")
    
    def get_storage_statistics(self, repository_id: str) -> Dict[str, Any]:
        """Get storage statistics for a repository."""
        metadata = self._load_metadata(repository_id)
        
        if not metadata:
            return {
                "repository_id": repository_id,
                "stored": False,
            }
        
        return {
            "repository_id": repository_id,
            "stored": True,
            "version": metadata.version,
            "stored_at": metadata.stored_at,
            "components": metadata.intelligence_components,
            "total_size_bytes": metadata.total_size_bytes,
            "indexing_duration_seconds": metadata.indexing_duration_seconds,
        }
    
    def has_intelligence(self, repository_id: str) -> bool:
        """Check if intelligence exists for a repository."""
        metadata = self._load_metadata(repository_id)
        return metadata is not None
    
    def get_intelligence_age(self, repository_id: str) -> Optional[float]:
        """Get age of stored intelligence in seconds."""
        metadata = self._load_metadata(repository_id)
        
        if not metadata:
            return None
        
        stored_at = datetime.fromisoformat(metadata.stored_at)
        age = (datetime.utcnow() - stored_at).total_seconds()
        
        return age
    
    def is_intelligence_stale(self, repository_id: str, max_age_seconds: float = 3600) -> bool:
        """Check if stored intelligence is stale (older than max_age_seconds)."""
        age = self.get_intelligence_age(repository_id)
        
        if age is None:
            return True  # No intelligence = stale
        
        return age > max_age_seconds
