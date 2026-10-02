"""
Symbol Graph Builder Service.

Builds symbol-level graph from parser output with qualified name resolution.
"""
import logging
import time
from collections import defaultdict
from typing import Any
from uuid import uuid4

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File

logger = logging.getLogger(__name__)


class SymbolGraphBuilder:
    """Builds symbol-level graph from parser output with qualified name resolution."""

    def __init__(self, db: Session):
        self.db = db

    def build_symbol_graph(self, repository_id: str) -> dict[str, Any]:
        """Build complete symbol graph for repository."""
        metrics = {
            "symbols_total": 0,
            "symbols_by_type": defaultdict(int),
            "call_candidates": 0,
            "calls_resolved": 0,
            "calls_verified": 0,
            "calls_inferred": 0,
            "calls_ambiguous": 0,
            "calls_unresolved": 0,
            # New relationship type metrics
            "constructs_edges": 0,
            "constructs_resolved": 0,
            "reads_edges": 0,
            "reads_resolved": 0,
            "writes_edges": 0,
            "writes_resolved": 0,
            "throws_edges": 0,
            "throws_resolved": 0,
            "catches_edges": 0,
            "catches_resolved": 0,
            "returns_edges": 0,
            "returns_resolved": 0,
            "accesses_edges": 0,
            "accesses_resolved": 0,
            "handles_edges": 0,
            "handles_resolved": 0,
            "import_edges": 0,
            "inheritance_edges": 0,
            "implements_edges": 0,
            "overrides_edges": 0,
            "defines_edges": 0,
            "references_edges": 0,
            "resolution_rate": 0.0,
            "verified_rate": 0.0,
            "parser_time_ms": 0,
            "resolution_time_ms": 0,
            "persistence_time_ms": 0,
        }

        t0 = time.monotonic()

        # 1. Load all symbols
        symbols = self._load_symbols(repository_id)
        metrics["symbols_total"] = len(symbols)
        
        for sym in symbols:
            metrics["symbols_by_type"][sym.symbol_type] += 1

        # 2. Build qualified_name -> symbol_id index
        name_index = self._build_name_index(symbols)

        # 3. Load parser dependency edges
        parser_edges = self._load_parser_edges(repository_id)

        # 4. Resolve edges to symbol-to-symbol
        symbol_edges = self._resolve_edges_to_symbols(
            parser_edges, name_index, metrics, repository_id
        )

        # 5. Persist symbol edges (batch upsert)
        self._persist_symbol_edges(repository_id, symbol_edges, metrics)

        metrics["total_graph_build_time_ms"] = int((time.monotonic() - t0) * 1000)
        
        # Calculate rates
        if metrics["call_candidates"] > 0:
            metrics["resolution_rate"] = metrics["calls_resolved"] / metrics["call_candidates"]
            metrics["verified_rate"] = metrics["calls_verified"] / metrics["call_candidates"]

        return {"metrics": metrics}

    def _load_symbols(self, repository_id: str) -> list[Symbol]:
        """Load all symbols for repository."""
        return list(self.db.scalars(
            select(Symbol).where(Symbol.repository_id == repository_id)
        ).all())

    def _build_name_index(self, symbols: list[Symbol]) -> dict[Any, str]:
        """Build index for resolution, including file-scoped symbol lookup."""
        index = {}
        for sym in symbols:
            # Global lookup
            if sym.qualified_name:
                index[sym.qualified_name] = sym.id
            index[sym.name] = sym.id
            
            # File-scoped lookup
            if sym.file_id:
                index[(sym.file_id, sym.name)] = sym.id
                if sym.qualified_name:
                    index[(sym.file_id, sym.qualified_name)] = sym.id
                    
        return index

    def _load_parser_edges(self, repository_id: str) -> list[dict]:
        """Load parser-generated dependency edges for this repository."""
        edges = list(self.db.execute(
            select(DependencyEdge).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.source_file_id.isnot(None),
            )
        ).all())
        
        result = []
        for (edge,) in edges:
            result.append({
                "edge_type": edge.edge_type,
                "source_file_id": edge.source_file_id,
                "target_file_id": edge.target_file_id,
                "source_ref": edge.source_ref,
                "target_ref": edge.target_ref,
                "target_qualified": edge.target_qualified,
                "line_start": edge.line_start,
                "line_end": edge.line_end,
                "source_line": edge.source_line,
                "status": edge.status,
                "basis": edge.basis,
            })
        return result

    def _resolve_edges_to_symbols(
        self, 
        parser_edges: list[dict], 
        name_index: dict[str, str],
        metrics: dict,
        repository_id: str
    ) -> list[SymbolEdge]:
        """Resolve parser file-level edges to symbol-to-symbol relationships."""
        symbol_edges = []
        
        # Build file -> symbols map for context
        file_symbols = defaultdict(list)
        symbols = self._load_symbols(repository_id)
        for sym in symbols:
            file_symbols[sym.file_id].append(sym)

        for edge in parser_edges:
            edge_type = edge.get("edge_type")

            # CALLS relationships
            if edge_type in ("CALLS", "AST_CALL", "call", "AST_CALL"):
                metrics["call_candidates"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    # Determine resolution state
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["calls_verified"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["calls_inferred"] += 1
                    else:
                        resolution_status = "UNRESOLVED"
                        metrics["calls_unresolved"] += 1

                    metrics["calls_resolved"] += 1

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="CALLS",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_CALL_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))
                elif source_symbol or target_symbol:
                    metrics["calls_ambiguous"] += 1

            # CONSTRUCTS relationships (object instantiation)
            elif edge_type in ("CONSTRUCTS", "AST_NEW", "new"):
                metrics["constructs_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["constructs_resolved"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["constructs_resolved"] += 1
                    else:
                        resolution_status = "UNRESOLVED"

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="CONSTRUCTS",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_NEW_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))

            # READS relationships (variable/field read)
            elif edge_type in ("READS", "AST_READ", "read"):
                metrics["reads_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["reads_resolved"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["reads_resolved"] += 1
                    else:
                        resolution_status = "UNRESOLVED"

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="READS",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_READ_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))

            # WRITES relationships (variable/field write)
            elif edge_type in ("WRITES", "AST_WRITE", "write", "assign"):
                metrics["writes_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["writes_resolved"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["writes_resolved"] += 1
                    else:
                        resolution_status = "UNRESOLVED"

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="WRITES",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_WRITE_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))

            # THROWS relationships (exception throwing)
            elif edge_type in ("THROWS", "AST_THROW", "throw", "raises"):
                metrics["throws_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["throws_resolved"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["throws_resolved"] += 1
                    else:
                        resolution_status = "UNRESOLVED"

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="THROWS",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_THROW_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))

            # CATCHES relationships (exception catching)
            elif edge_type in ("CATCHES", "AST_CATCH", "catch", "except"):
                metrics["catches_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["catches_resolved"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["catches_resolved"] += 1
                    else:
                        resolution_status = "UNRESOLVED"

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="CATCHES",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_CATCH_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))

            # RETURNS relationships (return type/value)
            elif edge_type in ("RETURNS", "AST_RETURN", "return"):
                metrics["returns_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["returns_resolved"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["returns_resolved"] += 1
                    else:
                        resolution_status = "UNRESOLVED"

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="RETURNS",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_RETURN_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))

            # ACCESSES relationships (property/field access)
            elif edge_type in ("ACCESSES", "AST_ACCESS", "access", "attribute"):
                metrics["accesses_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["accesses_resolved"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["accesses_resolved"] += 1
                    else:
                        resolution_status = "UNRESOLVED"

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="ACCESSES",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_ACCESS_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))

            # HANDLES relationships (API handler)
            elif edge_type in ("HANDLES", "AST_HANDLE", "handle", "route_handler"):
                metrics["handles_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)

                if source_symbol and target_symbol:
                    if edge.get("status") == "STATIC_VERIFIED":
                        resolution_status = "STATIC_VERIFIED"
                        metrics["handles_resolved"] += 1
                    elif edge.get("status") == "STATIC_INFERRED":
                        resolution_status = "STATIC_INFERRED"
                        metrics["handles_resolved"] += 1
                    else:
                        resolution_status = "UNRESOLVED"

                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="HANDLES",
                        status=resolution_status,
                        verified=(resolution_status == "STATIC_VERIFIED"),
                        basis="AST_HANDLE_RESOLUTION",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line,
                        target_column=0,
                        confidence=1.0 if resolution_status == "STATIC_VERIFIED" else 0.6,
                        source_context=None,
                        target_context=None,
                    ))

            elif edge_type in ("import", "from_import", "AST_IMPORT", "require"):
                metrics["import_edges"] += 1

            elif edge_type in ("INHERITS", "extends"):
                metrics["inheritance_edges"] += 1

            elif edge_type in ("implements", "IMPLEMENTS"):
                metrics["implements_edges"] += 1

            elif edge_type in ("OVERRIDES", "override"):
                metrics["overrides_edges"] += 1

            elif edge_type in ("DEFINES", "defines"):
                metrics["defines_edges"] += 1

            elif edge_type in ("REFERENCES", "reference", "AST_REFERENCE"):
                metrics["references_edges"] += 1

        return symbol_edges

    def _resolve_source_symbol(self, edge: dict) -> Any:
        """Resolve the source symbol for a call edge."""
        source_file_id = edge.get("source_file_id")
        source_line = edge.get("source_line") or edge.get("line_start")
        
        if not source_file_id or not source_line:
            return None
            
        # Find symbols in the source file at or near the line
        symbols = list(self.db.scalars(
            select(Symbol).where(
                Symbol.file_id == source_file_id,
                Symbol.start_line <= source_line,
                Symbol.end_line >= source_line,
            )
        ).all())
        
        if not symbols:
            return None
            
        # Return the most specific symbol (smallest line range containing the line)
        return min(symbols, key=lambda s: (s.end_line - s.start_line))

    def _resolve_target_symbol(self, edge: dict, name_index: dict) -> Any:
        """Resolve target symbol using qualified name or simple name, preferring target_file_id if available."""
        target_ref = edge.get("target_ref") or edge.get("target_symbol") or ""
        target_qualified = edge.get("target_qualified") or ""
        target_file_id = edge.get("target_file_id")
        
        # 1. Try file-scoped resolution if target_file_id is known
        if target_file_id:
            if target_qualified and (target_file_id, target_qualified) in name_index:
                return self.db.get(Symbol, name_index[(target_file_id, target_qualified)])
            if (target_file_id, target_ref) in name_index:
                return self.db.get(Symbol, name_index[(target_file_id, target_ref)])
                
        # 2. Try global qualified name
        if target_qualified and target_qualified in name_index:
            return self.db.get(Symbol, name_index[target_qualified])
        
        # 3. Try global simple name
        if target_ref in name_index:
            return self.db.get(Symbol, name_index[target_ref])
        
        return None

    def _persist_symbol_edges(
        self, 
        repository_id: str, 
        symbol_edges: list[SymbolEdge], 
        metrics: dict
    ) -> None:
        """Persist symbol edges with deduplication on unique constraint."""
        if not symbol_edges:
            return

        t0 = time.monotonic()
        
        # First, check what edges already exist in the database
        existing_keys = set()
        existing_edges = self.db.scalars(
            select(SymbolEdge).where(
                SymbolEdge.repository_id == repository_id,
            )
        ).all()
        for e in existing_edges:
            existing_keys.add((e.source_symbol_id, e.target_symbol_id, e.edge_type))
        
        # Track what we've added in this batch
        added_keys = set()
        
        # Upsert with deduplication on unique constraint (repository_id, source_symbol_id, target_symbol_id, edge_type)
        for edge in symbol_edges:
            edge.repository_id = repository_id
            key = (edge.source_symbol_id, edge.target_symbol_id, edge.edge_type)
            
            # Check if already exists in database
            if key in existing_keys:
                # Find the existing edge to update
                existing = self.db.scalars(
                    select(SymbolEdge).where(
                        SymbolEdge.repository_id == repository_id,
                        SymbolEdge.source_symbol_id == edge.source_symbol_id,
                        SymbolEdge.target_symbol_id == edge.target_symbol_id,
                        SymbolEdge.edge_type == edge.edge_type,
                    )
                ).first()
                
                if existing:
                    # Update existing edge with new data (keep higher confidence)
                    if edge.confidence > existing.confidence:
                        existing.status = edge.status
                        existing.verified = edge.verified
                        existing.basis = edge.basis
                        existing.confidence = edge.confidence
                        existing.source_line = edge.source_line
                        existing.source_column = edge.source_column
                        existing.target_line = edge.target_line
                        existing.target_column = edge.target_column
                        existing.source_context = edge.source_context
                        existing.target_context = edge.target_context
                continue
            
            # Check if we've already added this edge in this batch
            if key in added_keys:
                continue
            
            self.db.add(edge)
            added_keys.add(key)
            
        self.db.commit()
        metrics["persistence_time_ms"] = int((time.monotonic() - t0) * 1000)
        metrics["edges_total"] = len(symbol_edges)

    def get_qualified_name(self, symbol: Symbol) -> str:
        """Build fully qualified name: module.Class.method"""
        parts = []
        if symbol.file and symbol.file.path:
            module_path = symbol.file.path.replace("/", ".").replace(".py", "")
            module_path = module_path.replace("/", ".")
            if module_path:
                parts.append(module_path)
        if symbol.scope == "class":
            parts.append(symbol.name)
        elif symbol.scope == "function" or symbol.scope == "method":
            # Find containing class
            class_sym = self._find_containing_class(symbol)
            if class_sym:
                parts.append(class_sym.name)
            parts.append(symbol.name)
        elif not symbol.scope:
            # For global functions/classes
            if symbol.symbol_type == "class":
                parts.append(symbol.name)
            elif symbol.symbol_type in ("function", "async_function"):
                if parts:  # module qualified
                    parts.append(symbol.name)
                else:
                    parts.append(symbol.name)
        return ".".join(parts)

    def _find_containing_class(self, symbol: Symbol) -> Symbol | None:
        """Find the class that contains this symbol (if any)."""
        if symbol.scope == "class":
            return symbol
        
        # Look for a class symbol in the same file that encloses this symbol's lines
        if symbol.file_id and symbol.start_line:
            class_symbols = list(self.db.scalars(
                select(Symbol).where(
                    Symbol.file_id == symbol.file_id,
                    Symbol.symbol_type == "class",
                    Symbol.start_line <= symbol.start_line,
                    Symbol.end_line >= symbol.end_line,
                )
            ).all())
            
            if class_symbols:
                # Return the most specific (smallest range) class
                return min(class_symbols, key=lambda s: (s.end_line - s.start_line))
        
        return None


# Convenience function for pipeline integration
def build_symbol_graph(db: Session, repository_id: str) -> dict[str, Any]:
    """Build symbol graph for a repository."""
    builder = SymbolGraphBuilder(db)
    return builder.build_symbol_graph(repository_id)
