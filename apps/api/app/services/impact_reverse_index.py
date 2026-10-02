"""
Impact Reverse Index Service

Builds and maintains a repository-scoped reverse symbol index from SymbolEdge.
Used for efficient impact traversal (reverse call graph).
"""
import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge

logger = logging.getLogger(__name__)


@dataclass
class ImpactEdgeData:
    """Lightweight edge data for traversal."""
    source_id: str
    target_id: str
    edge_type: str
    status: str
    basis: str | None
    verified: bool
    source_line: int | None
    target_line: int | None
    source_column: int | None
    target_column: int | None
    source_context: str | None
    target_context: str | None
    confidence: float | None


class ImpactReverseIndex:
    """
    Repository-scoped reverse symbol index built from SymbolEdge.
    
    Provides O(1) lookup for callers/callees of any symbol.
    Built on-demand and cached per repository.
    """
    
    def __init__(self, db: Session, repository_id: str):
        self.db = db
        self.repository_id = repository_id
        
        # Core adjacency lists
        self._callers: dict[str, list[str]] = defaultdict(list)  # target -> [source]
        self._callees: dict[str, list[str]] = defaultdict(list)  # source -> [target]
        
        # Edge metadata for path reconstruction
        self._edge_metadata: dict[tuple[str, str, str], ImpactEdgeData] = {}
        
        # Symbol lookup
        self._symbol_cache: dict[str, Symbol] = {}
        
        self._built = False
    
    def _build(self) -> None:
        """Build the reverse index from all SymbolEdges (both verified and inferred)."""
        if self._built:
            return
        
        logger.info(f"Building impact reverse index for repository {self.repository_id}")
        
        # Load all SymbolEdges for this repository (both verified and inferred)
        edges = self.db.scalars(
            select(SymbolEdge).where(
                SymbolEdge.repository_id == self.repository_id
            )
        ).all()
        
        for edge in edges:
            source_id = edge.source_symbol_id
            target_id = edge.target_symbol_id
            edge_key = (edge.source_symbol_id, edge.target_symbol_id, edge.edge_type)
            
            # Build adjacency lists
            self._callers[target_id].append(source_id)
            self._callees[source_id].append(target_id)
            
            # Store edge metadata
            self._edge_metadata[edge_key] = ImpactEdgeData(
                source_id=source_id,
                target_id=target_id,
                edge_type=edge.edge_type,
                status=edge.status,
                basis=edge.basis,
                verified=edge.verified,
                source_line=edge.source_line,
                target_line=edge.target_line,
                source_column=edge.source_column,
                target_column=edge.target_column,
                source_context=edge.source_context,
                target_context=edge.target_context,
                confidence=edge.confidence,
            )
        
        # Deduplicate (multiple edges of same type between same symbols)
        for target in self._callers:
            self._callers[target] = list(set(self._callers[target]))
        for source in self._callees:
            self._callees[source] = list(set(self._callees[source]))
        
        logger.info(
            f"Built reverse index for {self.repository_id}: "
            f"{len(self._callers)} targets with callers, "
            f"{len(self._callees)} sources with callees, "
            f"{len(self._edge_metadata)} unique edges"
        )
        
        self._built = True
    
    def _ensure_built(self) -> None:
        """Ensure index is built before use."""
        if not self._built:
            self._build()
    
    def get_callers(self, symbol_id: str) -> list[str]:
        """Get all verified callers of a symbol."""
        self._ensure_built()
        return self._callers.get(symbol_id, [])
    
    def get_callees(self, symbol_id: str) -> list[str]:
        """Get all verified callees of a symbol."""
        self._ensure_built()
        return self._callees.get(symbol_id, [])
    
    def get_edge_data(self, source_id: str, target_id: str, edge_type: str = "CALLS") -> ImpactEdgeData | None:
        """Get metadata for a specific edge."""
        self._ensure_built()
        return self._edge_metadata.get((source_id, target_id, edge_type))
    
    def get_symbol(self, symbol_id: str) -> Symbol | None:
        """Get symbol from cache or database."""
        if symbol_id in self._symbol_cache:
            return self._symbol_cache[symbol_id]
        
        symbol = self.db.get(Symbol, symbol_id)
        if symbol:
            self._symbol_cache[symbol_id] = symbol
        return symbol
    
    def get_all_symbols(self) -> list[Symbol]:
        """Get all symbols for this repository."""
        if not self._symbol_cache:
            self._ensure_built()
            symbols = self.db.scalars(
                select(Symbol).where(Symbol.repository_id == self.repository_id)
            ).all()
            self._symbol_cache = {s.id: s for s in symbols}
        return list(self._symbol_cache.values())
    
    def get_callers_with_metadata(self, symbol_id: str) -> list[tuple[str, ImpactEdgeData]]:
        """Get callers with their edge metadata."""
        self._ensure_built()
        callers = self.get_callers(symbol_id)
        result = []
        for caller_id in callers:
            edge_data = self.get_edge_data(caller_id, symbol_id, "CALLS")
            if edge_data:
                result.append((caller_id, edge_data))
        return result
    
    def get_callees_with_metadata(self, symbol_id: str) -> list[tuple[str, ImpactEdgeData]]:
        """Get callees with their edge metadata."""
        self._ensure_built()
        callees = self.get_callees(symbol_id)
        result = []
        for callee_id in callees:
            edge_data = self.get_edge_data(symbol_id, callee_id, "CALLS")
            if edge_data:
                result.append((callee_id, edge_data))
        return result
    
    def has_callers(self, symbol_id: str) -> bool:
        """Check if symbol has any verified callers."""
        self._ensure_built()
        return len(self._callers.get(symbol_id, [])) > 0
    
    def has_callees(self, symbol_id: str) -> bool:
        """Check if symbol has any verified callees."""
        self._ensure_built()
        return len(self._callees.get(symbol_id, [])) > 0
    
    def stats(self) -> dict[str, int]:
        """Get index statistics."""
        self._ensure_built()
        return {
            "total_symbols": len(self.get_all_symbols()),
            "symbols_with_callers": len(self._callers),
            "symbols_with_callees": len(self._callees),
            "total_edges": len(self._edge_metadata),
        }


class ImpactReverseIndexFactory:
    """Factory for creating and caching reverse indexes per repository."""
    
    def __init__(self):
        self._cache: dict[str, ImpactReverseIndex] = {}
    
    def get_index(self, db: Session, repository_id: str) -> ImpactReverseIndex:
        """Get or create reverse index for repository."""
        if repository_id not in self._cache:
            self._cache[repository_id] = ImpactReverseIndex(db, repository_id)
        return self._cache[repository_id]
    
    def invalidate(self, repository_id: str) -> None:
        """Invalidate cached index for repository."""
        if repository_id in self._cache:
            del self._cache[repository_id]
    
    def clear(self) -> None:
        """Clear all cached indexes."""
        self._cache.clear()


# Global factory instance
impact_reverse_index_factory = ImpactReverseIndexFactory()