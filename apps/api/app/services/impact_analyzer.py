"""
Impact Analyzer Service

Performs impact analysis on the verified Symbol Graph using reverse traversal.
Computes execution, API, test, and other impact categories with full evidence paths.
"""
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.file import File
from app.db.models.repository import Repository
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.services.graph_service import GraphService
from app.services.impact_reverse_index import ImpactEdgeData, ImpactReverseIndex, impact_reverse_index_factory
from app.schemas.impact import (
    BlastRadius,
    ImpactCategory,
    ImpactEntity,
    ImpactPath,
    ImpactPathSegment,
    ImpactRelationship,
    ImpactRelationshipStatus,
    ImpactRelationshipType,
    ImpactResult,
    ImpactTarget,
)

logger = logging.getLogger(__name__)


@dataclass
class TraversalNode:
    """Node in BFS traversal."""
    symbol_id: str
    distance: int
    path: list[tuple[str, str, str]]  # (source_id, target_id, edge_type)


class ImpactAnalyzer:
    """
    Performs impact analysis on the verified Symbol Graph.
    
    Uses bounded BFS on the reverse call graph to compute impact.
    """
    
    # Maximum allowed depth (configurable per request, bounded by this)
    MAX_DEPTH = 25
    DEFAULT_DEPTH = 10
    
    def __init__(self, db: Session):
        self.db = db
        self.graph_service = GraphService(db)
        self.reverse_index: ImpactReverseIndex | None = None
        self.repository_id: str | None = None
        self._symbol_cache: dict[str, Symbol] = {}
    
    def analyze_impact(
        self,
        repository_id: str,
        target: Any,  # ImpactTarget
        max_depth: int = 10,
        include_inferred: bool = False,
    ) -> dict[str, Any]:
        """
        Main entry point for impact analysis.
        
        Args:
            repository_id: Repository to analyze
            target: ImpactTarget (type + identifier)
            max_depth: Maximum traversal depth (1-25)
            include_inferred: Whether to include STATIC_INFERRED relationships
            
        Returns:
            ImpactResult with categorized impacts
        """
        start_time = time.monotonic()
        
        # Validate depth
        max_depth = min(max(max_depth, 1), self.MAX_DEPTH)
        
        # Resolve target to symbol IDs
        target_symbol_ids = self._resolve_target(repository_id, target)
        
        if not target_symbol_ids:
            logger.warning(f"No symbols found for target: {target.identifier}")
            return self._empty_result(target, "No verified repository symbols were found.")
        
        # Initialize reverse index
        self.repository_id = repository_id
        self.reverse_index = impact_reverse_index_factory.get_index(self.db, repository_id)
        
        # Build result
        result = self._compute_impact(
            target=target,
            target_symbol_ids=target_symbol_ids,
            max_depth=max_depth,
            include_inferred=include_inferred,
        )
        
        # Add timing
        elapsed = (time.monotonic() - time.time()) * 1000
        logger.info(
            f"Impact analysis for {target.identifier} in repo {repository_id} "
            f"completed in {elapsed:.2f}ms"
        )
        
        return result
    
    def _resolve_target(self, repository_id: str, target: Any) -> list[str]:
        """Resolve target to symbol IDs."""
        if target.type == "symbol":
            # Search by qualified name or simple name
            symbols = self.db.scalars(
                select(Symbol).where(
                    Symbol.repository_id == repository_id,
                    (Symbol.qualified_name == target.identifier) | (Symbol.name == target.identifier)
                )
            ).all()
            return [s.id for s in symbols]
        
        elif target.type == "file":
            # Get all symbols in the file
            file = self.db.scalars(
                select(File).where(
                    File.repository_id == repository_id,
                    File.path == target.identifier
                )
            ).first()
            if file:
                symbols = self.db.scalars(
                    select(Symbol).where(Symbol.file_id == file.id)
                ).all()
                return [s.id for s in symbols]
            return []
        
        elif target.type == "api_endpoint":
            # Resolve API endpoint to handler symbol
            return self._resolve_api_endpoint(repository_id, target.identifier)
        
        return []
    
    def _resolve_api_endpoint(self, repository_id: str, endpoint: str) -> list[str]:
        """Resolve API endpoint to handler symbol via HANDLES relationship."""
        # Parse endpoint (e.g., "POST /login" -> method=POST, path=/login)
        parts = endpoint.strip().split()
        if len(parts) != 2:
            return []
        
        method, path = parts
        
        # Look for File with route that matches
        # This uses the GraphService's API detection
        routes = self.graph_service.get_api_routes(repository_id)
        for route in routes:
            if route.get("method") == method.upper() and route.get("path") == path:
                handler = route.get("handler")
                if handler:
                    # Find symbol for handler
                    symbols = self.db.scalars(
                        select(Symbol).where(
                            Symbol.repository_id == repository_id,
                            Symbol.name == handler
                        )
                    ).all()
                    return [s.id for s in symbols]
        
        return []
    
    def _compute_impact(
        self,
        target: Any,
        target_symbol_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> dict[str, Any]:
        """Compute all impact categories."""
        
        # Build reverse index
        reverse_index = self.reverse_index
        
        # ===== EXECUTION IMPACT (CALLS) =====
        execution_direct, execution_transitive = self._analyze_execution_impact(
            target_symbol_ids, max_depth, include_inferred
        )
        
        # ===== API IMPACT (HANDLES -> CALLS) =====
        api_impact = self._analyze_api_impact(target_symbol_ids, max_depth, include_inferred)
        
        # ===== TEST IMPACT =====
        test_impact = self._analyze_test_impact(target_symbol_ids, max_depth, include_inferred)
        
        # ===== REFERENCE IMPACT (REFERENCES) =====
        reference_impact = self._analyze_reference_impact(target_symbol_ids, max_depth, include_inferred)
        
        # ===== INHERITANCE IMPACT =====
        inheritance_impact = self._analyze_inheritance_impact(target_symbol_ids, max_depth, include_inferred)
        
        # ===== IMPLEMENTATION IMPACT =====
        implementation_impact = self._analyze_implementation_impact(target_symbol_ids, max_depth, include_inferred)
        
        # ===== MODULE IMPACT (IMPORTS) =====
        module_impact = self._analyze_module_impact(target_symbol_ids, max_depth, include_inferred)
        
        # Build blast radius
        blast_radius = self._calculate_blast_radius(
            execution_impact=execution_direct + execution_transitive,
            api_impact=api_impact,
            test_impact=test_impact,
            reference_impact=reference_impact,
            inheritance_impact=inheritance_impact,
            implementation_impact=implementation_impact,
            module_impact=module_impact,
        )
        
        # Build message
        message = None
        if blast_radius.is_empty:
            message = "No verified repository dependencies were found."
        
        return {
            "target": {
                "type": "symbol",  # will be overridden by target.type
                "identifier": target.identifier,
            },
            "execution_impact": self._entities_to_dict(execution_direct + execution_transitive),
            "api_impact": self._entities_to_dict(api_impact),
            "test_impact": self._entities_to_dict(test_impact),
            "reference_impact": self._entities_to_dict(reference_impact),
            "inheritance_impact": self._entities_to_dict(inheritance_impact),
            "implementation_impact": self._entities_to_dict(implementation_impact),
            "module_impact": self._entities_to_dict(module_impact),
            "blast_radius": self._blast_radius_to_dict(blast_radius),
            "message": message,
        }
    
    def _analyze_execution_impact(
        self,
        target_symbol_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> tuple[list[dict], list[dict]]:
        """Analyze execution impact via CALLS relationships."""
        reverse_index = self.reverse_index
        
        # Direct callers (distance 1)
        direct = []
        for target_id in target_symbol_ids:
            callers_with_meta = reverse_index.get_callers_with_metadata(target_id)
            for caller_id, edge_data in callers_with_meta:
                if not include_inferred and edge_data.status != "STATIC_VERIFIED":
                    continue
                caller_symbol = self._get_symbol(caller_id)
                target_symbol = self._get_symbol(target_id)
                if caller_symbol:
                    direct.append(self._build_entity(
                        identifier=caller_symbol.name,
                        entity_type="symbol",
                        distance=1,
                        category="execution_impact",
                        source_id=caller_id,
                        target_id=target_id,
                        edge_data=edge_data,
                        relationship_type="CALLS",
                    ))
        
        # Transitive callers (distance > 1) - bounded BFS
        transitive = []
        if max_depth > 1:
            visited = set(target_symbol_ids)
            for target_id in target_symbol_ids:
                visited.add(target_id)
            
            queue = deque()
            for target_id in target_symbol_ids:
                for caller_id in reverse_index.get_callers(target_id):
                    if caller_id not in visited:
                        edge_data = reverse_index.get_edge_data(caller_id, target_id, "CALLS")
                        if edge_data and (include_inferred or edge_data.status == "STATIC_VERIFIED"):
                            queue.append(TraversalNode(
                                symbol_id=caller_id,
                                distance=1,
                                path=[(caller_id, target_id, "CALLS")]
                            ))
            
            while queue:
                node = queue.popleft()
                
                if node.distance >= max_depth:
                    continue
                
                if node.symbol_id in visited:
                    continue
                visited.add(node.symbol_id)
                
                # Add to transitive
                caller_symbol = self._get_symbol(node.symbol_id)
                target_symbol = self._get_symbol(target_symbol_ids[0])  # first target
                if caller_symbol and target_symbol:
                    transitive.append(self._build_entity(
                        identifier=caller_symbol.name,
                        entity_type="symbol",
                        distance=node.distance,
                        category="execution_impact",
                        source_id=node.symbol_id,
                        target_id=target_symbol_ids[0],
                        edge_data=None,  # will build path separately
                        relationship_type="CALLS",
                    ))
                
                # Enqueue callers of this caller
                for caller_id in reverse_index.get_callers(node.symbol_id):
                    if caller_id not in visited:
                        edge_data = reverse_index.get_edge_data(caller_id, node.symbol_id, "CALLS")
                        if edge_data and (include_inferred or edge_data.status == "STATIC_VERIFIED"):
                            new_path = node.path + [(caller_id, node.symbol_id, "CALLS")]
                            queue.append(TraversalNode(
                                symbol_id=caller_id,
                                distance=node.distance + 1,
                                path=new_path,
                            ))
        
        return direct, transitive
    
    def _analyze_api_impact(
        self,
        target_symbol_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> list[dict]:
        """Analyze API impact via HANDLES -> CALLS chain."""
        reverse_index = self.reverse_index
        results = []
        
        for target_id in target_symbol_ids:
            # Find API routes that eventually call this symbol
            # We need to find: POST /login -> HANDLES -> Controller -> CALLS -> ... -> Target
            
            # Get all verified HANDLES edges in the repo
            handles_edges = self.db.scalars(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == self.repository_id,
                    SymbolEdge.edge_type == "HANDLES",
                    SymbolEdge.verified == True,
                )
            ).all()
            
            for handles_edge in handles_edges:
                # Check if this handler eventually calls our target
                handler_source = handles_edge.source_symbol_id
                if self._symbol_reaches_target(handler_source, target_symbol_ids, max_depth, include_inferred):
                    # Build path: API Endpoint -> HANDLES -> Handler -> ... -> Target
                    handler_symbol = self._get_symbol(handles_edge.source_symbol_id)
                    if handler_symbol:
                        # Find the API endpoint
                        handler_file = self._get_file(handles_edge.source_file_id)
                        api_path = self._extract_api_path(handler_file, handler_symbol.name)
                        
                        if api_path:
                            results.append(self._build_entity(
                                identifier=f"{handles_edge.http_method} {api_path}" if handles_edge.http_method else api_path,
                                entity_type="api_endpoint",
                                distance=2,  # API -> Handler -> Target
                                category="api_impact",
                                source_id=handles_edge.id,
                                target_id=target_id,
                                edge_data=handles_edge,
                                relationship_type="HANDLES",
                            ))
        
        return results
    
    def _analyze_test_impact(
        self,
        target_symbol_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> list[dict]:
        """Analyze test impact via test symbols that call/reference target."""
        reverse_index = self.reverse_index
        results = []
        
        # Find test symbols (symbols in test files)
        test_symbols = self.db.scalars(
            select(Symbol).where(
                Symbol.repository_id == self.repository_id,
                Symbol.file_id.in_(
                    select(File.id).where(
                        File.repository_id == self.repository_id,
                        File.path.like("%/test%") | File.path.like("%/tests/%")
                    )
                )
            )
        ).all()
        
        for test_symbol in test_symbols:
            if test_symbol.id in target_symbol_ids:
                continue
            
            # Check if test symbol calls/refers to target
            if self._symbol_reaches_target(test_symbol.id, target_symbol_ids, max_depth, include_inferred):
                results.append(self._build_entity(
                    identifier=test_symbol.name,
                    entity_type="test",
                    distance=self._compute_distance(test_symbol.id, target_symbol_ids[0]),
                    category="test_impact",
                    source_id=test_symbol.id,
                    target_id=target_symbol_ids[0],
                    edge_data=None,
                    relationship_type="CALLS",  # or REFERENCES
                ))
        
        return results
    
    def _analyze_reference_impact(
        self,
        target_symbol_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> list[dict]:
        """Analyze REFERENCES impact (type annotations, variable references, etc.)."""
        # This uses REFERENCES edges which are weaker than CALLS
        refs_edges = self.db.scalars(
            select(SymbolEdge).where(
                SymbolEdge.repository_id == self.repository_id,
                SymbolEdge.edge_type == "REFERENCES",
                SymbolEdge.verified == True,
                SymbolEdge.target_symbol_id.in_(target_symbol_ids),
            )
        ).all()
        
        results = []
        for edge in refs_edges:
            if not include_inferred and edge.status != "STATIC_VERIFIED":
                continue
            source = self._get_symbol(edge.source_symbol_id)
            if source:
                results.append(self._build_entity(
                    identifier=source.name,
                    entity_type="symbol",
                    distance=1,
                    category="reference_impact",
                    source_id=edge.source_symbol_id,
                    target_id=edge.target_symbol_id,
                    edge_data=edge,
                    relationship_type="REFERENCES",
                ))
        
        return results
    
    def _analyze_inheritance_impact(
        self,
        target_symbol_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> list[dict]:
        """Analyze INHERITS impact."""
        inh_edges = self.db.scalars(
            select(SymbolEdge).where(
                SymbolEdge.repository_id == self.repository_id,
                SymbolEdge.edge_type == "INHERITS",
                SymbolEdge.verified == True,
                SymbolEdge.target_symbol_id.in_(target_symbol_ids),
            )
        ).all()
        
        results = []
        for edge in inh_edges:
            if not include_inferred and edge.status != "STATIC_VERIFIED":
                continue
            source = self._get_symbol(edge.source_symbol_id)
            if source:
                results.append(self._build_entity(
                    identifier=source.name,
                    entity_type="symbol",
                    distance=1,
                    category="inheritance_impact",
                    source_id=edge.source_symbol_id,
                    target_id=edge.target_symbol_id,
                    edge_data=edge,
                    relationship_type="INHERITS",
                ))
        
        return results
    
    def _analyze_implementation_impact(
        self,
        target_symbol_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> list[dict]:
        """Analyze IMPLEMENTS impact."""
        impl_edges = self.db.scalars(
            select(SymbolEdge).where(
                SymbolEdge.repository_id == self.repository_id,
                SymbolEdge.edge_type == "IMPLEMENTS",
                SymbolEdge.verified == True,
                SymbolEdge.target_symbol_id.in_(target_symbol_ids),
            )
        ).all()
        
        results = []
        for edge in impl_edges:
            if not include_inferred and edge.status != "STATIC_VERIFIED":
                continue
            source = self._get_symbol(edge.source_symbol_id)
            if source:
                results.append(self._build_entity(
                    identifier=source.name,
                    entity_type="symbol",
                    distance=1,
                    category="implementation_impact",
                    source_id=edge.source_symbol_id,
                    target_id=edge.target_symbol_id,
                    edge_data=edge,
                    relationship_type="IMPLEMENTS",
                ))
        
        return results
    
    def _analyze_module_impact(
        self,
        target_symbol_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> list[dict]:
        """Analyze IMPORTS/module impact."""
        imp_edges = self.db.scalars(
            select(SymbolEdge).where(
                SymbolEdge.repository_id == self.repository_id,
                SymbolEdge.edge_type == "IMPORTS",
                SymbolEdge.verified == True,
                SymbolEdge.target_symbol_id.in_(target_symbol_ids),
            )
        ).all()
        
        results = []
        for edge in imp_edges:
            if not include_inferred and edge.status != "STATIC_VERIFIED":
                continue
            source = self._get_symbol(edge.source_symbol_id)
            if source:
                results.append(self._build_entity(
                    identifier=source.name,
                    entity_type="symbol",
                    distance=1,
                    category="module_impact",
                    source_id=edge.source_symbol_id,
                    target_id=edge.target_symbol_id,
                    edge_data=edge,
                    relationship_type="IMPORTS",
                ))
        
        return results
    
    def _symbol_reaches_target(
        self,
        source_id: str,
        target_ids: list[str],
        max_depth: int,
        include_inferred: bool,
    ) -> bool:
        """Check if source symbol can reach target via CALLS edges (reverse traversal)."""
        reverse_index = self.reverse_index
        
        visited = set()
        queue = deque([(source_id, 0)])
        
        while queue:
            current_id, distance = queue.popleft()
            
            if distance > max_depth:
                continue
            
            if current_id in visited:
                continue
            visited.add(current_id)
            
            if current_id in target_ids:
                return True
            
            # Get callers
            for caller_id in reverse_index.get_callers(current_id):
                if caller_id not in visited:
                    edge_data = reverse_index.get_edge_data(caller_id, current_id, "CALLS")
                    if edge_data and (include_inferred or edge_data.status == "STATIC_VERIFIED"):
                        queue.append((caller_id, distance + 1))
        
        return False
    
    def _compute_distance(self, source_id: str, target_id: str) -> int:
        """Compute shortest path distance from source to target (reverse traversal)."""
        reverse_index = self.reverse_index
        
        visited = set()
        queue = deque([(target_id, 0)])
        
        while queue:
            current_id, distance = queue.popleft()
            
            if current_id == source_id:
                return distance
            
            if current_id in visited:
                continue
            visited.add(current_id)
            
            for caller_id in reverse_index.get_callers(current_id):
                if caller_id not in visited:
                    queue.append((caller_id, distance + 1))
        
        return max_depth + 1  # unreachable
    
    def _build_entity(
        self,
        identifier: str,
        entity_type: Literal["symbol", "file", "api_endpoint", "test"],
        distance: int,
        category: str,
        source_id: str,
        target_id: str,
        edge_data: Any,
        relationship_type: str,
    ) -> dict:
        """Build an ImpactEntity dictionary."""
        source_symbol = self._get_symbol(source_id)
        target_symbol = self._get_symbol(target_id)
        
        # Build path segments
        segments = []
        if source_symbol:
            segments.append({
                "symbol": source_symbol.name,
                "file": source_symbol.file_id and self._get_file(source_symbol.file_id).path or "",
                "line": None,
                "relationship": None,
                "status": None,
            })
        
        if edge_data:
            segments.append({
                "symbol": target_symbol.name if target_symbol else "unknown",
                "file": "",
                "line": edge_data.target_line,
                "relationship": relationship_type,
                "status": edge_data.status,
            })
        
        return {
            "identifier": identifier,
            "entity_type": entity_type,
            "distance": distance,
            "category": category,
            "path": {"segments": segments},
            "relationships": [{
                "source_symbol": source_symbol.name if source_symbol else "",
                "target_symbol": target_symbol.name if target_symbol else "",
                "relationship_type": relationship_type,
                "status": edge_data.status if edge_data else "UNRESOLVED",
                "source_file": "",
                "source_line": edge_data.source_line if edge_data else None,
                "target_file": "",
                "target_line": edge_data.target_line if edge_data else None,
                "basis": edge_data.basis if edge_data else None,
            }] if edge_data else [],
            "status": edge_data.status if edge_data else "UNRESOLVED",
        }
    
    def _calculate_blast_radius(
        self,
        execution_impact: list,
        api_impact: list,
        test_impact: list,
        reference_impact: list,
        inheritance_impact: list,
        implementation_impact: list,
        module_impact: list,
    ) -> BlastRadius:
        """Calculate blast radius summary."""
        all_symbols = set()
        files = set()
        endpoints = 0
        tests = 0
        modules = set()
        
        for impact in execution_impact:
            if impact.get("entity_type") == "symbol":
                all_symbols.add(impact.get("identifier"))
        
        for impact in api_impact:
            endpoints += 1
        
        for impact in test_impact:
            tests += 1
        
        # Count unique files
        for impact in execution_impact + api_impact + test_impact:
            path = impact.get("path", {}).get("segments", [])
            for seg in path:
                if seg.get("file"):
                    files.add(seg["file"])
        
        return BlastRadius(
            direct_symbols=len([i for i in execution_impact if i.get("distance", 0) == 1]),
            transitive_symbols=len([i for i in execution_impact if i.get("distance", 0) > 1]),
            affected_files=len(files),
            affected_endpoints=endpoints,
            affected_tests=tests,
            affected_modules=len(modules),
        )
    
    def _entities_to_dict(self, entities: list[dict]) -> list[dict]:
        """Convert entity dicts to response format."""
        return entities
    
    def _blast_radius_to_dict(self, blast_radius: BlastRadius) -> dict:
        return blast_radius.model_dump()
    
    def _empty_result(self, target: Any, message: str) -> dict:
        """Return empty result for targets with no impact."""
        return {
            "target": {"type": target.type, "identifier": target.identifier},
            "execution_impact": [],
            "api_impact": [],
            "test_impact": [],
            "reference_impact": [],
            "inheritance_impact": [],
            "implementation_impact": [],
            "module_impact": [],
            "blast_radius": BlastRadius().model_dump(),
            "message": message,
        }
    
    def _get_symbol(self, symbol_id: str) -> Symbol | None:
        """Get symbol from cache or database."""
        if symbol_id in self._symbol_cache:
            return self._symbol_cache[symbol_id]
        
        symbol = self.db.get(Symbol, symbol_id)
        if symbol:
            self._symbol_cache[symbol_id] = symbol
        return symbol
    
    def _get_file(self, file_id: str) -> File | None:
        return self.db.get(File, file_id)


def analyze_impact(
    db: Session,
    repository_id: str,
    target: Any,
    max_depth: int = 10,
    include_inferred: bool = False,
) -> dict[str, Any]:
    """
    Convenience function for pipeline integration.
    """
    analyzer = ImpactAnalyzer(db)
    return analyzer.analyze_impact(repository_id, target, max_depth, include_inferred)