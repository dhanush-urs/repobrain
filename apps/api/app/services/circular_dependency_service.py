"""
Circular Dependency Detector

Detects circular dependencies in the codebase using DFS cycle detection.
Identifies cycles like: A → B → C → A
"""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File


@dataclass
class Cycle:
    """Represents a circular dependency cycle."""
    files: list[str]  # File paths in cycle order
    file_ids: list[str]
    severity: str  # "critical", "high", "medium", "low"
    length: int
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "files": self.files,
            "file_ids": self.file_ids,
            "severity": self.severity,
            "length": self.length,
            "cycle_str": " → ".join(self.files),
        }


@dataclass
class CircularDependencyResult:
    """Result of circular dependency analysis."""
    total_cycles: int
    cycles: list[Cycle]
    affected_files: set[str]
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "total_cycles": self.total_cycles,
            "cycles": [c.to_dict() for c in self.cycles],
            "affected_files": list(self.affected_files),
            "affected_count": len(self.affected_files),
            "critical_count": self.critical_count,
            "high_count": self.high_count,
            "medium_count": self.medium_count,
            "low_count": self.low_count,
        }


class CircularDependencyDetector:
    """
    Detects circular dependencies using DFS-based cycle detection.
    
    Algorithm:
    1. Build adjacency list from dependency edges
    2. Run DFS with coloring (white/gray/black)
    3. When we encounter a gray node, we found a cycle
    4. Extract and record the cycle
    """
    
    def __init__(self, db: Session):
        self.db = db
    
    def detect_cycles(self, repository_id: str, max_cycles: int = 50) -> CircularDependencyResult:
        """
        Detect all circular dependencies in the repository.
        
        Args:
            repository_id: Repository to analyze
            max_cycles: Maximum number of cycles to return
            
        Returns:
            CircularDependencyResult with all detected cycles
        """
        # Build graph
        graph, file_map = self._build_graph(repository_id)
        
        if not graph:
            return CircularDependencyResult(
                total_cycles=0,
                cycles=[],
                affected_files=set(),
                critical_count=0,
                high_count=0,
                medium_count=0,
                low_count=0,
            )
        
        # Find cycles using DFS
        cycles = self._find_all_cycles(graph, file_map, max_cycles)
        
        # Calculate severity counts
        critical_count = sum(1 for c in cycles if c.severity == "critical")
        high_count = sum(1 for c in cycles if c.severity == "high")
        medium_count = sum(1 for c in cycles if c.severity == "medium")
        low_count = sum(1 for c in cycles if c.severity == "low")
        
        # Get all affected files
        affected_files = set()
        for cycle in cycles:
            affected_files.update(cycle.files)
        
        return CircularDependencyResult(
            total_cycles=len(cycles),
            cycles=cycles,
            affected_files=affected_files,
            critical_count=critical_count,
            high_count=high_count,
            medium_count=medium_count,
            low_count=low_count,
        )
    
    def _build_graph(self, repository_id: str) -> tuple[dict[str, list[str]], dict[str, str]]:
        """
        Build adjacency list from dependency edges.
        
        Returns:
            Tuple of (adjacency_list, file_id_to_path_map)
        """
        # Get all files
        file_rows = self.db.execute(
            select(File.id, File.path).where(File.repository_id == repository_id)
        ).all()
        
        file_map = {str(fid): path for fid, path in file_rows}
        path_to_id = {path: str(fid) for fid, path in file_rows}
        
        # Get all dependency edges
        edge_rows = self.db.execute(
            select(DependencyEdge.source_file_id, DependencyEdge.target_file_id)
            .where(DependencyEdge.repository_id == repository_id)
        ).all()
        
        # Build adjacency list (using file IDs internally)
        graph: dict[str, list[str]] = defaultdict(list)
        
        for source_id, target_id in edge_rows:
            source_str = str(source_id)
            target_str = str(target_id)
            
            # Only add if both files exist
            if source_str in file_map and target_str in file_map:
                graph[source_str].append(target_str)
        
        # Ensure all nodes are in graph even if no outgoing edges
        for fid in file_map.keys():
            if fid not in graph:
                graph[fid] = []
        
        return dict(graph), file_map
    
    def _find_all_cycles(
        self, 
        graph: dict[str, list[str]], 
        file_map: dict[str, str],
        max_cycles: int
    ) -> list[Cycle]:
        """
        Find all cycles using DFS with coloring.
        
        Colors:
        - WHITE (0): Not visited
        - GRAY (1): Currently in recursion stack
        - BLACK (2): Completely processed
        """
        WHITE, GRAY, BLACK = 0, 1, 2
        
        color = {node: WHITE for node in graph}
        parent = {node: None for node in graph}
        cycles: list[Cycle] = []
        
        def dfs(node: str, path: list[str]) -> None:
            if len(cycles) >= max_cycles:
                return
            
            color[node] = GRAY
            
            for neighbor in graph.get(node, []):
                if color.get(neighbor, WHITE) == GRAY:
                    # Found a cycle! Extract it
                    cycle_path = self._extract_cycle(path, neighbor, file_map)
                    if cycle_path and len(cycle_path) > 1:
                        cycles.append(cycle_path)
                        
                elif color.get(neighbor, WHITE) == WHITE:
                    parent[neighbor] = node
                    dfs(neighbor, path + [neighbor])
            
            color[node] = BLACK
        
        # Start DFS from each unvisited node
        for node in graph:
            if color.get(node, WHITE) == WHITE:
                dfs(node, [node])
        
        # Remove duplicate cycles (same cycle can be found from different starting points)
        unique_cycles = self._deduplicate_cycles(cycles)
        
        # Sort by severity and length
        unique_cycles.sort(key=lambda c: (self._severity_order(c.severity), c.length))
        
        return unique_cycles[:max_cycles]
    
    def _extract_cycle(
        self, 
        path: list[str], 
        back_to: str, 
        file_map: dict[str, str]
    ) -> Cycle | None:
        """Extract cycle from DFS path when back-edge is found."""
        try:
            # Find where the cycle starts
            cycle_start_idx = path.index(back_to)
            cycle_ids = path[cycle_start_idx:] + [back_to]
            
            # Convert to file paths
            cycle_paths = [file_map.get(fid, f"Unknown-{fid}") for fid in cycle_ids[:-1]]
            
            if len(cycle_paths) < 2:
                return None
            
            # Determine severity based on cycle length and files involved
            severity = self._determine_severity(cycle_paths, cycle_ids)
            
            return Cycle(
                files=cycle_paths,
                file_ids=cycle_ids[:-1],  # Exclude the repeated node
                severity=severity,
                length=len(cycle_paths),
            )
        except ValueError:
            return None
    
    def _determine_severity(self, cycle_paths: list[str], cycle_ids: list[str]) -> str:
        """
        Determine cycle severity based on characteristics.
        
        Critical: Cycle involves core files (main, config, core services)
        High: Cycle length <= 3 or involves many files
        Medium: Cycle length 4-6
        Low: Cycle length > 6
        """
        length = len(cycle_paths)
        
        # Check for critical files
        critical_patterns = ["main", "app", "core", "config", "init", "index"]
        has_critical = any(
            any(pattern in path.lower() for pattern in critical_patterns)
            for path in cycle_paths
        )
        
        if has_critical and length <= 4:
            return "critical"
        
        if length <= 3:
            return "high"
        
        if length <= 5:
            return "medium"
        
        return "low"
    
    def _deduplicate_cycles(self, cycles: list[Cycle]) -> list[Cycle]:
        """Remove duplicate cycles (same cycle starting from different nodes)."""
        seen = set()
        unique = []
        
        for cycle in cycles:
            # Normalize cycle by rotating to start with smallest element
            if not cycle.file_ids:
                continue
                
            min_idx = cycle.file_ids.index(min(cycle.file_ids))
            normalized = tuple(cycle.file_ids[min_idx:] + cycle.file_ids[:min_idx])
            
            if normalized not in seen:
                seen.add(normalized)
                unique.append(cycle)
        
        return unique
    
    def _severity_order(self, severity: str) -> int:
        """Return sort order for severity (lower = more severe)."""
        order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        return order.get(severity, 4)
    
    def get_cycles_for_file(self, repository_id: str, file_id: str) -> list[Cycle]:
        """Get all cycles that involve a specific file."""
        result = self.detect_cycles(repository_id)
        file_id_str = str(file_id)
        return [c for c in result.cycles if file_id_str in c.file_ids]
    
    def has_cycles(self, repository_id: str) -> bool:
        """Quick check if repository has any circular dependencies."""
        result = self.detect_cycles(repository_id, max_cycles=1)
        return result.total_cycles > 0
