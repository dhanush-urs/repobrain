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

        # 2. Build qualified_name -> symbol_id index + ambiguity/import metadata
        self._non_prod_files = self._load_non_prod_file_ids(repository_id)
        self._file_imports = self._load_file_import_map(repository_id)
        self._sym_by_id = {s.id: s for s in symbols}
        self._candidates_by_name: dict[str, list[Symbol]] = defaultdict(list)
        self._candidates_by_qual: dict[str, list[Symbol]] = defaultdict(list)
        self._candidates_by_file_name: dict[tuple[str, str], list[Symbol]] = defaultdict(list)
        self._candidates_by_file_qual: dict[tuple[str, str], list[Symbol]] = defaultdict(list)
        for s in symbols:
            self._candidates_by_name[s.name].append(s)
            if s.qualified_name:
                self._candidates_by_qual[s.qualified_name].append(s)
            if s.file_id:
                self._candidates_by_file_name[(s.file_id, s.name)].append(s)
                if s.qualified_name:
                    self._candidates_by_file_qual[(s.file_id, s.qualified_name)].append(s)

        name_index = self._build_name_index(symbols)

        # 3. Load parser dependency edges
        parser_edges = self._load_parser_edges(repository_id)

        # 4. Resolve edges to symbol-to-symbol
        symbol_edges = self._resolve_edges_to_symbols(
            parser_edges, name_index, metrics, repository_id
        )

        # 4b. Inheritance-aware dispatch, OVERRIDES, super(), and Go interface satisfaction
        self._build_inheritance_and_dispatch_edges(
            repository_id, symbols, parser_edges, symbol_edges, name_index, metrics
        )

        # 5. Persist symbol edges (replace stale edges atomically for this repository)
        self._persist_symbol_edges(repository_id, symbol_edges, metrics, replace_existing=True)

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
                "source_symbol": edge.source_symbol,
                "target_ref": edge.target_ref,
                "target_qualified": edge.target_qualified,
                "receiver": edge.receiver,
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
                source_symbol = self._resolve_source_symbol(edge)
                if not source_symbol and (edge.get("source_symbol") or edge.get("source_ref")):
                    s_key = edge.get("source_symbol") or edge.get("source_ref")
                    sid = name_index.get((edge.get("source_file_id"), s_key)) or name_index.get(s_key)
                    source_symbol = self.db.get(Symbol, sid) if sid else None
                target_symbol = self._resolve_target_symbol(edge, name_index)
                if source_symbol and target_symbol and source_symbol.id != target_symbol.id:
                    status = "STATIC_VERIFIED" if edge.get("status") == "STATIC_VERIFIED" else "STATIC_INFERRED"
                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="INHERITS",
                        status=status,
                        verified=(status == "STATIC_VERIFIED"),
                        basis=edge.get("basis") or "AST_CLASS_BASE",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", source_symbol.start_line or 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line or 1,
                        target_column=0,
                        confidence=1.0 if status == "STATIC_VERIFIED" else 0.7,
                    ))

            elif edge_type in ("implements", "IMPLEMENTS"):
                metrics["implements_edges"] += 1
                source_symbol = self._resolve_source_symbol(edge)
                target_symbol = self._resolve_target_symbol(edge, name_index)
                if source_symbol and target_symbol and source_symbol.id != target_symbol.id:
                    status = "STATIC_VERIFIED" if edge.get("status") == "STATIC_VERIFIED" else "STATIC_INFERRED"
                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=source_symbol.id,
                        target_symbol_id=target_symbol.id,
                        edge_type="IMPLEMENTS",
                        status=status,
                        verified=(status == "STATIC_VERIFIED"),
                        basis=edge.get("basis") or "AST_IMPLEMENTS",
                        source_file_id=source_symbol.file_id,
                        source_line=edge.get("source_line", edge.get("line_start", source_symbol.start_line or 1)),
                        source_column=edge.get("source_column", 0),
                        target_file_id=target_symbol.file_id,
                        target_line=target_symbol.start_line or 1,
                        target_column=0,
                        confidence=1.0 if status == "STATIC_VERIFIED" else 0.7,
                    ))

            elif edge_type in ("OVERRIDES", "override"):
                metrics["overrides_edges"] += 1

            elif edge_type in ("DEFINES", "defines"):
                metrics["defines_edges"] += 1

            elif edge_type in ("REFERENCES", "reference", "AST_REFERENCE"):
                metrics["references_edges"] += 1

        return symbol_edges

    def _build_inheritance_and_dispatch_edges(
        self,
        repository_id: str,
        symbols: list[Symbol],
        parser_edges: list[dict],
        symbol_edges: list[SymbolEdge],
        name_index: dict,
        metrics: dict,
    ) -> None:
        """
        Post-pass on resolved symbol graph:
        1. Transitive inheritance closure (INHERITS edges).
        2. OVERRIDES edges (Sub.method -> Base.method, STATIC_VERIFIED).
        3. Dynamic dispatch edges (Base.caller -> Sub.method, DYNAMIC_POSSIBLE, verified=False)
           whenever Base.caller calls self/this.<method> and Sub overrides <method>.
        4. super().<method>() calls resolved against direct/ancestor parent classes.
        5. Go structural interface satisfaction (struct methods superset of interface methods).
        """
        sym_by_id = {s.id: s for s in symbols}
        parents: dict[str, set[str]] = defaultdict(set)
        children: dict[str, set[str]] = defaultdict(set)

        for se in symbol_edges:
            if se.edge_type == "INHERITS" and se.source_symbol_id != se.target_symbol_id:
                parents[se.source_symbol_id].add(se.target_symbol_id)
                children[se.target_symbol_id].add(se.source_symbol_id)

        # Group methods by owning class/struct symbol name (qualified_name prefix)
        methods_by_type_id: dict[str, dict[str, Symbol]] = defaultdict(dict)
        type_ids_by_name: dict[str, list[str]] = defaultdict(list)
        for s in symbols:
            if s.symbol_type in ("class", "struct", "interface"):
                type_ids_by_name[s.name].append(s.id)
        for s in symbols:
            if s.symbol_type in ("function", "async_function", "method") and s.qualified_name and "." in s.qualified_name:
                owner = s.qualified_name.rsplit(".", 1)[0]
                owner_short = owner.rsplit(".", 1)[-1]
                for tid in type_ids_by_name.get(owner_short, []):
                    # Prefer same file match when type names collide
                    if sym_by_id[tid].file_id == s.file_id:
                        methods_by_type_id[tid][s.name] = s
                        break
                else:
                    for tid in type_ids_by_name.get(owner_short, []):
                        methods_by_type_id[tid].setdefault(s.name, s)

        def _ancestors(tid: str) -> set[str]:
            seen: set[str] = set()
            stack = list(parents.get(tid, ()))
            while stack:
                cur = stack.pop()
                if cur in seen or cur == tid:
                    continue
                seen.add(cur)
                stack.extend(parents.get(cur, ()))
            return seen

        def _descendants(tid: str) -> set[str]:
            seen: set[str] = set()
            stack = list(children.get(tid, ()))
            while stack:
                cur = stack.pop()
                if cur in seen or cur == tid:
                    continue
                seen.add(cur)
                stack.extend(children.get(cur, ()))
            return seen

        # 1 & 2: OVERRIDES (Sub.m -> Base.m)
        overrides_by_base_method: dict[str, list[Symbol]] = defaultdict(list)
        for sub_id in list(parents.keys()):
            sub_methods = methods_by_type_id.get(sub_id, {})
            if not sub_methods:
                continue
            for anc_id in _ancestors(sub_id):
                anc_methods = methods_by_type_id.get(anc_id, {})
                for mname, sub_sym in sub_methods.items():
                    base_sym = anc_methods.get(mname)
                    if base_sym and base_sym.id != sub_sym.id:
                        overrides_by_base_method[base_sym.id].append(sub_sym)
                        symbol_edges.append(SymbolEdge(
                            repository_id=repository_id,
                            source_symbol_id=sub_sym.id,
                            target_symbol_id=base_sym.id,
                            edge_type="OVERRIDES",
                            status="STATIC_VERIFIED",
                            verified=True,
                            basis="INHERITANCE_OVERRIDE",
                            source_file_id=sub_sym.file_id,
                            source_line=sub_sym.start_line or 1,
                            source_column=0,
                            target_file_id=base_sym.file_id,
                            target_line=base_sym.start_line or 1,
                            target_column=0,
                            confidence=0.95,
                        ))
                        metrics["overrides_edges"] += 1

        # 3: Possible runtime dynamic dispatch edges (Base.caller -> Sub.m)
        # Only from explicit self/this method calls to a base method that has subclass overrides
        existing_calls = list(symbol_edges)
        for se in existing_calls:
            if se.edge_type != "CALLS":
                continue
            if se.target_symbol_id in overrides_by_base_method:
                for sub_sym in overrides_by_base_method[se.target_symbol_id][:25]:
                    if sub_sym.id == se.source_symbol_id:
                        continue
                    symbol_edges.append(SymbolEdge(
                        repository_id=repository_id,
                        source_symbol_id=se.source_symbol_id,
                        target_symbol_id=sub_sym.id,
                        edge_type="CALLS",
                        status="DYNAMIC_POSSIBLE",
                        verified=False,
                        basis="INHERITANCE_DYNAMIC_DISPATCH",
                        source_file_id=se.source_file_id,
                        source_line=se.source_line or 1,
                        source_column=se.source_column or 0,
                        target_file_id=sub_sym.file_id,
                        target_line=sub_sym.start_line or 1,
                        target_column=0,
                        confidence=0.5,
                    ))
                    metrics["calls_inferred"] += 1

        # 4: super().method() calls
        for edge in parser_edges:
            if edge.get("basis") != "AST_SUPER_CALL":
                continue
            src_sym = self._resolve_source_symbol(edge)
            if not src_sym or not src_sym.qualified_name or "." not in src_sym.qualified_name:
                continue
            owner = src_sym.qualified_name.rsplit(".", 1)[0].rsplit(".", 1)[-1]
            method = edge.get("target_ref") or ""
            for tid in type_ids_by_name.get(owner, []):
                if sym_by_id[tid].file_id != src_sym.file_id:
                    continue
                for anc_id in _ancestors(tid):
                    anc_m = methods_by_type_id.get(anc_id, {}).get(method)
                    if anc_m and anc_m.id != src_sym.id:
                        symbol_edges.append(SymbolEdge(
                            repository_id=repository_id,
                            source_symbol_id=src_sym.id,
                            target_symbol_id=anc_m.id,
                            edge_type="CALLS",
                            status="STATIC_INFERRED",
                            verified=False,
                            basis="AST_SUPER_CALL",
                            source_file_id=src_sym.file_id,
                            source_line=edge.get("source_line", src_sym.start_line or 1),
                            source_column=edge.get("source_column", 0),
                            target_file_id=anc_m.file_id,
                            target_line=anc_m.start_line or 1,
                            target_column=0,
                            confidence=0.8,
                        ))
                        metrics["calls_inferred"] += 1

        # 5: Go structural interface satisfaction
        go_interfaces = [
            s for s in symbols
            if s.symbol_type == "interface" and s.summary and s.summary.startswith("Interface methods:")
        ]
        go_structs = [s for s in symbols if s.symbol_type == "struct"]
        if go_interfaces and go_structs:
            for iface in go_interfaces:
                raw = iface.summary.split(":", 1)[1].strip()
                req_methods = {m.strip() for m in raw.split(",") if m.strip()}
                if not req_methods:
                    continue
                for st in go_structs:
                    st_methods = set(methods_by_type_id.get(st.id, {}).keys())
                    # Include methods promoted from embedded structs
                    for anc_id in _ancestors(st.id):
                        st_methods |= set(methods_by_type_id.get(anc_id, {}).keys())
                    if req_methods.issubset(st_methods):
                        symbol_edges.append(SymbolEdge(
                            repository_id=repository_id,
                            source_symbol_id=st.id,
                            target_symbol_id=iface.id,
                            edge_type="IMPLEMENTS",
                            status="STATIC_INFERRED",
                            verified=False,
                            basis="GO_STRUCTURAL_INTERFACE",
                            source_file_id=st.file_id,
                            source_line=st.start_line or 1,
                            source_column=0,
                            target_file_id=iface.file_id,
                            target_line=iface.start_line or 1,
                            target_column=0,
                            confidence=0.7,
                        ))
                        metrics["implements_edges"] += 1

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

    _GENERIC_BARE_NAMES: frozenset[str] = frozenset({
        "__init__", "__str__", "__repr__", "__eq__", "__hash__", "__len__",
        "__iter__", "__next__", "__call__", "__enter__", "__exit__",
        "__getitem__", "__setitem__", "__contains__", "__delitem__",
        "get", "set", "add", "pop", "put", "run", "main", "close", "read", "write",
        "append", "update", "keys", "values", "items", "copy", "clear", "format",
        "split", "join", "strip", "replace", "find", "count", "index", "error",
        "handler", "handle", "test", "setup", "teardown", "tostring", "equals",
        "hashcode", "valueof", "string", "len", "str", "int", "list", "dict",
        "type", "next", "send", "end", "call", "apply", "bind", "map", "filter",
        "reduce", "push", "shift", "slice", "length", "name", "start", "stop",
        "init", "new", "on", "off", "emit", "use", "all", "delete", "patch",
        "post", "head", "options", "log", "warn", "info", "debug", "parse",
        "dump", "dumps", "load", "loads", "encode", "decode", "open", "flush",
        "seek", "tell", "reset", "clone", "merge", "check", "match", "search",
        "exec", "eval", "sort", "reverse", "min", "max", "sum", "any", "size",
        "empty", "is_empty", "ok", "done", "fail", "resolve", "reject", "catch",
        "then", "finally", "register", "build", "create", "remove", "load",
    })

    _NON_PROD_DIRS: frozenset[str] = frozenset({
        "test", "tests", "__tests__", "spec", "specs", "example", "examples",
        "doc", "docs", "docs_src", "fixture", "fixtures", "testdata", "bench",
        "benchmarks", "demo", "demos", "mocks", "__mocks__",
    })

    def _load_non_prod_file_ids(self, repository_id: str) -> set[str]:
        """Return file IDs located in tests, examples, docs, fixtures, or benchmarks."""
        rows = self.db.execute(
            select(File.id, File.path, File.is_test).where(File.repository_id == repository_id)
        ).all()
        non_prod: set[str] = set()
        for fid, path, is_test in rows:
            if is_test:
                non_prod.add(fid)
                continue
            parts = {p.lower() for p in (path or "").replace("\\", "/").split("/")[:-1]}
            if parts & self._NON_PROD_DIRS:
                non_prod.add(fid)
        return non_prod

    def _load_file_import_map(self, repository_id: str) -> dict[str, set[str]]:
        """Map source_file_id -> set of directly imported target_file_ids."""
        rows = self.db.execute(
            select(DependencyEdge.source_file_id, DependencyEdge.target_file_id).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type.in_(("import", "from_import", "AST_IMPORT", "require")),
                DependencyEdge.source_file_id.isnot(None),
                DependencyEdge.target_file_id.isnot(None),
            )
        ).all()
        imp_map: dict[str, set[str]] = defaultdict(set)
        for src_fid, dst_fid in rows:
            if src_fid != dst_fid:
                imp_map[src_fid].add(dst_fid)
        return imp_map

    def _resolve_target_symbol(self, edge: dict, name_index: dict) -> Any:
        """
        Resolve target symbol strictly without arbitrary bare-name collisions:
        1. Explicit target_file_id (file-scoped qualified then simple name).
        2. Global qualified_name (preferring production targets for production callers).
        3. Imported files (source_file_id imports -> unique matching symbol).
        4. Unique global bare name ONLY if non-generic, unambiguous (len == 1),
           and never linking production callers into tests/examples/docs.
        """
        target_ref = edge.get("target_ref") or edge.get("target_symbol") or ""
        target_qualified = edge.get("target_qualified") or ""
        target_file_id = edge.get("target_file_id")
        source_file_id = edge.get("source_file_id")

        if not target_ref and not target_qualified:
            return None

        non_prod = getattr(self, "_non_prod_files", set())
        source_is_prod = bool(source_file_id) and source_file_id not in non_prod
        by_file_qual = getattr(self, "_candidates_by_file_qual", None)
        by_file_name = getattr(self, "_candidates_by_file_name", None)
        by_qual = getattr(self, "_candidates_by_qual", None)
        by_name = getattr(self, "_candidates_by_name", None)
        file_imports = getattr(self, "_file_imports", {})

        def _pick_unique(cands: list[Symbol], filter_non_prod: bool = False) -> Symbol | None:
            if not cands:
                return None
            pool = cands
            if filter_non_prod and source_is_prod:
                prod_only = [s for s in cands if s.file_id not in non_prod]
                if not prod_only:
                    return None
                pool = prod_only
            if len(pool) == 1:
                return pool[0]
            # Multiple candidates in same scope remain ambiguous — do not guess arbitrarily
            return None

        # 1. File-scoped resolution when target_file_id is known
        if target_file_id:
            if by_file_qual is not None and target_qualified:
                m = _pick_unique(by_file_qual.get((target_file_id, target_qualified), []))
                if m:
                    return m
            if by_file_name is not None and target_ref:
                cands = by_file_name.get((target_file_id, target_ref), [])
                if len(cands) == 1:
                    return cands[0]
                if len(cands) > 1:
                    # Prefer class/function/method over local variable if unique
                    non_var = [s for s in cands if s.symbol_type not in ("variable", "parameter", "field")]
                    if len(non_var) == 1:
                        return non_var[0]
            # Fallback to direct name_index for callers outside build_symbol_graph
            if by_file_qual is None:
                if target_qualified and (target_file_id, target_qualified) in name_index:
                    return self.db.get(Symbol, name_index[(target_file_id, target_qualified)])
                if (target_file_id, target_ref) in name_index:
                    return self.db.get(Symbol, name_index[(target_file_id, target_ref)])

        # 2. Global qualified name (unique, preferring production targets)
        if target_qualified:
            if by_qual is not None:
                m = _pick_unique(by_qual.get(target_qualified, []), filter_non_prod=True)
                if m:
                    return m
            elif target_qualified in name_index:
                return self.db.get(Symbol, name_index[target_qualified])

        # 3. Same-file fallback (when parser didn't set target_file_id)
        if source_file_id and by_file_name is not None and target_ref:
            cands = by_file_name.get((source_file_id, target_ref), [])
            if len(cands) == 1:
                return cands[0]

        # 4. Imported-file resolution (source_file actually imports target_file)
        if source_file_id and by_file_name is not None and target_ref and source_file_id in file_imports:
            imp_cands: list[Symbol] = []
            for imp_fid in file_imports[source_file_id]:
                imp_cands.extend(by_file_name.get((imp_fid, target_ref), []))
            m = _pick_unique(imp_cands, filter_non_prod=True)
            if m:
                return m

        # 5. Global simple-name fallback — STRICT:
        #    - skip generic builtins/common method names
        #    - exclude tests/examples/docs when caller is production code
        #    - ONLY resolve when strictly unambiguous (len == 1)
        if target_ref and target_ref.lower() not in self._GENERIC_BARE_NAMES:
            if by_name is not None:
                m = _pick_unique(by_name.get(target_ref, []), filter_non_prod=True)
                if m:
                    # Also skip tiny 1-2 char names globally
                    if len(target_ref) >= 3:
                        return m
            elif target_ref in name_index:
                return self.db.get(Symbol, name_index[target_ref])

        return None

    def _persist_symbol_edges(
        self,
        repository_id: str,
        symbol_edges: list[SymbolEdge],
        metrics: dict,
        replace_existing: bool = False,
    ) -> None:
        """Persist symbol edges with deduplication on unique constraint."""
        t0 = time.monotonic()
        if replace_existing:
            from sqlalchemy import delete as sa_delete
            self.db.execute(sa_delete(SymbolEdge).where(SymbolEdge.repository_id == repository_id))
            self.db.flush()

        if not symbol_edges:
            if replace_existing:
                self.db.commit()
            return

        # First, check what edges already exist in the database
        existing_keys = set()
        if not replace_existing:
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
