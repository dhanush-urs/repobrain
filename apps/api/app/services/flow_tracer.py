"""
Flow Tracer Service

Deterministic forward CALLS traversal from entry points through the verified Symbol Graph.
The graph constructs the flow; the LLM only explains verified flows.
"""
import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.services.graph_service import GraphService
from app.services.impact_reverse_index import ImpactEdgeData, ImpactReverseIndex, impact_reverse_index_factory
from app.schemas.flow import (
    FlowBoundary,
    FlowBoundaryType,
    FlowBlastRadius,
    FlowEdge,
    FlowEvidence,
    FlowEvidenceSummary,
    FlowPath,
    FlowPathSegment,
    FlowRelationshipStatus,
    FlowRelationshipType,
    FlowTarget,
    FlowTargetType,
    FlowTraceRequest,
    FlowTraceResponse,
)

logger = logging.getLogger(__name__)


@dataclass
class TraversalNode:
    """Node in BFS traversal."""
    symbol_id: str
    distance: int
    path_edges: list[FlowEdge]  # edges from entry to this node


class FlowTracer:
    """
    Performs deterministic forward execution flow tracing on the verified Symbol Graph.
    
    Uses bounded BFS on the forward call graph (source -> CALLEES -> target).
    This is the opposite direction of ImpactAnalyzer which traverses reverse (target <- CALLERS <- source).
    """

    MAX_DEPTH = 25
    DEFAULT_DEPTH = 10

    def __init__(self, db: Session):
        self.db = db
        self.graph_service = GraphService(db)
        self.reverse_index: ImpactReverseIndex | None = None
        self.repository_id: str | None = None
        self._symbol_cache: dict[str, Symbol] = {}
        self._file_cache: dict[str, File] = {}

    def trace_from_symbol(
        self,
        repository_id: str,
        symbol_identifier: str,
        max_depth: int = 10,
        include_inferred: bool = False,
    ) -> FlowTraceResponse:
        """
        Main entry point for flow tracing from a symbol.
        
        Args:
            repository_id: Repository to trace in
            symbol_identifier: Qualified name or simple name of entry symbol
            max_depth: Maximum traversal depth (1-25)
            include_inferred: Whether to include STATIC_INFERRED relationships
            
        Returns:
            FlowTraceResponse with paths, boundaries, and evidence
        """
        start_time = time.monotonic()

        # Validate depth
        max_depth = min(max(max_depth, 1), self.MAX_DEPTH)

        # Resolve entry symbol
        entry_symbol_ids = self._resolve_symbol(repository_id, symbol_identifier)

        if not entry_symbol_ids:
            logger.warning(f"No symbols found for entry: {symbol_identifier}")
            return FlowTraceResponse(
                target=FlowTarget(type=FlowTargetType.SYMBOL, identifier=symbol_identifier),
                paths=[],
                blast_radius=FlowBlastRadius(),
                evidence=FlowEvidenceSummary(
                    total_edges=0, verified_edges=0, inferred_edges=0,
                    ambiguous_edges=0, unresolved_edges=0, boundaries=0
                ),
                boundaries=[],
                message="No verified repository symbols were found for entry point."
            )

        # Initialize reverse index (reusing for forward callees lookup)
        self.repository_id = repository_id
        self.reverse_index = impact_reverse_index_factory.get_index(self.db, repository_id)

        # Build flow paths using forward traversal
        all_paths: list[FlowPath] = []
        all_boundaries: list[FlowBoundary] = []

        for entry_id in entry_symbol_ids:
            paths, boundaries = self._trace_forward(
                entry_id=entry_id,
                max_depth=max_depth,
                include_inferred=include_inferred,
            )
            all_paths.extend(paths)
            all_boundaries.extend(boundaries)

        # Deduplicate paths (same sequence of symbol_ids)
        unique_paths = self._deduplicate_paths(all_paths)

        # Build blast radius and evidence summary
        blast_radius = self._calculate_blast_radius(unique_paths)
        evidence_summary = self._calculate_evidence_summary(unique_paths, all_boundaries)

        elapsed = (time.monotonic() - start_time) * 1000
        logger.info(
            f"Flow trace for {symbol_identifier} in repo {repository_id} "
            f"completed in {elapsed:.2f}ms: {len(unique_paths)} paths, "
            f"{blast_radius.total_symbols} symbols, {evidence_summary.total_edges} edges"
        )

        return FlowTraceResponse(
            target=FlowTarget(type=FlowTargetType.SYMBOL, identifier=symbol_identifier),
            paths=unique_paths,
            blast_radius=blast_radius,
            evidence=evidence_summary,
            boundaries=all_boundaries,
            message=None if unique_paths else "No downstream CALLS edges found from entry point."
        )

    def trace_from_api(
        self,
        repository_id: str,
        method: str,
        path: str,
        max_depth: int = 10,
        include_inferred: bool = False,
    ) -> FlowTraceResponse:
        """
        Trace flow from an API endpoint via HANDLES -> handler -> CALLS chain.
        
        Args:
            repository_id: Repository to trace in
            method: HTTP method (GET, POST, etc.)
            path: API path (e.g., /login)
            max_depth: Maximum traversal depth (1-25)
            include_inferred: Whether to include STATIC_INFERRED relationships
        """
        start_time = time.monotonic()
        max_depth = min(max(max_depth, 1), self.MAX_DEPTH)

        # Resolve API endpoint to handler symbol via HANDLES
        handler_symbol_ids = self._resolve_api_endpoint(repository_id, method, path)

        if not handler_symbol_ids:
            logger.warning(f"No handler found for API endpoint: {method} {path}")
            return FlowTraceResponse(
                target=FlowTarget(type=FlowTargetType.API_ENDPOINT, identifier=f"{method} {path}"),
                paths=[],
                blast_radius=FlowBlastRadius(),
                evidence=FlowEvidenceSummary(
                    total_edges=0, verified_edges=0, inferred_edges=0,
                    ambiguous_edges=0, unresolved_edges=0, boundaries=0
                ),
                boundaries=[],
                message="No verified HANDLES relationship found for API endpoint."
            )

        # Initialize reverse index
        self.repository_id = repository_id
        self.reverse_index = impact_reverse_index_factory.get_index(self.db, repository_id)

        # Trace from each handler
        all_paths: list[FlowPath] = []
        all_boundaries: list[FlowBoundary] = []

        for handler_id in handler_symbol_ids:
            # Start with the HANDLES edge as the first segment
            handler_symbol = self._get_symbol(handler_id)
            if not handler_symbol:
                continue

            # Find the HANDLES edge from API to handler
            handles_edges = self._get_handles_edges_for_handler(handler_id)
            for handles_edge in handles_edges:
                # Look up file paths for the HANDLES edge
                source_symbol = self._get_symbol(handles_edge.source_id)
                target_symbol = self._get_symbol(handles_edge.target_id)
                source_file = self._get_file(source_symbol.file_id) if source_symbol else None
                target_file = self._get_file(target_symbol.file_id) if target_symbol else None
                source_file_path = source_file.path if source_file else ""
                target_file_path = target_file.path if target_file else ""

                # Trace forward from handler
                paths, boundaries = self._trace_forward(
                    entry_id=handler_id,
                    max_depth=max_depth - 1,  # Account for HANDLES hop
                    include_inferred=include_inferred,
                )

                # Prepend the API -> handler segment to each path
                for flow_path in paths:
                    # Add HANDLES segment at the beginning
                    api_segment = FlowPathSegment(
                        symbol=f"{method} {path}",
                        file=source_file_path,
                        line=handles_edge.source_line,
                        relationship=FlowRelationshipType.HANDLES,
                        status=FlowRelationshipStatus.STATIC_VERIFIED,
                    )
                    api_edge = FlowEdge(
                        source_symbol_id=handles_edge.source_id,
                        target_symbol_id=handles_edge.target_id,
                        source_symbol=f"{method} {path}",
                        target_symbol=handler_symbol.name,
                        relationship=FlowRelationshipType.HANDLES,
                        status=FlowRelationshipStatus.STATIC_VERIFIED,
                        basis=handles_edge.basis,
                        source_file=source_file_path,
                        source_line=handles_edge.source_line,
                        target_file=target_file_path,
                        target_line=handles_edge.target_line,
                    )
                    flow_path.segments.insert(0, api_segment)
                    flow_path.edges.insert(0, api_edge)
                    flow_path.distance += 1

                all_paths.extend(paths)
                all_boundaries.extend(boundaries)

        unique_paths = self._deduplicate_paths(all_paths)
        blast_radius = self._calculate_blast_radius(unique_paths)
        evidence_summary = self._calculate_evidence_summary(unique_paths, all_boundaries)

        elapsed = (time.monotonic() - start_time) * 1000
        logger.info(
            f"API flow trace for {method} {path} in repo {repository_id} "
            f"completed in {elapsed:.2f}ms: {len(unique_paths)} paths"
        )

        return FlowTraceResponse(
            target=FlowTarget(type=FlowTargetType.API_ENDPOINT, identifier=f"{method} {path}"),
            paths=unique_paths,
            blast_radius=blast_radius,
            evidence=evidence_summary,
            boundaries=all_boundaries,
            message=None if unique_paths else "No downstream CALLS edges found from API handler."
        )

    def _trace_forward(
        self,
        entry_id: str,
        max_depth: int,
        include_inferred: bool,
    ) -> tuple[list[FlowPath], list[FlowBoundary]]:
        """
        Forward CALLS traversal from entry symbol.
        
        Returns:
            (paths, boundaries)
        """
        if not self.reverse_index:
            return [], []

        paths: list[FlowPath] = []
        boundaries: list[FlowBoundary] = []

        # BFS queue: (symbol_id, distance, path_edges)
        queue = deque([TraversalNode(entry_id, 0, [])])
        visited: dict[str, int] = {entry_id: 0}  # symbol_id -> min distance seen

        while queue:
            node = queue.popleft()

            # Check depth limit
            if node.distance >= max_depth:
                if node.path_edges:
                    paths.append(self._build_flow_path(node.path_edges))
                    # Add MAX_DEPTH boundary
                    last_edge = node.path_edges[-1]
                    boundaries.append(FlowBoundary(
                        type=FlowBoundaryType.MAX_DEPTH,
                        symbol_id=last_edge.target_symbol_id,
                        symbol=last_edge.target_symbol,
                        reason=f"Max depth ({max_depth}) reached"
                    ))
                continue

            # Get verified callees
            callees = self._get_callees_with_metadata(node.symbol_id, include_inferred)

            if not callees:
                # Terminal node - no downstream CALLS
                if node.path_edges:
                    paths.append(self._build_flow_path(node.path_edges))
                    last_edge = node.path_edges[-1]
                    boundaries.append(FlowBoundary(
                        type=FlowBoundaryType.TERMINAL,
                        symbol_id=last_edge.target_symbol_id,
                        symbol=last_edge.target_symbol,
                        reason="No downstream CALLS edges"
                    ))
                elif node.distance == 0:
                    # Entry point has no callees at all
                    entry_symbol = self._get_symbol(entry_id)
                    if entry_symbol:
                        boundaries.append(FlowBoundary(
                            type=FlowBoundaryType.TERMINAL,
                            symbol_id=entry_id,
                            symbol=entry_symbol.name,
                            reason="Entry point has no downstream CALLS edges"
                        ))
                continue

            # Process each callee
            for callee_id, edge_data in callees:
                # Check for cycles
                if callee_id in visited and visited[callee_id] <= node.distance:
                    # Cycle detected
                    if node.path_edges:
                        paths.append(self._build_flow_path(node.path_edges))
                        boundaries.append(FlowBoundary(
                            type=FlowBoundaryType.RECURSION if callee_id == entry_id else FlowBoundaryType.AMBIGUOUS,
                            symbol_id=callee_id,
                            symbol=edge_data.target_symbol if hasattr(edge_data, 'target_symbol') else "unknown",
                            reason="Cycle detected" if callee_id != entry_id else "Recursion detected"
                        ))
                    continue

                # Build edge from edge_data
                flow_edge = self._build_flow_edge(node.symbol_id, callee_id, edge_data)
                
                # Check edge status for boundaries
                if edge_data.status == FlowRelationshipStatus.AMBIGUOUS.value:
                    boundaries.append(FlowBoundary(
                        type=FlowBoundaryType.AMBIGUOUS,
                        symbol_id=callee_id,
                        symbol=flow_edge.target_symbol,
                        reason="Ambiguous dispatch target"
                    ))
                elif edge_data.status == FlowRelationshipStatus.UNRESOLVED.value:
                    boundaries.append(FlowBoundary(
                        type=FlowBoundaryType.UNRESOLVED,
                        symbol_id=callee_id,
                        symbol=flow_edge.target_symbol,
                        reason="Unresolved call target"
                    ))

                # Check for external boundary (external library calls)
                if self._is_external_boundary(callee_id, edge_data):
                    if node.path_edges:
                        paths.append(self._build_flow_path(node.path_edges + [flow_edge]))
                    else:
                        # Direct external call from entry
                        paths.append(self._build_flow_path([flow_edge]))
                    boundaries.append(FlowBoundary(
                        type=FlowBoundaryType.EXTERNAL,
                        symbol_id=callee_id,
                        symbol=flow_edge.target_symbol,
                        reason="External library boundary"
                    ))
                    continue

                new_path = node.path_edges + [flow_edge]
                new_distance = node.distance + 1

                # Update visited with minimum distance
                if callee_id not in visited or new_distance < visited[callee_id]:
                    visited[callee_id] = new_distance
                    queue.append(TraversalNode(callee_id, new_distance, new_path))

        return paths, boundaries

    def _get_callees_with_metadata(
        self,
        symbol_id: str,
        include_inferred: bool,
    ) -> list[tuple[str, ImpactEdgeData]]:
        """Get verified callees of a symbol with their edge metadata."""
        if not self.reverse_index:
            return []

        # Use the forward adjacency list from ImpactReverseIndex
        callees = self.reverse_index.get_callees(symbol_id)
        result = []

        for callee_id in callees:
            edge_data = self.reverse_index.get_edge_data(symbol_id, callee_id, "CALLS")
            if edge_data:
                if not include_inferred and edge_data.status != FlowRelationshipStatus.STATIC_VERIFIED.value:
                    continue
                result.append((callee_id, edge_data))

        return result

    def _get_handles_edges_for_handler(self, handler_id: str) -> list[ImpactEdgeData]:
        """Get HANDLES edges pointing to this handler symbol."""
        if not self.repository_id:
            return []

        handles_edges = self.db.scalars(
            select(SymbolEdge).where(
                SymbolEdge.repository_id == self.repository_id,
                SymbolEdge.edge_type == "HANDLES",
                SymbolEdge.target_symbol_id == handler_id,
                SymbolEdge.verified == True,
            )
        ).all()

        result = []
        for edge in handles_edges:
            result.append(ImpactEdgeData(
                source_id=edge.source_symbol_id,
                target_id=edge.target_symbol_id,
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
            ))
        return result

    def _resolve_symbol(self, repository_id: str, identifier: str) -> list[str]:
        """Resolve symbol identifier to symbol IDs (exact, bare name, or qualified suffix)."""
        symbols = self.db.scalars(
            select(Symbol).where(
                Symbol.repository_id == repository_id,
                (Symbol.qualified_name == identifier) | (Symbol.name == identifier)
            )
        ).all()
        if symbols:
            return [s.id for s in symbols]
        if "." in identifier:
            suffix = f".{identifier}"
            suffix_matches = self.db.scalars(
                select(Symbol).where(
                    Symbol.repository_id == repository_id,
                    Symbol.qualified_name.endswith(suffix),
                )
            ).all()
            if suffix_matches:
                return [s.id for s in suffix_matches]
            owner, method = identifier.rsplit(".", 1)
            owner_short = owner.rsplit(".", 1)[-1]
            candidates = self.db.scalars(
                select(Symbol).where(
                    Symbol.repository_id == repository_id,
                    Symbol.name == method,
                )
            ).all()
            scoped = [
                s for s in candidates
                if s.qualified_name
                and (
                    s.qualified_name == f"{owner_short}.{method}"
                    or s.qualified_name.endswith(f".{owner_short}.{method}")
                    or s.qualified_name.endswith(f"/{owner_short}.{method}")
                )
            ]
            if scoped:
                return [s.id for s in scoped]
        return []

    def _resolve_api_endpoint(
        self,
        repository_id: str,
        method: str,
        path: str,
    ) -> list[str]:
        """Resolve API endpoint to handler symbol via HANDLES relationship."""
        return self.graph_service._resolve_api_endpoint(repository_id, f"{method} {path}")

    def _get_symbol(self, symbol_id: str) -> Symbol | None:
        """Get symbol from cache or database."""
        if symbol_id in self._symbol_cache:
            return self._symbol_cache[symbol_id]
        symbol = self.db.get(Symbol, symbol_id)
        if symbol:
            self._symbol_cache[symbol_id] = symbol
        return symbol

    def _get_file(self, file_id: str) -> File | None:
        """Get file from cache or database."""
        if file_id in self._file_cache:
            return self._file_cache[file_id]
        file = self.db.get(File, file_id)
        if file:
            self._file_cache[file_id] = file
        return file

    def _build_flow_edge(
        self,
        source_id: str,
        target_id: str,
        edge_data: ImpactEdgeData,
    ) -> FlowEdge:
        """Build FlowEdge from ImpactEdgeData."""
        source_symbol = self._get_symbol(source_id)
        target_symbol = self._get_symbol(target_id)
        source_file = self._get_file(edge_data.source_id) if hasattr(edge_data, 'source_id') else None
        target_file = self._get_file(edge_data.target_id) if hasattr(edge_data, 'target_id') else None

        # Get file paths
        source_file_path = ""
        target_file_path = ""
        
        # We need to get file info from the edge_data which has source/target file ids
        # For CALLS edges, the source_symbol_id is the caller's file
        if source_symbol:
            source_file_obj = self._get_file(source_symbol.file_id)
            source_file_path = source_file_obj.path if source_file_obj else ""
        if target_symbol:
            target_file_obj = self._get_file(target_symbol.file_id)
            target_file_path = target_file_obj.path if target_file_obj else ""

        return FlowEdge(
            source_symbol_id=source_id,
            target_symbol_id=target_id,
            source_symbol=source_symbol.name if source_symbol else "unknown",
            target_symbol=target_symbol.name if target_symbol else "unknown",
            relationship=FlowRelationshipType.CALLS,
            status=FlowRelationshipStatus(edge_data.status),
            basis=edge_data.basis,
            source_file=source_file_path,
            source_line=edge_data.source_line,
            target_file=target_file_path,
            target_line=edge_data.target_line,
        )

    def _build_flow_path(self, edges: list[FlowEdge]) -> FlowPath:
        """Build FlowPath from list of edges."""
        if not edges:
            return FlowPath(segments=[], edges=[], distance=0)

        segments: list[FlowPathSegment] = []

        # Add source of first edge
        first_edge = edges[0]
        segments.append(FlowPathSegment(
            symbol=first_edge.source_symbol,
            file=first_edge.source_file,
            line=first_edge.source_line,
        ))

        # Add each edge as a segment
        for edge in edges:
            segments.append(FlowPathSegment(
                symbol=edge.target_symbol,
                file=edge.target_file,
                line=edge.target_line,
                relationship=edge.relationship,
                status=edge.status,
            ))

        return FlowPath(
            segments=segments,
            edges=edges,
            distance=len(edges),
        )

    def _is_external_boundary(self, symbol_id: str, edge_data: ImpactEdgeData) -> bool:
        """Check if a call target is an external boundary."""
        target_symbol = self._get_symbol(symbol_id)
        if not target_symbol:
            return True  # Unknown symbol = external

        # Check if target is in a vendor/generated file
        target_file = self._get_file(target_symbol.file_id)
        if target_file and (target_file.is_vendor or target_file.is_generated):
            return True

        # Check if qualified_name suggests external library
        if target_symbol.qualified_name:
            external_prefixes = (
                "java.", "javax.", "jakarta.", "android.", "kotlin.", "scala.",
                "org.w3c.", "org.xml.", "org.ietf.", "org.omg.",
                "sun.", "jdk.", "com.sun.", "com.oracle.",
                "os.", "sys.", "re.", "json.", "math.", "datetime.", "pathlib.",
                "typing.", "collections.", "itertools.", "functools.", "operator.",
                "logging.", "warnings.", "threading.", "multiprocessing.", "subprocess.",
                "socket.", "http.", "urllib.", "email.", "html.", "xml.", "csv.",
                "sqlite3.", "hashlib.", "hmac.", "secrets.", "base64.", "struct.",
                "array.", "queue.", "heapq.", "bisect.", "weakref.", "gc.", "inspect.",
                "ast.", "dis.", "traceback.", "pprint.", "textwrap.",
                "fastapi.", "flask.", "django.", "starlette.", "uvicorn.", "gunicorn.",
                "sqlalchemy.", "alembic.", "pydantic.", "celery.", "redis.", "aioredis.",
                "requests.", "httpx.", "aiohttp.", "boto3.", "botocore.", "google.",
                "numpy.", "pandas.", "scipy.", "sklearn.", "torch.", "tensorflow.",
                "pytest.", "unittest.", "mock.", "faker.",
                "react.", "vue.", "angular.", "next.", "nuxt.", "express.", "koa.", "hapi.",
                "lodash.", "axios.", "fetch.", "moment.", "dayjs.", "uuid.", "dotenv.",
                "webpack.", "vite.", "rollup.", "babel.", "typescript.",
                "fmt.", "log.", "net.", "io.", "os.", "path.", "strings.", "strconv.",
                "encoding.", "errors.", "context.", "sync.", "atomic.", "runtime.",
            )
            if any(target_symbol.qualified_name.startswith(p) for p in external_prefixes):
                return True

        return False

    def _deduplicate_paths(self, paths: list[FlowPath]) -> list[FlowPath]:
        """Deduplicate paths by their symbol sequence."""
        seen: set[tuple[str, ...]] = set()
        unique: list[FlowPath] = []

        for path in paths:
            # Create key from symbol sequence
            key = tuple(seg.symbol for seg in path.segments)
            if key not in seen:
                seen.add(key)
                unique.append(path)

        return unique

    def _calculate_blast_radius(self, paths: list[FlowPath]) -> FlowBlastRadius:
        """Calculate blast radius summary."""
        all_symbols: set[str] = set()
        all_files: set[str] = set()
        max_depth = 0
        branch_count = 0

        for path in paths:
            max_depth = max(max_depth, path.distance)
            for seg in path.segments:
                all_symbols.add(seg.symbol)
                if seg.file:
                    all_files.add(seg.file)
            # Count branches (where a node has multiple outgoing edges)
            # Simplified: count edges beyond linear chain
            if path.distance > 1:
                branch_count += 1

        return FlowBlastRadius(
            total_symbols=len(all_symbols),
            unique_files=len(all_files),
            max_depth_reached=max_depth,
            branches=branch_count,
        )

    def _calculate_evidence_summary(
        self,
        paths: list[FlowPath],
        boundaries: list[FlowBoundary],
    ) -> FlowEvidenceSummary:
        """Calculate evidence quality summary."""
        total_edges = 0
        verified = 0
        inferred = 0
        ambiguous = 0
        unresolved = 0

        for path in paths:
            for edge in path.edges:
                total_edges += 1
                if edge.status == FlowRelationshipStatus.STATIC_VERIFIED:
                    verified += 1
                elif edge.status == FlowRelationshipStatus.STATIC_INFERRED:
                    inferred += 1
                elif edge.status == FlowRelationshipStatus.AMBIGUOUS:
                    ambiguous += 1
                elif edge.status == FlowRelationshipStatus.UNRESOLVED:
                    unresolved += 1

        return FlowEvidenceSummary(
            total_edges=total_edges,
            verified_edges=verified,
            inferred_edges=inferred,
            ambiguous_edges=ambiguous,
            unresolved_edges=unresolved,
            boundaries=len(boundaries),
        )


