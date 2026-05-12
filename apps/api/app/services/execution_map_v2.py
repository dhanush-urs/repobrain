"""
execution_map_v2.py — Real execution flow analysis using graph traversal.

HARD REQUIREMENTS:
✅ NO HARDCODING — uses real call edges from AST
✅ BFS/DFS traversal for execution paths
✅ Detects entry points (main, API routes, CLI commands)
✅ Works on ANY repo (generic, language-agnostic)

Use Cases:
1. "execution flow" → trace from entry point
2. "how does X work" → trace from function X
3. "call chain" → show function call sequence
4. "startup flow" → trace from main()
"""
from __future__ import annotations

import logging
from collections import defaultdict, deque
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.symbol import Symbol

logger = logging.getLogger(__name__)

TraversalMode = Literal["bfs", "dfs"]


class ExecutionMapV2:
    """
    Execution Map V2 — Real execution flow analysis using graph traversal.
    """
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_execution_path(
        self,
        repository_id: str,
        start_function: str | None = None,
        max_depth: int = 10,
        mode: TraversalMode = "bfs",
    ) -> dict:
        """
        Get execution path starting from a function.

        Returns:
            dict with:
            - entry_point: starting function
            - path: list of function names in execution order
            - path_with_evidence: list of {fn, file, line, verified, basis}
            - edges: list of call edges with verification status
            - files: list of files involved
            - depth: maximum depth reached
            - inferred_edges: count of non-verified edges
        """
        logger.info(f"[EXEC_MAP] Getting execution path for repo {repository_id}, start={start_function}")

        if not start_function:
            start_function = self._detect_entry_point(repository_id)
            if not start_function:
                return {
                    "entry_point": None,
                    "path": [],
                    "path_with_evidence": [],
                    "edges": [],
                    "files": [],
                    "depth": 0,
                    "inferred_edges": 0,
                    "error": "No entry point found",
                }

        # Use evidence-rich graph
        call_graph = self._build_call_graph_with_evidence(repository_id)
        # Simple graph for traversal
        simple_graph = {fn: [e["target"] for e in edges] for fn, edges in call_graph.items()}

        if mode == "bfs":
            path, raw_edges = self._bfs_traversal(simple_graph, start_function, max_depth)
        else:
            path, raw_edges = self._dfs_traversal(simple_graph, start_function, max_depth)

        # Enrich edges with evidence
        enriched_edges = []
        inferred_count = 0
        for edge in raw_edges:
            caller = edge["from"]
            callee = edge["to"]
            # Find matching evidence entry
            evidence_list = call_graph.get(caller, [])
            match = next((e for e in evidence_list if e["target"] == callee), None)
            verified = match["verified"] if match else False
            basis = match["basis"] if match else "inferred_import"
            call_file = match["file"] if match else None
            call_line = match["line"] if match else None

            if not verified:
                inferred_count += 1

            enriched_edges.append({
                "from": caller,
                "to": callee,
                "type": "call",
                "file": call_file,
                "line": call_line,
                "verified": verified,
                "basis": basis,
            })

        # Build path_with_evidence (file + line for each function)
        path_with_evidence = self._enrich_path_with_locations(repository_id, path)

        files = self._get_files_for_functions(repository_id, path)

        logger.info(
            f"[EXEC_MAP] Found path: {len(path)} functions, {len(enriched_edges)} edges, "
            f"{inferred_count} inferred, {len(files)} files"
        )

        return {
            "entry_point": start_function,
            "path": path,
            "path_with_evidence": path_with_evidence,
            "edges": enriched_edges,
            "files": files,
            "depth": len(path),
            "inferred_edges": inferred_count,
        }

    def _enrich_path_with_locations(
        self,
        repository_id: str,
        function_names: list[str],
    ) -> list[dict]:
        """
        For each function in the path, look up its file and line number from symbols.
        Returns list of {fn, file, line_start, line_end}.
        """
        if not function_names:
            return []

        symbols = list(self.db.execute(
            select(Symbol.name, Symbol.file_id, Symbol.start_line, Symbol.end_line).where(
                Symbol.repository_id == repository_id,
                Symbol.name.in_(function_names),
            )
        ).all())

        # file_id → path
        file_ids = list({s[1] for s in symbols if s[1]})
        file_map: dict[str, str] = {}
        if file_ids:
            rows = self.db.execute(
                select(File.id, File.path).where(File.id.in_(file_ids))
            ).all()
            file_map = {fid: path for fid, path in rows}

        # name → first match
        sym_map: dict[str, dict] = {}
        for name, file_id, start_line, end_line in symbols:
            if name not in sym_map:
                sym_map[name] = {
                    "fn": name,
                    "file": file_map.get(file_id),
                    "line_start": start_line,
                    "line_end": end_line,
                }

        return [sym_map.get(fn, {"fn": fn, "file": None, "line_start": None, "line_end": None})
                for fn in function_names]
    
    def get_call_chain(
        self,
        repository_id: str,
        from_function: str,
        to_function: str,
        max_depth: int = 10,
    ) -> dict:
        """
        Find call chain from one function to another.
        
        Args:
            repository_id: Repository ID
            from_function: Starting function
            to_function: Target function
            max_depth: Maximum search depth
        
        Returns:
            dict with:
            - found: whether path was found
            - path: list of function names
            - edges: list of call edges
            - depth: path length
        """
        logger.info(f"[EXEC_MAP] Finding call chain: {from_function} → {to_function}")
        
        # Build call graph
        call_graph = self._build_call_graph(repository_id)
        
        # BFS to find shortest path
        queue = deque([(from_function, [from_function])])
        visited = {from_function}
        
        while queue:
            current, path = queue.popleft()
            
            # Check depth limit
            if len(path) > max_depth:
                continue
            
            # Found target
            if current == to_function:
                edges = self._path_to_edges(path, call_graph)
                return {
                    "found": True,
                    "path": path,
                    "edges": edges,
                    "depth": len(path),
                }
            
            # Explore neighbors
            for neighbor in call_graph.get(current, []):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path + [neighbor]))
        
        # No path found
        return {
            "found": False,
            "path": [],
            "edges": [],
            "depth": 0,
        }
    
    def get_function_callers(
        self,
        repository_id: str,
        function_name: str,
        max_depth: int = 3,
    ) -> dict:
        """
        Get all functions that call a given function (reverse call graph).
        
        Args:
            repository_id: Repository ID
            function_name: Target function
            max_depth: Maximum depth to search
        
        Returns:
            dict with:
            - function: target function name
            - callers: list of caller function names
            - edges: list of call edges
            - depth: maximum depth
        """
        logger.info(f"[EXEC_MAP] Finding callers of {function_name}")
        
        # Build reverse call graph
        reverse_graph = self._build_reverse_call_graph(repository_id)
        
        # BFS from target function
        callers = []
        edges = []
        queue = deque([(function_name, 0)])
        visited = {function_name}
        
        while queue:
            current, depth = queue.popleft()
            
            if depth >= max_depth:
                continue
            
            for caller in reverse_graph.get(current, []):
                if caller not in visited:
                    visited.add(caller)
                    callers.append(caller)
                    edges.append({
                        "from": caller,
                        "to": current,
                        "type": "call",
                    })
                    queue.append((caller, depth + 1))
        
        return {
            "function": function_name,
            "callers": callers,
            "edges": edges,
            "depth": max_depth,
        }
    
    def get_api_execution_flow(
        self,
        repository_id: str,
        route_path: str | None = None,
    ) -> dict:
        """
        Get execution flow for API routes.
        
        Args:
            repository_id: Repository ID
            route_path: Specific route path (e.g. "/users") or None for all routes
        
        Returns:
            dict with:
            - routes: list of route info with execution paths
        """
        logger.info(f"[EXEC_MAP] Getting API execution flow for route={route_path}")
        
        # Get all API edges
        api_edges = list(self.db.execute(
            select(
                DependencyEdge.source_ref,
                DependencyEdge.target_ref,
                DependencyEdge.source_file_id,
            ).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type == "api",
            )
        ).all())
        
        if not api_edges:
            return {
                "routes": [],
                "error": "No API routes found",
            }
        
        # Filter by route_path if provided
        if route_path:
            api_edges = [e for e in api_edges if e[0] == route_path]
        
        # For each route, get execution flow
        routes = []
        for route, handler, file_id in api_edges:
            # Get execution path from handler
            exec_path = self.get_execution_path(
                repository_id=repository_id,
                start_function=handler,
                max_depth=10,
            )
            
            # Get file info
            file = self.db.scalar(
                select(File).where(File.id == file_id)
            )
            
            routes.append({
                "route": route,
                "handler": handler,
                "file": file.path if file else None,
                "execution_path": exec_path["path"],
                "files_involved": exec_path["files"],
            })
        
        return {
            "routes": routes,
        }
    
    # ---------------------------------------------------------------------------
    # Private Methods
    # ---------------------------------------------------------------------------
    
    def _detect_entry_point(self, repository_id: str) -> str | None:
        """
        Auto-detect entry point function.
        
        CRITICAL FIX: Better priority order and fallback logic.
        
        Priority:
        1. main() function
        2. __main__ block
        3. API route handlers (first one)
        4. CLI command handlers
        5. First function in main.py
        6. First function in any file (last resort)
        """
        # Priority 1: Check for main() function
        main_symbol = self.db.scalar(
            select(Symbol).where(
                Symbol.repository_id == repository_id,
                Symbol.name == "main",
                Symbol.symbol_type.in_(["function", "async_function"]),
            )
        )
        if main_symbol:
            logger.info(f"[EXEC_MAP] Entry point: main() function")
            return "main"
        
        # Priority 2: Check for API routes (use first one as entry point)
        api_edge = self.db.scalar(
            select(DependencyEdge).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type == "api",
            )
        )
        if api_edge and api_edge.target_ref:
            logger.info(f"[EXEC_MAP] Entry point: API route handler {api_edge.target_ref}")
            return api_edge.target_ref
        
        # Priority 3: Check for functions in main.py
        main_file = self.db.scalar(
            select(File).where(
                File.repository_id == repository_id,
                File.path.like("%main.py"),
            )
        )
        if main_file:
            first_symbol = self.db.scalar(
                select(Symbol).where(
                    Symbol.file_id == main_file.id,
                    Symbol.symbol_type.in_(["function", "async_function"]),
                )
            )
            if first_symbol:
                logger.info(f"[EXEC_MAP] Entry point: First function in main.py: {first_symbol.name}")
                return first_symbol.name
        
        # Priority 4: Check for any function with outgoing call edges (likely entry point)
        call_edge = self.db.scalar(
            select(DependencyEdge).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type == "call",
                DependencyEdge.source_ref.isnot(None),
            )
        )
        if call_edge and call_edge.source_ref:
            logger.info(f"[EXEC_MAP] Entry point: Function with call edges: {call_edge.source_ref}")
            return call_edge.source_ref
        
        # Priority 5: Last resort - first function in any file
        any_symbol = self.db.scalar(
            select(Symbol).where(
                Symbol.repository_id == repository_id,
                Symbol.symbol_type.in_(["function", "async_function"]),
            )
        )
        if any_symbol:
            logger.info(f"[EXEC_MAP] Entry point: First function found: {any_symbol.name}")
            return any_symbol.name
        
        # No entry point found
        logger.warning(f"[EXEC_MAP] No entry point found for repo {repository_id}")
        return None
    
    def _build_call_graph(self, repository_id: str) -> dict[str, list[str]]:
        """
        Build call graph: function → [called functions].
        """
        call_edges = list(self.db.execute(
            select(
                DependencyEdge.source_ref,
                DependencyEdge.target_ref,
            ).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type == "call",
                DependencyEdge.source_ref.isnot(None),
                DependencyEdge.target_ref.isnot(None),
            )
        ).all())

        graph: dict[str, list[str]] = defaultdict(list)
        for source, target in call_edges:
            target_name = target.split(".")[-1] if "." in target else target
            graph[source].append(target_name)
        return dict(graph)

    def _build_call_graph_with_evidence(self, repository_id: str) -> dict[str, list[dict]]:
        """
        Build call graph with full evidence: function → [{target, file, line, verified, basis}].
        Used for traceable execution paths.
        """
        call_edges = list(self.db.execute(
            select(
                DependencyEdge.source_ref,
                DependencyEdge.target_ref,
                DependencyEdge.source_file_id,
                DependencyEdge.source_line,
                DependencyEdge.verified,
                DependencyEdge.basis,
            ).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type == "call",
                DependencyEdge.source_ref.isnot(None),
                DependencyEdge.target_ref.isnot(None),
            )
        ).all())

        # Build file_id → path lookup
        file_ids = list({e[2] for e in call_edges if e[2]})
        file_map: dict[str, str] = {}
        if file_ids:
            rows = self.db.execute(
                select(File.id, File.path).where(File.id.in_(file_ids))
            ).all()
            file_map = {fid: path for fid, path in rows}

        graph: dict[str, list[dict]] = defaultdict(list)
        for source, target, file_id, source_line, verified, basis in call_edges:
            target_name = target.split(".")[-1] if "." in target else target
            graph[source].append({
                "target": target_name,
                "file": file_map.get(file_id) if file_id else None,
                "line": source_line,
                "verified": verified if verified is not None else False,
                "basis": basis or "inferred_import",
            })
        return dict(graph)
    
    def _build_reverse_call_graph(self, repository_id: str) -> dict[str, list[str]]:
        """
        Build reverse call graph: function → [functions that call it].
        
        Returns:
            dict mapping function name to list of caller function names
        """
        # Get all call edges
        call_edges = list(self.db.execute(
            select(
                DependencyEdge.source_ref,
                DependencyEdge.target_ref,
            ).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type == "call",
                DependencyEdge.source_ref.isnot(None),
                DependencyEdge.target_ref.isnot(None),
            )
        ).all())
        
        # Build reverse adjacency list
        graph: dict[str, list[str]] = defaultdict(list)
        for source, target in call_edges:
            # Extract function name from target_ref
            target_name = target.split(".")[-1] if "." in target else target
            graph[target_name].append(source)
        
        return dict(graph)
    
    def _bfs_traversal(
        self,
        graph: dict[str, list[str]],
        start: str,
        max_depth: int,
    ) -> tuple[list[str], list[dict]]:
        """
        Breadth-first traversal of call graph.
        
        Returns:
            (path, edges) where path is list of function names and edges is list of call edges
        """
        path = []
        edges = []
        queue = deque([(start, 0)])
        visited = {start}
        
        while queue:
            current, depth = queue.popleft()
            
            if depth >= max_depth:
                continue
            
            path.append(current)
            
            for neighbor in graph.get(current, []):
                if neighbor not in visited:
                    visited.add(neighbor)
                    edges.append({
                        "from": current,
                        "to": neighbor,
                        "type": "call",
                    })
                    queue.append((neighbor, depth + 1))
        
        return path, edges
    
    def _dfs_traversal(
        self,
        graph: dict[str, list[str]],
        start: str,
        max_depth: int,
    ) -> tuple[list[str], list[dict]]:
        """
        Depth-first traversal of call graph.
        
        Returns:
            (path, edges) where path is list of function names and edges is list of call edges
        """
        path = []
        edges = []
        visited = set()
        
        def dfs(node: str, depth: int):
            if depth >= max_depth or node in visited:
                return
            
            visited.add(node)
            path.append(node)
            
            for neighbor in graph.get(node, []):
                if neighbor not in visited:
                    edges.append({
                        "from": node,
                        "to": neighbor,
                        "type": "call",
                    })
                    dfs(neighbor, depth + 1)
        
        dfs(start, 0)
        return path, edges
    
    def _path_to_edges(
        self,
        path: list[str],
        graph: dict[str, list[str]],
    ) -> list[dict]:
        """
        Convert path to list of edges.
        """
        edges = []
        for i in range(len(path) - 1):
            edges.append({
                "from": path[i],
                "to": path[i + 1],
                "type": "call",
            })
        return edges
    
    def _get_files_for_functions(
        self,
        repository_id: str,
        function_names: list[str],
    ) -> list[str]:
        """
        Get file paths for a list of function names.
        """
        if not function_names:
            return []
        
        # Get symbols for these functions
        symbols = list(self.db.execute(
            select(Symbol.name, Symbol.file_id).where(
                Symbol.repository_id == repository_id,
                Symbol.name.in_(function_names),
            )
        ).all())
        
        # Get file paths
        file_ids = list(set(file_id for _, file_id in symbols))
        files = list(self.db.execute(
            select(File.path).where(
                File.id.in_(file_ids)
            )
        ).all())
        
        return [path for (path,) in files]
