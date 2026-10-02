"""
Architectural Layer Classification Service

Classifies symbols into architectural layers using evidence from:
- Tree-sitter parsers (Spring, FastAPI, Django, Express, NestJS, Next.js annotations)
- Symbol Graph (CALLS, HANDLES, READS, WRITES edges)
- Existing parser evidence (API detection, framework detection)
- Graph relationships (CALLS chains, HANDLES edges)

Evidence hierarchy:
- VERIFIED: Framework annotations, explicit interfaces, ORM decorators, verified graph relationships
- INFERRED: Implementation of known interfaces, framework imports, graph relationships with verified nodes
- UNKNOWN: Naming/path only, insufficient evidence
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Any, Optional, List, Dict, Set
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.db.models.file import File
from app.db.models.repository import Repository
from app.services.graph_service import GraphService
from app.schemas.architectural_layer import (
    ArchitecturalLayer,
    ArchitecturalLayerEvidence,
    ArchitecturalClassification,
    ArchitecturalBasis,
    EvidenceStatus,
)
from app.schemas.repository_brain import EvidenceRef, EvidenceSourceType, EvidenceStatus

logger = logging.getLogger(__name__)


class ArchitecturalLayerService:
    """
    Classifies symbols into architectural layers with evidence-based provenance.
    
    Uses existing parser evidence, Symbol Graph relationships, and framework detection
    to classify symbols into architectural layers without duplicating AST parsing.
    """
    
    # Language detection by file extension
    LANGUAGE_EXTENSIONS = {
        'java': 'java',
        'py': 'python',
        'js': 'javascript',
        'jsx': 'javascript',
        'ts': 'typescript',
        'tsx': 'typescript',
    }

    # Strong evidence patterns per language/framework
    JAVA_SPRING_CONTROLLER_ANNOTATIONS = {
        "RestController", "Controller", "RestControllerAdvice"
    }
    JAVA_SPRING_SERVICE_ANNOTATIONS = {
        "Service", "Component"
    }
    JAVA_SPRING_REPOSITORY_ANNOTATIONS = {
        "Repository"
    }
    JAVA_JPA_ENTITY_ANNOTATIONS = {
        "Entity", "Table", "MappedSuperclass", "Embeddable"
    }
    JAVA_JPA_REPOSITORY_INTERFACES = {
        "JpaRepository", "CrudRepository", "PagingAndSortingRepository", "JpaSpecificationExecutor"
    }
    
    PYTHON_FASTAPI_HANDLER_DECORATORS = {
        "get", "post", "put", "delete", "patch", "head", "options", "api_route"
    }
    PYTHON_DJANGO_MODEL_BASES = {
        "Model", "models.Model"
    }
    PYTHON_SQLALCHEMY_MODEL_BASES = {
        "Base", "DeclarativeBase", "declarative_base"
    }
    
    JS_EXPRESS_METHODS = {
        "get", "post", "put", "delete", "patch", "head", "options", "use", "all"
    }
    JS_EXPRESS_OBJECTS = {
        "app", "router", "express"
    }
    
    NESTJS_CONTROLLER_DECORATORS = {
        "Controller"
    }
    NESTJS_SERVICE_DECORATORS = {
        "Injectable"
    }
    NESTJS_MODULE_DECORATORS = {
        "Module"
    }
    NESTJS_GUARD_DECORATORS = {
        "CanActivate"
    }
    NESTJS_INTERCEPTOR_DECORATORS = {
        "NestInterceptor"
    }
    NESTJS_PIPE_DECORATORS = {
        "PipeTransform"
    }
    NESTJS_FILTER_DECORATORS = {
        "ExceptionFilter"
    }
    
    NEXTJS_API_METHODS = {
        "GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"
    }

    def __init__(self, db: Session):
        self.db = db
        self.graph_service = GraphService(db)
    
    def classify_repository_layers(
        self,
        repository_id: str,
        include_unverified: bool = False,
        max_depth: int = 10,
    ) -> tuple[Any, int]:
        """
        Classify all symbols in a repository into architectural layers.
        
        Returns:
            tuple: (ArchitecturalLayerEvidence, build_time_ms)
        """
        start_time = time.monotonic()
        
        # Get all symbols for this repository
        symbols = self.db.scalars(
            select(Symbol).where(Symbol.repository_id == repository_id)
        ).all()
        
        if not symbols:
            logger.info(f"No symbols found for repository {repository_id}")
            return ArchitecturalLayerEvidence(), int((time.monotonic() - start_time) * 1000)
        
        # Build symbol lookup
        symbol_by_id = {s.id: s for s in symbols}
        
        # Get all edges for this repository
        edges = self.db.scalars(
            select(SymbolEdge).where(SymbolEdge.repository_id == repository_id)
        ).all()
        
        # Build adjacency lists from verified edges
        calls_from = defaultdict(list)  # source_id -> [(target_id, edge)]
        calls_to = defaultdict(list)    # target_id -> [(source_id, edge)]
        handles_to = defaultdict(list)   # target_id -> [edge]  (HANDLES edges point TO handlers)
        reads_writes_from = defaultdict(list)  # source_id -> [edge]
        
        for edge in edges:
            if not edge.verified:
                continue
            if edge.edge_type == "CALLS":
                calls_from[edge.source_symbol_id].append((edge.target_symbol_id, edge))
                calls_to[edge.target_symbol_id].append((edge.source_symbol_id, edge))
            elif edge.edge_type == "HANDLES":
                handles_to[edge.target_symbol_id].append(edge)
            elif edge.edge_type in ("READS", "WRITES", "ACCESSES"):
                reads_writes_from[edge.source_symbol_id].append(edge)
        
        # Classify symbols in three passes
        evidence = ArchitecturalLayerEvidence()
        
        # Pass 1: VERIFIED from parser-created edges (HANDLES -> HANDLER)
        self._classify_verified_from_edges(
            symbol_by_id, handles_to, evidence
        )
        
        # Pass 2: INFERRED from graph relationships with VERIFIED nodes
        self._classify_inferred_from_graph(
            symbol_by_id, calls_from, calls_to, reads_writes_from, evidence
        )
        
        # Pass 3: UNKNOWN from naming/path (only if no other evidence)
        self._classify_unknown_from_naming(symbol_by_id, evidence)
        
        elapsed_ms = int((time.monotonic() - start_time) * 1000)
        logger.info(
            f"Classified {len(evidence.classifications)} symbols for repository {repository_id}: "
            f"{evidence.verified_count} verified, {evidence.inferred_count} inferred, "
            f"{evidence.unknown_count} unknown in {elapsed_ms}ms"
        )
        
        return evidence, elapsed_ms
    
    def _get_symbol_language(self, symbol: Symbol) -> Optional[str]:
        """Detect language from symbol's file extension."""
        file = self.db.get(File, symbol.file_id) if symbol.file_id else None
        if not file:
            return None
        ext = file.path.split('.')[-1].lower()
        return self.LANGUAGE_EXTENSIONS.get(ext)
    
    def _classify_verified_from_edges(
        self,
        symbol_by_id: Dict[str, Symbol],
        handles_to: Dict[str, List[SymbolEdge]],
        evidence: ArchitecturalLayerEvidence,
    ):
        """Classify VERIFIED layers from parser-created edges."""
        
        # HANDLES edges -> HANDLER (target of HANDLES edge)
        for target_id, edges in handles_to.items():
            if target_id not in symbol_by_id:
                continue
            symbol = symbol_by_id[target_id]
            for edge in edges:
                if edge.verified and edge.edge_type == "HANDLES":
                    classification = self._make_classification(
                        symbol=symbol,
                        layer=ArchitecturalLayer.HANDLER,
                        provenance=EvidenceStatus.VERIFIED,
                        confidence=95,
                        basis=ArchitecturalBasis.EXPRESS_ROUTE_HANDLER,
                        evidence_desc=f"HANDLES edge from route (source: {edge.source_symbol_id})",
                    )
                    evidence.add_classification(classification)
                    break  # Only classify once
    
    def _classify_inferred_from_graph(
        self,
        symbol_by_id: Dict[str, Symbol],
        calls_from: Dict[str, List[tuple]],
        calls_to: Dict[str, List[tuple]],
        reads_writes_from: Dict[str, List[SymbolEdge]],
        evidence: ArchitecturalLayerEvidence,
    ):
        """Classify INFERRED layers from graph relationships with VERIFIED nodes."""
        
        # First, identify which symbols are already VERIFIED
        verified_handlers = {c.symbol_id for c in evidence.classifications 
                           if c.provenance == EvidenceStatus.VERIFIED and c.layer == ArchitecturalLayer.HANDLER}
        verified_controllers = {c.symbol_id for c in evidence.classifications 
                               if c.provenance == EvidenceStatus.VERIFIED and c.layer == ArchitecturalLayer.CONTROLLER}
        verified_services = {c.symbol_id for c in evidence.classifications 
                            if c.provenance == EvidenceStatus.VERIFIED and c.layer == ArchitecturalLayer.SERVICE}
        verified_repositories = {c.symbol_id for c in evidence.classifications 
                                if c.provenance == EvidenceStatus.VERIFIED and c.layer == ArchitecturalLayer.REPOSITORY}
        verified_entities = {c.symbol_id for c in evidence.classifications 
                            if c.provenance == EvidenceStatus.VERIFIED and c.layer == ArchitecturalLayer.MODEL_ENTITY}
        
        # Infer SERVICE: called by VERIFIED handler/controller, or calls VERIFIED repository
        # Iterate over symbols that are CALLED (in calls_to) to find those called by verified handlers
        for symbol_id, callers in calls_to.items():
            if symbol_id not in symbol_by_id:
                continue
            symbol = symbol_by_id[symbol_id]
            # Skip if already classified
            if any(c.symbol_id == symbol.id for c in evidence.classifications):
                continue
            
            # Called by VERIFIED handler/controller -> SERVICE (INFERRED)
            for caller_id, _ in callers:
                if caller_id in verified_handlers or caller_id in verified_controllers:
                    classification = self._make_classification(
                        symbol=symbol,
                        layer=ArchitecturalLayer.SERVICE,
                        provenance=EvidenceStatus.INFERRED,
                        confidence=70,
                        basis=ArchitecturalBasis.CALLED_BY_VERIFIED_CONTROLLER,
                        evidence_desc=f"Called by verified handler/controller",
                    )
                    evidence.add_classification(classification)
                    break
            
            # Calls VERIFIED repository -> SERVICE (INFERRED)
            if not any(c.symbol_id == symbol.id for c in evidence.classifications):
                for target_id, _ in calls_from.get(symbol.id, []):
                    if target_id in verified_repositories:
                        classification = self._make_classification(
                            symbol=symbol,
                            layer=ArchitecturalLayer.SERVICE,
                            provenance=EvidenceStatus.INFERRED,
                            confidence=70,
                            basis=ArchitecturalBasis.CALLS_VERIFIED_REPOSITORY,
                            evidence_desc=f"Calls verified repository",
                        )
                        evidence.add_classification(classification)
                        break
        
        # Infer REPOSITORY: called by VERIFIED service
        for symbol_id, callers in calls_to.items():
            if symbol_id not in symbol_by_id:
                continue
            if any(c.symbol_id == symbol_id for c in evidence.classifications):
                continue
            for caller_id, _ in callers:
                if caller_id in verified_services:
                    symbol = symbol_by_id[symbol_id]
                    classification = self._make_classification(
                        symbol=symbol,
                        layer=ArchitecturalLayer.REPOSITORY,
                        provenance=EvidenceStatus.INFERRED,
                        confidence=70,
                        basis=ArchitecturalBasis.CALLED_BY_VERIFIED_SERVICE,
                        evidence_desc=f"Called by verified service",
                    )
                    evidence.add_classification(classification)
                    break
        
        # Infer MODEL_ENTITY: READ/WRITTEN by VERIFIED repository
        for symbol_id, edges in reads_writes_from.items():
            if symbol_id not in symbol_by_id:
                continue
            if any(c.symbol_id == symbol_id for c in evidence.classifications):
                continue
            if any(c.symbol_id == symbol_id for c in evidence.classifications if c.provenance == EvidenceStatus.VERIFIED):
                continue
            # Check if source is a verified repository
            # The source of READS/WRITES edges is the repository, target is the entity
            for edge in edges:
                if edge.source_symbol_id in verified_repositories:
                    symbol = symbol_by_id[symbol_id]
                    classification = self._make_classification(
                        symbol=symbol,
                        layer=ArchitecturalLayer.MODEL_ENTITY,
                        provenance=EvidenceStatus.INFERRED,
                        confidence=70,
                        basis=ArchitecturalBasis.READS_WRITES_VERIFIED_ENTITY,
                        evidence_desc=f"READ/WRITTEN by verified repository",
                    )
                    evidence.add_classification(classification)
                    break
            
        
    
    def _classify_unknown_from_naming(
        self,
        symbol_by_id: Dict[str, Symbol],
        evidence: ArchitecturalLayerEvidence,
    ):
        """Classify UNKNOWN layers from naming/path only (no other evidence)."""
        
        for symbol in symbol_by_id.values():
            # Skip if already classified
            if any(c.symbol_id == symbol.id for c in evidence.classifications):
                continue
            
            file = self.db.get(File, symbol.file_id) if symbol.file_id else None
            if not file:
                continue
            
            path_lower = file.path.lower()
            name_lower = symbol.name.lower()
            
            # Check for CONTROLLER/HANDLER patterns
            if any(kw in path_lower for kw in ["controller", "handler", "route", "endpoint", "api"]):
                if "controller" in name_lower or "handler" in name_lower or "controller" in path_lower or "handler" in path_lower:
                    classification = self._make_classification(
                        symbol=symbol,
                        layer=ArchitecturalLayer.CONTROLLER,
                        provenance=EvidenceStatus.UNKNOWN,
                        confidence=10,
                        basis=ArchitecturalBasis.CLASS_NAME,
                        evidence_desc=f"Naming pattern: {symbol.name}",
                    )
                    evidence.add_classification(classification)
                    continue
            
            # SERVICE patterns - more permissive for UNKNOWN
            if any(kw in path_lower for kw in ["service", "services", "usecase", "use_case", "manager", "business"]):
                if any(name_lower.startswith(p) for p in ["create_", "get_", "update_", "delete_", "list_", "find_", "fetch_", "process_", "handle_"]) or "service" in name_lower or "manager" in name_lower:
                    classification = self._make_classification(
                        symbol=symbol,
                        layer=ArchitecturalLayer.SERVICE,
                        provenance=EvidenceStatus.UNKNOWN,
                        confidence=10,
                        basis=ArchitecturalBasis.CLASS_NAME,
                        evidence_desc=f"Naming pattern: {symbol.name}",
                    )
                    evidence.add_classification(classification)
                    continue
            
            # REPOSITORY patterns
            if any(kw in path_lower for kw in ["repository", "repo", "dao", "store", "crud", "db", "database", "query"]):
                if any(name_lower.startswith(p) for p in ["save_", "find_", "get_by_", "query_", "delete_", "insert_", "update_"]) or "repository" in name_lower or "repo" in name_lower or "dao" in name_lower:
                    classification = self._make_classification(
                        symbol=symbol,
                        layer=ArchitecturalLayer.REPOSITORY,
                        provenance=EvidenceStatus.UNKNOWN,
                        confidence=10,
                        basis=ArchitecturalBasis.CLASS_NAME,
                        evidence_desc=f"Naming pattern: {symbol.name}",
                    )
                    evidence.add_classification(classification)
                    continue
            
            # MODEL/ENTITY patterns
            if any(kw in path_lower for kw in ["model", "models", "entity", "entities", "schema", "schemas", "orm", "dto"]):
                if symbol.symbol_type == "class":
                    classification = self._make_classification(
                        symbol=symbol,
                        layer=ArchitecturalLayer.MODEL_ENTITY,
                        provenance=EvidenceStatus.UNKNOWN,
                        confidence=10,
                        basis=ArchitecturalBasis.CLASS_NAME,
                        evidence_desc=f"Naming pattern: {symbol.name}",
                    )
                    evidence.add_classification(classification)
                    continue
    
    def _make_classification(
        self,
        symbol: Symbol,
        layer: ArchitecturalLayer,
        provenance: EvidenceStatus,
        confidence: int,
        basis: ArchitecturalBasis,
        evidence_desc: str,
    ) -> ArchitecturalClassification:
        """Create an ArchitecturalClassification with proper evidence."""
        
        file = self.db.get(File, symbol.file_id) if symbol.file_id else None
        
        evidence = EvidenceRef(
            source_type=EvidenceSourceType.AST if provenance == EvidenceStatus.VERIFIED else EvidenceSourceType.GRAPH,
            file=file.path if file else None,
            line=symbol.start_line,
            line_end=symbol.end_line,
            symbol=symbol.name,
            basis=basis.value,
            details=evidence_desc,
        )
        
        file_obj = self.db.get(File, symbol.file_id) if symbol.file_id else None
        
        return ArchitecturalClassification(
            symbol_id=symbol.id,
            symbol_name=symbol.name,
            layer=layer,
            provenance=provenance,
            confidence=confidence,
            evidence=[evidence],
            source_file=file_obj.path if file_obj else None,
            line=symbol.start_line,
            end_line=symbol.end_line,
            basis=basis,
            language=self._detect_language(file_obj.path) if file_obj else None,
        )
    
    def _detect_language(self, file_path: str) -> Optional[str]:
        """Detect language from file extension."""
        if not file_path:
            return None
        ext = file_path.split('.')[-1].lower()
        return self.LANGUAGE_EXTENSIONS.get(ext)


def build_architectural_layer_evidence(
    db: Session,
    repository_id: str,
    include_unverified: bool = False,
    max_depth: int = 10,
) -> tuple[Any, int]:
    """Build architectural layer evidence for a repository."""
    service = ArchitecturalLayerService(db)
    return service.classify_repository_layers(repository_id, include_unverified, max_depth)