def trace_flow(
    db: Session,
    repository_id: str,
    target: FlowTarget,
    max_depth: int = 10,
    include_inferred: bool = False,
) -> FlowTraceResponse:
    """Convenience function for pipeline integration."""
    tracer = FlowTracer(db)

    if target.type == FlowTargetType.SYMBOL:
        return tracer.trace_from_symbol(
            repository_id=repository_id,
            symbol_identifier=target.identifier,
            max_depth=max_depth,
            include_inferred=include_inferred,
        )
    elif target.type == FlowTargetType.API_ENDPOINT:
        # Parse "METHOD /path" format
        parts = target.identifier.strip().split()
        if len(parts) != 2:
            return FlowTraceResponse(
                target=target,
                paths=[],
                blast_radius=FlowBlastRadius(),
                evidence=FlowEvidenceSummary(
                    total_edges=0, verified_edges=0, inferred_edges=0,
                    ambiguous_edges=0, unresolved_edges=0, boundaries=0
                ),
                boundaries=[],
                message="Invalid API endpoint format. Use 'METHOD /path'."
            )
        method, path = parts
        return tracer.trace_from_api(
            repository_id=repository_id,
            method=method,
            path=path,
            max_depth=max_depth,
            include_inferred=include_inferred,
        )
    elif target.type == FlowTargetType.FILE:
        # For file targets, trace from all symbols in the file
        # This is a simplified implementation
        return FlowTraceResponse(
            target=target,
            paths=[],
            blast_radius=FlowBlastRadius(),
            evidence=FlowEvidenceSummary(
                total_edges=0, verified_edges=0, inferred_edges=0,
                ambiguous_edges=0, unresolved_edges=0, boundaries=0
            ),
            boundaries=[],
            message="FILE target type not yet implemented. Use SYMBOL or API_ENDPOINT."
        )

    return FlowTraceResponse(
        target=target,
        paths=[],
        blast_radius=FlowBlastRadius(),
        evidence=FlowEvidenceSummary(
            total_edges=0, verified_edges=0, inferred_edges=0,
            ambiguous_edges=0, unresolved_edges=0, boundaries=0
        ),
        boundaries=[],
        message="Unknown target type."
    )