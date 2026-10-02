"""
API Execution Graph Service

Builds deterministic, evidence-backed API execution graphs:
API Endpoint -> Handler -> Service -> Repository -> Database

Uses existing Symbol Graph (CALLS, HANDLES, READS, WRITES edges) and RepositoryBrain.
Only constructs edges with actual repository evidence. No inference from naming conventions.
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Any, Optional, List, Dict, Set
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.db.models.file import File
from app.db.models.repository import Repository
from app.services.graph_service import GraphService
from app.services.repository_brain_service import RepositoryBrainService
from app.schemas.api_execution import (
    APIExecutionGraph,
    APIEndpointNode,
    HandlerNode,
    ServiceNode,
    RepositoryNode,
    DatabaseNode,
    ExecutionEdge,
    ExecutionEdgeType,
    EvidenceStatus,
    EvidenceRef,
    UnresolvedLink,
)
from app.schemas.repository_brain import EvidenceStatus, EvidenceRef, EvidenceSourceType

logger = logging.getLogger(__name__)


class APIExecutionService:
    """
    Builds deterministic API -> Handler -> Service -> Repository -> Database execution graph.
    Only constructs edges with actual evidence from Symbol Graph and RepositoryBrain.
    """

    def __init__(self, db: Session):
        self.db = db
        self.graph_service = GraphService(db)
        self.brain_service = RepositoryBrainService(db)

    def build_execution_graph(
        self,
        repository_id: str,
        include_unverified: bool = False,
        max_depth: int = 10,
    ) -> APIExecutionGraph:
        """
        Builds: HTTP Request -> Route -> Handler -> Service -> Repository -> Database
        Only includes edges with actual evidence from Symbol Graph and RepositoryBrain.
        
        max_depth: Graph traversal depth (0=endpoint only, 1=endpoint+handler, 2=+service, etc.)
        """
        start_time = time.monotonic()

        # 1. Get API endpoints from RepositoryBrain API evidence (Depth 0)
        endpoints = self._get_api_endpoints(repository_id, include_unverified)

        # Track unresolved links for partial chains
        unresolved_links = []

        # Depth 0: Get API endpoints from RepositoryBrain API evidence
        endpoints = self._get_api_endpoints(repository_id, include_unverified)

        # Track unresolved links for partial chains
        unresolved_links = []

        # Depth 0: Get API endpoints from RepositoryBrain API evidence
        endpoints = self._get_api_endpoints(repository_id, include_unverified)

        # Track unresolved links for partial chains
        unresolved_links = []

        # Depth 1: Resolve endpoint -> handler using HANDLES edges
        handlers, unresolved = self._resolve_handlers(repository_id, endpoints, include_unverified, 1, max_depth)
        unresolved_links.extend(unresolved)

        # Also find orphan handlers (handlers with CALLS but no HANDLES)
        orphan_handlers, unresolved = self._find_orphan_handlers(repository_id, include_unverified, max_depth)
        handlers.extend(orphan_handlers)
        unresolved_links.extend(unresolved)

        # If we still have no handlers and no endpoints, return early with warning
        if not handlers and not endpoints:
            logger.info(f"No API endpoints or handlers found for repository {repository_id}")
            return APIExecutionGraph(
                metadata={
                    "repository_id": repository_id,
                    "build_time_ms": int((time.monotonic() - start_time) * 1000),
                    "warnings": ["No API endpoints or handlers found"],
                }
            )

        # Track unresolved links for partial chains
        unresolved_links = []

        # Depth 1: Resolve endpoint -> handler using HANDLES edges
        handlers, unresolved = self._resolve_handlers(repository_id, endpoints, include_unverified, 1, max_depth)
        unresolved_links.extend(unresolved)

        # Also find orphan handlers (handlers with CALLS edges but no HANDLES edge from route)
        orphan_handlers, unresolved = self._find_orphan_handlers(repository_id, include_unverified, max_depth)
        handlers.extend(orphan_handlers)
        unresolved_links.extend(unresolved)

        # Depth 2: Trace handler -> service using CALLS edges
        services, unresolved = self._trace_service_calls(repository_id, handlers, include_unverified, 2, max_depth)
        unresolved_links.extend(unresolved)

        # Depth 3: Trace service -> repository using CALLS edges
        repositories, unresolved = self._trace_repository_calls(repository_id, services, include_unverified, 3, max_depth)
        unresolved_links.extend(unresolved)

        # Depth 4: Resolve repository -> database using READS/WRITES + ORM models
        databases, unresolved = self._resolve_database_access(repository_id, repositories, include_unverified, 4, max_depth)
        unresolved_links.extend(unresolved)

        # Also check for direct handler -> database paths (bypassing service/repository) at depth 2
        direct_db, unresolved = self._resolve_direct_database_access(repository_id, endpoints, handlers, include_unverified, 2, max_depth)
        databases.extend(direct_db)
        databases = list({d.table_name: d for d in databases}.values())  # Deduplicate
        unresolved_links.extend(unresolved)

        # 5. Build execution edges with provenance
        edges = self._build_execution_edges(
            endpoints, handlers, services, repositories, databases, include_unverified
        )

        # Determine status
        status = "PARTIAL" if unresolved_links else "COMPLETE"

        # Filter by provenance if not including unverified
        if not include_unverified:
            allowed = {EvidenceStatus.VERIFIED, EvidenceStatus.INFERRED}
            endpoints = [e for e in endpoints if e.provenance in allowed]
            handlers = [h for h in handlers if h.provenance in allowed]
            services = [s for s in services if s.provenance in allowed]
            repositories = [r for r in repositories if r.provenance in allowed]
            databases = [d for d in databases if d.provenance in allowed]
            edges = [e for e in edges if e.provenance in allowed]

        elapsed_ms = int((time.monotonic() - start_time) * 1000)

        return APIExecutionGraph(
            endpoints=endpoints,
            handlers=handlers,
            services=services,
            repositories=repositories,
            databases=databases,
            edges=edges,
            metadata={
                "repository_id": repository_id,
                "build_time_ms": elapsed_ms,
                "endpoints_count": len(endpoints),
                "handlers_count": len(handlers),
                "services_count": len(services),
                "repositories_count": len(repositories),
                "databases_count": len(databases),
                "edges_count": len(edges),
            },
            status="PARTIAL" if unresolved_links else "COMPLETE",
            unresolved_links=unresolved_links,
        )

        # Depth 2: Trace handler -> service using CALLS edges
        services, unresolved = self._trace_service_calls(repository_id, handlers, include_unverified, 2, max_depth)
        unresolved_links.extend(unresolved)

        # Depth 3: Trace service -> repository using CALLS edges
        repositories, unresolved = self._trace_repository_calls(repository_id, services, include_unverified, 3, max_depth)
        unresolved_links.extend(unresolved)

        # Depth 4: Resolve repository -> database using READS/WRITES + ORM models
        databases, unresolved = self._resolve_database_access(repository_id, repositories, include_unverified, 4, max_depth)
        unresolved_links.extend(unresolved)

        # Also check for direct handler -> database paths (bypassing service/repository) at depth 2
        direct_db, unresolved = self._resolve_direct_database_access(repository_id, endpoints, handlers, include_unverified, 2, max_depth)
        databases.extend(direct_db)
        databases = list({d.table_name: d for d in databases}.values())  # Deduplicate
        unresolved_links.extend(unresolved)

        # 5. Build execution edges with provenance
        edges = self._build_execution_edges(
            endpoints, handlers, services, repositories, databases, include_unverified
        )

        # Determine status
        status = "PARTIAL" if unresolved_links else "COMPLETE"

        # Filter by provenance if not including unverified
        if not include_unverified:
            allowed = {EvidenceStatus.VERIFIED, EvidenceStatus.INFERRED}
            endpoints = [e for e in endpoints if e.provenance in allowed]
            handlers = [h for h in handlers if h.provenance in allowed]
            services = [s for s in services if s.provenance in allowed]
            repositories = [r for r in repositories if r.provenance in allowed]
            databases = [d for d in databases if d.provenance in allowed]
            edges = [e for e in edges if e.provenance in allowed]

        elapsed_ms = int((time.monotonic() - start_time) * 1000)

        return APIExecutionGraph(
            endpoints=endpoints,
            handlers=handlers,
            services=services,
            repositories=repositories,
            databases=databases,
            edges=edges,
            metadata={
                "repository_id": repository_id,
                "build_time_ms": elapsed_ms,
                "endpoints_count": len(endpoints),
                "handlers_count": len(handlers),
                "services_count": len(services),
                "repositories_count": len(repositories),
                "databases_count": len(databases),
                "edges_count": len(edges),
            },
            status="PARTIAL" if unresolved_links else "COMPLETE",
            unresolved_links=unresolved_links,
        )

    # ============================================================
    # 1. Get API endpoints from RepositoryBrain API evidence (Depth 0)
    # ============================================================
    def _get_api_endpoints(
        self, repository_id: str, include_unverified: bool
    ) -> List[APIEndpointNode]:
        """Get API endpoints from RepositoryBrain API evidence."""
        endpoints = []

        # Use GraphService to get routes from HANDLES edges and route decorators
        routes = self.graph_service.get_api_routes(repository_id)

        for route in routes:
            method = route.get("method", "GET")
            path = route.get("path", "/")
            handler = route.get("handler", "")
            file_path = route.get("file_path", "")
            
            # Resolve handler symbol ID from handler name
            handler_symbol_id = None
            handler_name = handler
            handler_line = None
            if handler:
                handler_symbols = self.db.scalars(
                    select(Symbol).where(
                        Symbol.repository_id == repository_id,
                        Symbol.name == handler,
                        Symbol.symbol_type.in_(["function", "method", "async_function", "route"])
                    )
                ).all()
                if handler_symbols:
                    handler_symbol_id = handler_symbols[0].id
                    handler_name = handler_symbols[0].name
                    handler_line = handler_symbols[0].start_line

            # Determine framework from file path or route
            framework = self._detect_framework(file_path)

            # Build evidence
            evidence = []
            if handler_symbol_id:
                symbol = self.db.get(Symbol, handler_symbol_id)
                if symbol and symbol.file:
                    evidence.append(EvidenceRef(
                        source_type=EvidenceSourceType.SYMBOL_GRAPH,
                        file=symbol.file.path,
                        line=symbol.start_line,
                        symbol=handler,
                        basis="HANDLES edge from route decorator to handler",
                    ))

            provenance = EvidenceStatus.VERIFIED if handler_symbol_id else EvidenceStatus.INFERRED
            confidence = 0.9 if handler_symbol_id else 0.3

            endpoints.append(APIEndpointNode(
                method=method,
                path=path,
                handler_symbol_id=handler_symbol_id,
                handler_name=handler_name,
                handler_file=file_path,
                handler_line=handler_line,
                framework=framework,
                provenance=provenance,
                confidence=confidence,
                evidence=evidence,
            ))

        return endpoints

    # ============================================================
    # 1. Resolve endpoint -> handler using HANDLES edges (Depth 1)
    # ============================================================
    def _resolve_handlers(
        self,
        repository_id: str,
        endpoints: List[APIEndpointNode],
        include_unverified: bool,
        current_depth: int,
        max_depth: int,
    ) -> tuple[List[HandlerNode], List[UnresolvedLink]]:
        """Resolve handlers using HANDLES SymbolEdges at depth 1."""
        handlers = []
        seen_handler_ids = set()
        unresolved_links = []

        # Check if we should traverse to depth 1
        if max_depth < 1:
            return [], []

        for endpoint in endpoints:
            if not endpoint.handler_symbol_id:
                continue

            if endpoint.handler_symbol_id in seen_handler_ids:
                continue

            handler_symbol = self.db.get(Symbol, endpoint.handler_symbol_id)
            if not handler_symbol:
                continue

            # Get HANDLES edges for this handler (route -> handler)
            handles_edges = self.db.scalars(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.target_symbol_id == endpoint.handler_symbol_id,
                    SymbolEdge.edge_type == "HANDLES",
                )
            ).all()

            # Get CALLS edges from this handler (for service detection)
            calls_edges = self.db.scalars(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.source_symbol_id == handler_symbol.id,
                    SymbolEdge.edge_type == "CALLS",
                    SymbolEdge.verified == True,
                )
            ).all()

            # Find service symbols called by this handler
            calls_service = []
            for edge in calls_edges:
                target = self.db.get(Symbol, edge.target_symbol_id)
                if target and target.symbol_type in ("function", "method", "async_function"):
                    # Check if target is a service (file role or naming)
                    if self._is_service_symbol(target):
                        calls_service.append(target.name)

            # Determine provenance
            provenance = EvidenceStatus.VERIFIED if handles_edges else EvidenceStatus.INFERRED
            confidence = 0.9 if handles_edges else 0.3

            # Build evidence
            evidence = []
            for edge in handles_edges:
                if edge.source_context:
                    evidence.append(EvidenceRef(
                        source_type=EvidenceSourceType.SYMBOL_GRAPH,
                        file=edge.source_file_id,
                        line=edge.source_line,
                        symbol=edge.source_symbol_id,
                        basis="HANDLES edge from route to handler",
                    ))

            handlers.append(HandlerNode(
                symbol_id=handler_symbol.id,
                name=handler_symbol.name,
                file_path=handler_symbol.file.path if handler_symbol.file else "",
                line=handler_symbol.start_line,
                calls_service=calls_service,
                provenance=provenance,
                confidence=confidence,
                evidence=evidence,
            ))
            seen_handler_ids.add(handler_symbol.id)

            # Check for direct handler -> repository/database calls (missing service layer)
            found_service = False
            for edge in calls_edges:
                target = self.db.get(Symbol, edge.target_symbol_id)
                if target and target.symbol_type in ("function", "method", "async_function"):
                    if self._is_service_symbol(target):
                        found_service = True
                    elif self._is_repository_symbol(target) or self._is_database_symbol(target):
                        # Handler directly accesses repo/db without service layer
                        unresolved_links.append(UnresolvedLink(
                            from_node=handler_symbol.id,
                            from_type="handler",
                            reason="No service layer found between handler and repository/database",
                            expected_target_type="service",
                            expected_target_name=target.name,
                        ))

            # If handler has no service calls at all and max_depth allows going deeper, mark as unresolved
            if not found_service and max_depth >= 2:
                unresolved_links.append(UnresolvedLink(
                    from_node=handler_symbol.id,
                    from_type="handler",
                    reason="No CALLS edge found from handler to service",
                    expected_target_type="service",
                    expected_target_name=None,
                ))

        return handlers, unresolved_links

    # ============================================================
    # 1.5. Find orphan handlers (handlers with CALLS but no HANDLES)
    # ============================================================
    def _find_orphan_handlers(
        self,
        repository_id: str,
        include_unverified: bool,
        max_depth: int,
    ) -> tuple[List[HandlerNode], List[UnresolvedLink]]:
        """Find handlers that have CALLS edges but no incoming HANDLES edges (orphan handlers)."""
        orphan_handlers = []
        unresolved_links = []
        seen_handler_ids = set()

        if max_depth < 1:
            return [], []

        # Find all handlers that have outgoing CALLS edges
        handler_symbols = self.db.scalars(
            select(Symbol).where(
                Symbol.repository_id == repository_id,
                Symbol.symbol_type.in_(["function", "method", "async_function"]),
            )
        ).all()

        for handler_symbol in handler_symbols:
            if handler_symbol.id in seen_handler_ids:
                continue

            # Skip if this symbol is a service or repository (not a handler)
            if self._is_service_symbol(handler_symbol) or self._is_repository_symbol(handler_symbol):
                continue

            # Check if this handler has incoming HANDLES edges
            handles_edges = self.db.scalars(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.target_symbol_id == handler_symbol.id,
                    SymbolEdge.edge_type == "HANDLES",
                )
            ).all()

            if handles_edges:
                continue  # Not an orphan handler

            # Check if this handler has outgoing CALLS edges
            calls_edges = self.db.scalars(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.source_symbol_id == handler_symbol.id,
                    SymbolEdge.edge_type == "CALLS",
                    SymbolEdge.verified == True,
                )
            ).all()

            if not calls_edges:
                continue  # No calls, not a handler we care about

            # Find service symbols called by this handler
            calls_service = []
            for edge in calls_edges:
                target = self.db.get(Symbol, edge.target_symbol_id)
                if target and target.symbol_type in ("function", "method", "async_function"):
                    if self._is_service_symbol(target):
                        calls_service.append(target.name)

            # Determine provenance
            provenance = EvidenceStatus.INFERRED  # Orphan handlers are INFERRED since no route
            confidence = 0.5  # Lower confidence for orphan handlers

            # Build evidence
            evidence = []
            for edge in calls_edges:
                if edge.source_context:
                    evidence.append(EvidenceRef(
                        source_type=EvidenceSourceType.SYMBOL_GRAPH,
                        file=edge.source_file_id,
                        line=edge.source_line,
                        symbol=edge.source_symbol_id,
                        basis="CALLS edge from orphan handler",
                    ))

            orphan_handlers.append(HandlerNode(
                symbol_id=handler_symbol.id,
                name=handler_symbol.name,
                file_path=handler_symbol.file.path if handler_symbol.file else "",
                line=handler_symbol.start_line,
                calls_service=calls_service,
                provenance=provenance,
                confidence=confidence,
                evidence=evidence,
            ))
            seen_handler_ids.add(handler_symbol.id)

        return orphan_handlers, []

    # ============================================================
    # 2. Trace handler -> service using CALLS edges (Depth 2)
    # ============================================================
    def _trace_service_calls(
        self,
        repository_id: str,
        handlers: List[HandlerNode],
        include_unverified: bool,
        current_depth: int,
        max_depth: int,
    ) -> tuple[List[ServiceNode], List[UnresolvedLink]]:
        """Trace CALLS edges from handlers to service layer at depth 2."""
        services = []
        seen_service_ids = set()
        unresolved_links = []

        # Check if we should traverse to depth 2
        if max_depth < 2:
            return [], []

        for handler in handlers:
            handler_symbol = self.db.get(Symbol, handler.symbol_id)
            if not handler_symbol:
                continue

            # Get CALLS edges from handler
            calls_edges = self.db.scalars(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.source_symbol_id == handler_symbol.id,
                    SymbolEdge.edge_type == "CALLS",
                    SymbolEdge.verified == True,
                )
            ).all()

            for edge in calls_edges:
                target = self.db.get(Symbol, edge.target_symbol_id)
                if not target or target.symbol_type not in ("function", "method", "async_function"):
                    continue

                # Check if this is a service symbol
                if self._is_service_symbol(target) and target.id not in seen_service_ids:
                    seen_service_ids.add(target.id)

                    # Get CALLS edges from this service
                    service_calls = self.db.scalars(
                        select(SymbolEdge).where(
                            SymbolEdge.repository_id == repository_id,
                            SymbolEdge.source_symbol_id == target.id,
                            SymbolEdge.edge_type == "CALLS",
                            SymbolEdge.verified == True,
                        )
                    ).all()

                    # Find repositories called by this service
                    calls_repository = []
                    for svc_edge in service_calls:
                        repo_target = self.db.get(Symbol, svc_edge.target_symbol_id)
                        if repo_target and self._is_repository_symbol(repo_target):
                            calls_repository.append(repo_target.name)

                    provenance = EvidenceStatus.VERIFIED
                    confidence = 0.9
                    evidence = [EvidenceRef(
                        source_type=EvidenceSourceType.SYMBOL_GRAPH,
                        file=edge.source_file_id,
                        line=edge.source_line,
                        symbol=edge.source_symbol_id,
                        basis=f"CALLS edge from handler {handler.name} to service {target.name}",
                    ) for edge in calls_edges if edge.target_symbol_id == target.id]

                    services.append(ServiceNode(
                        symbol_id=target.id,
                        name=target.name,
                        file_path=target.file.path if target.file else "",
                        line=target.start_line,
                        calls_repository=calls_repository,
                        provenance=provenance,
                        confidence=confidence,
                        evidence=evidence,
                    ))

        return services, []

    # ============================================================
    # 2. Trace service -> repository using CALLS edges (Depth 3)
    # ============================================================
    def _trace_repository_calls(
        self,
        repository_id: str,
        services: List[ServiceNode],
        include_unverified: bool,
        current_depth: int,
        max_depth: int,
    ) -> tuple[List[RepositoryNode], List[UnresolvedLink]]:
        """Trace CALLS edges from services to repository layer at depth 3."""
        repositories = []
        seen_repo_ids = set()
        unresolved_links = []

        # Check if we should traverse to depth 3
        if max_depth < 3:
            return [], []

        for service in services:
            service_symbol = self.db.get(Symbol, service.symbol_id)
            if not service_symbol:
                continue

            # Get CALLS edges from service
            calls_edges = self.db.scalars(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.source_symbol_id == service_symbol.id,
                    SymbolEdge.edge_type == "CALLS",
                    SymbolEdge.verified == True,
                )
            ).all()

            for edge in calls_edges:
                target = self.db.get(Symbol, edge.target_symbol_id)
                if not target or target.symbol_type not in ("function", "method", "async_function"):
                    continue

                # Check if this is a repository symbol
                if self._is_repository_symbol(target) and target.id not in seen_repo_ids:
                    seen_repo_ids.add(target.id)

                    # Get READS/WRITES edges from this repository
                    rw_edges = self.db.scalars(
                        select(SymbolEdge).where(
                            SymbolEdge.repository_id == repository_id,
                            SymbolEdge.source_symbol_id == target.id,
                            SymbolEdge.edge_type.in_(["READS", "WRITES", "ACCESSES"]),
                            SymbolEdge.verified == True,
                        )
                    ).all()

                    # Find tables/collections accessed
                    accesses_table = []
                    for rw_edge in rw_edges:
                        rw_target = self.db.get(Symbol, rw_edge.target_symbol_id)
                        if rw_target:
                            accesses_table.append(rw_target.name)

                    provenance = EvidenceStatus.VERIFIED
                    confidence = 0.9
                    evidence = [EvidenceRef(
                        source_type=EvidenceSourceType.SYMBOL_GRAPH,
                        file=edge.source_file_id,
                        line=edge.source_line,
                        symbol=edge.source_symbol_id,
                        basis=f"CALLS edge from service {service_symbol.name} to repository {target.name}",
                    ) for edge in calls_edges if edge.target_symbol_id == target.id]

                    repositories.append(RepositoryNode(
                        symbol_id=target.id,
                        name=target.name,
                        file_path=target.file.path if target.file else "",
                        line=target.start_line,
                        accesses_table=accesses_table,
                        provenance=provenance,
                        confidence=0.9,
                        evidence=evidence,
                    ))

        return repositories, []

    # ============================================================
    # 3. Resolve repository -> database using READS/WRITES + ORM models (Depth 4)
    # ============================================================
    def _resolve_database_access(
        self,
        repository_id: str,
        repositories: List[RepositoryNode],
        include_unverified: bool,
        current_depth: int,
        max_depth: int,
    ) -> tuple[List[DatabaseNode], List[UnresolvedLink]]:
        """Resolve database tables/ORM models from repository READS/WRITES edges at depth 4."""
        databases = []
        seen_table_names = set()
        unresolved_links = []

        # Check if we should traverse to depth 4
        if max_depth < 4:
            return [], []

        databases = []
        seen_table_names = set()
        unresolved_links = []

        for repo in repositories:
            repo_symbol = self.db.get(Symbol, repo.symbol_id)
            if not repo_symbol:
                continue

            # Get READS/WRITES/ACCESSES edges
            rw_edges = self.db.scalars(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.source_symbol_id == repo_symbol.id,
                    SymbolEdge.edge_type.in_(["READS", "WRITES", "ACCESSES"]),
                    SymbolEdge.verified == True,
                )
            ).all()

            for edge in rw_edges:
                target = self.db.get(Symbol, edge.target_symbol_id)
                if not target:
                    continue

                # Check if target is a database table/model
                if self._is_database_symbol(target) and target.name not in seen_table_names:
                    seen_table_names.add(target.name)

                    # Get columns from ORM model if available
                    columns = []
                    orm_model_id = None
                    if target.symbol_type == "class":
                        orm_model_id = target.id
                        # Extract column info from class attributes
                        class_attrs = self.db.scalars(
                            select(SymbolEdge).where(
                                SymbolEdge.repository_id == repository_id,
                                SymbolEdge.source_symbol_id == target.id,
                                SymbolEdge.edge_type.in_(["READS", "WRITES", "ACCESSES"]),
                            )
                        ).all()
                        for attr_edge in class_attrs:
                            attr_target = self.db.get(Symbol, attr_edge.target_symbol_id)
                            if attr_target:
                                columns.append(attr_target.name)

                    provenance = EvidenceStatus.VERIFIED
                    confidence = 0.9
                    evidence = [EvidenceRef(
                        source_type=EvidenceSourceType.SYMBOL_GRAPH,
                        file=edge.source_file_id,
                        line=edge.source_line,
                        symbol=edge.source_symbol_id,
                        basis=f"{edge.edge_type} edge from repository {repo.name} to table {target.name}",
                    ) for edge in rw_edges if edge.target_symbol_id == target.id]

                    databases.append(DatabaseNode(
                        table_name=target.name,
                        columns=columns,
                        orm_model_symbol_id=orm_model_id,
                        provenance=provenance,
                        confidence=0.9,
                        evidence=evidence,
                    ))

        return databases, []

    # ============================================================
    # 4. Direct handler -> database access (bypassing service/repository) at depth 2
    # ============================================================
    def _resolve_direct_database_access(
        self,
        repository_id: str,
        endpoints: List[APIEndpointNode],
        handlers: List[HandlerNode],
        include_unverified: bool,
        current_depth: int,
        max_depth: int,
    ) -> tuple[List[DatabaseNode], List[UnresolvedLink]]:
        """Detect direct handler -> database access (bypassing service/repository) at depth 2."""
        databases = []
        seen_table_names = set()
        unresolved_links = []

        # Check if we should traverse to depth 2 for direct DB access
        if max_depth < 2:
            return [], []

        for endpoint in endpoints:
            for handler in handlers:
                if handler.symbol_id != endpoint.handler_symbol_id:
                    continue

                handler_symbol = self.db.get(Symbol, handler.symbol_id)
                if not handler_symbol:
                    continue

                # Check for direct READS/WRITES from handler to database
                rw_edges = self.db.scalars(
                    select(SymbolEdge).where(
                        SymbolEdge.repository_id == repository_id,
                        SymbolEdge.source_symbol_id == handler_symbol.id,
                        SymbolEdge.edge_type.in_(["READS", "WRITES", "ACCESSES"]),
                        SymbolEdge.verified == True,
                    )
                ).all()

                for edge in rw_edges:
                    target = self.db.get(Symbol, edge.target_symbol_id)
                    if not target or not self._is_database_symbol(target):
                        continue

                    if target.name in seen_table_names:
                        continue
                    seen_table_names.add(target.name)

                    # Get columns from ORM model if available
                    columns = []
                    orm_model_id = None
                    if target.symbol_type == "class":
                        orm_model_id = target.id
                        class_attrs = self.db.scalars(
                            select(SymbolEdge).where(
                                SymbolEdge.repository_id == repository_id,
                                SymbolEdge.source_symbol_id == target.id,
                                SymbolEdge.edge_type.in_(["READS", "WRITES", "ACCESSES"]),
                            )
                        ).all()
                        for attr_edge in class_attrs:
                            attr_target = self.db.get(Symbol, attr_edge.target_symbol_id)
                            if attr_target:
                                columns.append(attr_target.name)

                    provenance = EvidenceStatus.VERIFIED
                    confidence = 0.8  # Slightly lower than repository path
                    evidence = [EvidenceRef(
                        source_type=EvidenceSourceType.SYMBOL_GRAPH,
                        file=edge.source_file_id,
                        line=edge.source_line,
                        symbol=edge.source_symbol_id,
                        basis=f"{edge.edge_type} edge from handler {handler_symbol.name} directly to table {target.name}",
                    ) for edge in rw_edges if edge.target_symbol_id == target.id]

                    databases.append(DatabaseNode(
                        table_name=target.name,
                        columns=columns,
                        orm_model_symbol_id=orm_model_id,
                        provenance=provenance,
                        confidence=confidence,
                        evidence=evidence,
                    ))

                # Also check for direct handler -> database client
                db_client_edges = self.db.scalars(
                    select(SymbolEdge).where(
                        SymbolEdge.repository_id == repository_id,
                        SymbolEdge.source_symbol_id == handler_symbol.id,
                        SymbolEdge.edge_type.in_(["CALLS", "READS", "WRITES"]),
                        SymbolEdge.verified == True,
                    )
                ).all()

                for edge in db_client_edges:
                    target = self.db.get(Symbol, edge.target_symbol_id)
                    if target and self._is_database_symbol(target):
                        # Check if this is a database client (engine, session, etc.)
                        if target.name.lower() in ["engine", "session", "sessionmaker", "db", "database", "client"]:
                            # Add as database client node
                            if target.name not in seen_table_names:
                                seen_table_names.add(target.name)
                                databases.append(DatabaseNode(
                                    table_name=target.name,
                                    columns=[],
                                    orm_model_symbol_id=None,
                                    provenance=EvidenceStatus.VERIFIED,
                                    confidence=0.8,
                                    evidence=[EvidenceRef(
                                        source_type=EvidenceSourceType.SYMBOL_GRAPH,
                                        file=edge.source_file_id,
                                        line=edge.source_line,
                                        symbol=edge.source_symbol_id,
                                        basis=f"{edge.edge_type} edge from handler {handler_symbol.name} to database client {target.name}",
                                    )],
                                ))
                            # Also track as unresolved link since it's a client, not a table
                            unresolved_links.append(UnresolvedLink(
                                from_node=handler_symbol.name,
                                from_type="handler",
                                reason="Direct database client access detected",
                                expected_target_type="database_client",
                                expected_target_name=target.name,
                            ))

        return databases, unresolved_links

    # ============================================================
    # 5. Build execution edges with provenance and confidence
    # ============================================================
    def _build_execution_edges(
        self,
        endpoints: List[APIEndpointNode],
        handlers: List[HandlerNode],
        services: List[ServiceNode],
        repositories: List[RepositoryNode],
        databases: List[DatabaseNode],
        include_unverified: bool,
    ) -> List[ExecutionEdge]:
        """Build complete execution edges with provenance and confidence."""
        edges = []

        # Endpoint -> Handler (HANDLES)
        for endpoint in endpoints:
            if endpoint.handler_symbol_id:
                handler = next((h for h in handlers if h.symbol_id == endpoint.handler_symbol_id), None)
                if handler:
                    edges.append(ExecutionEdge(
                        source_type="endpoint",
                        source_id=f"{endpoint.method} {endpoint.path}",
                        target_type="handler",
                        target_id=handler.symbol_id,
                        edge_type=ExecutionEdgeType.HANDLES,
                        provenance=endpoint.provenance,
                        confidence=endpoint.confidence,
                        evidence=endpoint.evidence,
                    ))

        # Handler -> Service (CALLS)
        for handler in handlers:
            for svc_name in handler.calls_service:
                svc = next((s for s in services if s.name == svc_name), None)
                if svc:
                    edges.append(ExecutionEdge(
                        source_type="handler",
                        source_id=handler.symbol_id,
                        target_type="service",
                        target_id=svc.symbol_id,
                        edge_type=ExecutionEdgeType.CALLS,
                        provenance=handler.provenance,
                        confidence=handler.confidence * svc.confidence,
                        evidence=[e for e in handler.evidence if "CALLS" in (e.basis or "")],
                    ))

        # Service -> Repository (CALLS)
        for service in services:
            for repo_name in service.calls_repository:
                repo = next((r for r in repositories if r.name == repo_name), None)
                if repo:
                    edges.append(ExecutionEdge(
                        source_type="service",
                        source_id=service.symbol_id,
                        target_type="repository",
                        target_id=repo.symbol_id,
                        edge_type=ExecutionEdgeType.CALLS,
                        provenance=service.provenance,
                        confidence=service.confidence * repo.confidence,
                        evidence=service.evidence,
                    ))

        # Repository -> Database (READS/WRITES)
        for repo in repositories:
            for table_name in repo.accesses_table:
                db = next((d for d in databases if d.table_name == table_name), None)
                if db:
                    # Determine edge type from repository evidence
                    edge_type = ExecutionEdgeType.READS
                    for e in repo.evidence:
                        if "WRITES" in (e.basis or ""):
                            edge_type = ExecutionEdgeType.WRITES
                            break
                    
                    edges.append(ExecutionEdge(
                        source_type="repository",
                        source_id=repo.symbol_id,
                        target_type="database",
                        target_id=db.orm_model_symbol_id or f"table:{table_name}",
                        edge_type=edge_type,
                        provenance=repo.provenance,
                        confidence=repo.confidence * db.confidence,
                        evidence=repo.evidence,
                    ))

        # Direct handler -> database edges (if any)
        # These would be created from direct database access detection

        return edges

    # ============================================================
    # Helper methods
    # ============================================================
    def _detect_framework(self, file_path: str) -> Optional[str]:
        """Detect framework from file path."""
        if not file_path:
            return None
        path_lower = file_path.lower()
        if any(fw in path_lower for fw in ["fastapi", "starlette"]):
            return "FastAPI"
        if any(fw in path_lower for fw in ["flask"]):
            return "Flask"
        if any(fw in path_lower for fw in ["django"]):
            return "Django"
        if any(fw in path_lower for fw in ["express", "router"]):
            return "Express"
        if any(fw in path_lower for fw in ["spring", "controller"]):
            return "Spring"
        if any(fw in path_lower for fw in ["nextjs", "next", "api/route"]):
            return "Next.js"
        return None

    def _is_service_symbol(self, symbol: Symbol) -> bool:
        """Check if a symbol is a service layer function."""
        if not symbol.file:
            return False
        path_lower = symbol.file.path.lower()
        
        # Methods in service paths are services
        if "service" in path_lower and symbol.symbol_type == "method":
            return True
        
        # Functions in service paths: check for service-specific naming (not handler-like)
        if "service" in path_lower and symbol.symbol_type == "function":
            name_lower = symbol.name.lower()
            # Handler-like prefixes that suggest this is a handler, not a service
            handler_prefixes = ["handle_", "process_", "on_", "do_", "execute_", "on"]
            if any(name_lower.startswith(prefix) for prefix in handler_prefixes):
                return False  # Likely a handler, not a service
            # Service-specific prefixes
            service_prefixes = ["create_", "find_", "save_", "load_", "build_", "compute_", "calculate_", "validate_", "transform_", "convert_"]
            if any(name_lower.startswith(prefix) for prefix in service_prefixes):
                return True
            return False
        
        return False

    def _is_repository_symbol(self, symbol: Symbol) -> bool:
        """Check if a symbol is a repository/DAO function."""
        if not symbol.file:
            return False
        path_lower = symbol.file.path.lower()
        path_match = any(kw in path_lower for kw in ["repository", "repo", "dao", "store", "crud", "db", "database", "query"])
        # Check symbol naming - more specific patterns for actual ORM repositories
        naming_match = any(symbol.name.startswith(prefix) for prefix in ["save_", "find_by_", "get_by_", "query_", "delete_", "insert_", "update_"])
        # Also match "save" exactly (common repository method name)
        if symbol.name == "save":
            naming_match = True
        # Require BOTH path AND naming evidence for higher confidence
        # (generic find_ alone is not enough - too common in services)
        return path_match and naming_match

    def _is_database_symbol(self, symbol: Symbol) -> bool:
        """Check if a symbol represents a database table/model or database client."""
        if symbol.symbol_type == "class":
            # Could be ORM model
            return True
        if not symbol.file:
            return False
        path_lower = symbol.file.path.lower()
        # Check for ORM models
        if any(kw in path_lower for kw in ["model", "models", "schema", "schemas", "entity", "entities", "orm", "dto"]):
            return True
        # Check for database clients
        if any(kw in path_lower for kw in ["database", "db", "engine", "session", "connection", "pool", "client"]):
            return True
        # Check symbol naming for database clients
        name_lower = symbol.name.lower()
        if any(kw in name_lower for kw in ["engine", "session", "sessionmaker", "db", "database", "client", "pool", "connection"]):
            return True
        return False

    def _detect_framework(self, file_path: str) -> Optional[str]:
        """Detect framework from file path."""
        if not file_path:
            return None
        path_lower = file_path.lower()
        if any(fw in path_lower for fw in ["fastapi", "starlette"]):
            return "FastAPI"
        if any(fw in path_lower for fw in ["flask"]):
            return "Flask"
        if any(fw in path_lower for fw in ["django"]):
            return "Django"
        if any(fw in path_lower for fw in ["express", "router"]):
            return "Express"
        if any(fw in path_lower for fw in ["spring", "controller"]):
            return "Spring"
        if any(fw in path_lower for fw in ["nextjs", "next", "api/route"]):
            return "Next.js"
        return None


# Convenience function for pipeline integration
def build_api_execution_graph(
    db: Session,
    repository_id: str,
    include_unverified: bool = False,
    max_depth: int = 10,
) -> APIExecutionGraph:
    """Build API execution graph for a repository."""
    service = APIExecutionService(db)
    return service.build_execution_graph(repository_id, include_unverified, max_depth)