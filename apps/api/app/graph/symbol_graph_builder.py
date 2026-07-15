"""
symbol_graph_builder.py - Symbol Graph builder for repository intelligence.

Extracts symbols and relationships from code to build executable knowledge graphs.
Supports: Functions, Methods, Classes, Interfaces, Structs, Traits, Modules, Packages, Variables, Constants, Routes, Database Models
"""
from __future__ import annotations

import re
import ast
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict

logger = __import__("logging").getLogger(__name__)


class SymbolType(Enum):
    """Symbol types supported in the graph."""
    FUNCTION = "function"
    METHOD = "method"
    CLASS = "class"
    INTERFACE = "interface"
    STRUCT = "struct"
    TRAIT = "trait"
    MODULE = "module"
    PACKAGE = "package"
    VARIABLE = "variable"
    CONSTANT = "constant"
    ROUTE = "route"
    DATABASE_MODEL = "database_model"
    MIDDLEWARE = "middleware"
    CONTROLLER = "controller"
    SERVICE = "service"
    REPOSITORY = "repository"


class EdgeType(Enum):
    """Edge types representing relationships between symbols."""
    CALLS = "calls"
    CALLED_BY = "called_by"
    IMPLEMENTS = "implements"
    EXTENDS = "extends"
    OVERRIDES = "overrides"
    USES = "uses"
    IMPORTS = "imports"
    EXPORTS = "exports"
    DEPENDS_ON = "depends_on"
    DECLARES = "declares"
    OWNS = "owns"
    WRITES = "writes"
    READS = "reads"


class Visibility(Enum):
    """Visibility levels for symbols."""
    PUBLIC = "public"
    PRIVATE = "private"
    PROTECTED = "protected"
    INTERNAL = "internal"


@dataclass
class SymbolNode:
    """A symbol node in the graph."""
    id: str
    repository_id: str
    name: str
    qualified_name: str
    type: SymbolType
    language: str
    file_path: str
    line_start: int
    line_end: int
    signature: str = ""
    documentation: str = ""
    visibility: Visibility = Visibility.PUBLIC
    annotations: List[str] = field(default_factory=list)
    framework: str = ""
    metadata: Dict = field(default_factory=dict)


@dataclass
class Edge:
    """An edge representing a relationship between symbols."""
    repository_id: str
    source_id: str
    target_id: str
    edge_type: EdgeType
    metadata: Dict = field(default_factory=dict)
    confidence: float = 1.0


@dataclass
class SymbolGraph:
    """A graph of symbols and their relationships."""
    repository_id: str
    nodes: Dict[str, SymbolNode] = field(default_factory=dict)
    edges: List[Edge] = field(default_factory=list)
    
    def add_node(self, node: SymbolNode):
        """Add a node to the graph."""
        self.nodes[node.id] = node
    
    def add_edge(self, edge: Edge):
        """Add an edge to the graph."""
        self.edges.append(edge)
    
    def get_node(self, node_id: str) -> Optional[SymbolNode]:
        """Get a node by ID."""
        return self.nodes.get(node_id)
    
    def get_neighbors(self, node_id: str, edge_type: Optional[EdgeType] = None) -> List[Tuple[str, EdgeType]]:
        """Get all neighbors of a node, optionally filtered by edge type."""
        neighbors = []
        for edge in self.edges:
            if edge.source_id == node_id:
                if edge_type is None or edge.edge_type == edge_type:
                    neighbors.append((edge.target_id, edge.edge_type))
        return neighbors
    
    def find_path(self, source_id: str, target_id: str, max_depth: int = 10) -> Optional[List[str]]:
        """Find shortest path between two nodes using BFS."""
        from collections import deque
        
        if source_id not in self.nodes or target_id not in self.nodes:
            return None
        
        queue = deque([(source_id, [])])
        visited = {source_id}
        
        while queue:
            current_id, path = queue.popleft()
            
            if current_id == target_id:
                return path + [current_id]
            
            if len(path) >= max_depth:
                continue
            
            for neighbor_id, _ in self.get_neighbors(current_id):
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, path + [current_id]))
        
        return None
    
    def find_nodes_by_name(self, name: str) -> List[SymbolNode]:
        """Find all nodes matching a name."""
        return [node for node in self.nodes.values() if node.name == name or node.qualified_name == name]
    
    def find_nodes_by_type(self, symbol_type: SymbolType) -> List[SymbolNode]:
        """Find all nodes of a specific type."""
        return [node for node in self.nodes.values() if node.type == symbol_type]
    
    def find_nodes_by_file(self, file_path: str) -> List[SymbolNode]:
        """Find all nodes in a specific file."""
        return [node for node in self.nodes.values() if node.file_path == file_path]


class PythonSymbolExtractor:
    """Extract symbols from Python code."""
    
    def extract(self, file_path: Path, repository_id: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract symbols and relationships from a Python file."""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
        except Exception as e:
            logger.warning(f"Failed to read {file_path}: {e}")
            return [], []
        
        try:
            tree = ast.parse(content)
        except SyntaxError as e:
            logger.warning(f"Failed to parse {file_path}: {e}")
            return [], []
        
        nodes = []
        edges = []
        
        # Extract module/package
        module_name = self._extract_module_name(file_path)
        if module_name:
            module_node = SymbolNode(
                id=f"{repository_id}:module:{module_name}",
                repository_id=repository_id,
                name=module_name.split('.')[-1],
                qualified_name=module_name,
                type=SymbolType.MODULE,
                language="Python",
                file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
                line_start=1,
                line_end=len(content.splitlines()),
                documentation=ast.get_docstring(tree),
            )
            nodes.append(module_node)
        
        # Extract classes, functions, and their relationships
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                class_nodes, class_edges = self._extract_class(node, file_path, repository_id, module_name)
                nodes.extend(class_nodes)
                edges.extend(class_edges)
            elif isinstance(node, ast.FunctionDef):
                func_nodes, func_edges = self._extract_function(node, file_path, repository_id, module_name)
                nodes.extend(func_nodes)
                edges.extend(func_edges)
            elif isinstance(node, ast.AsyncFunctionDef):
                func_nodes, func_edges = self._extract_function(node, file_path, repository_id, module_name)
                nodes.extend(func_nodes)
                edges.extend(func_edges)
        
        # Extract imports
        import_edges = self._extract_imports(tree, file_path, repository_id, module_name)
        edges.extend(import_edges)
        
        return nodes, edges
    
    def _extract_module_name(self, file_path: Path) -> str:
        """Extract module name from file path."""
        parts = file_path.parts
        # Remove file extension and common directories
        if parts[-1].endswith('.py'):
            parts = parts[:-1]
        # Remove common source directories
        parts = [p for p in parts if p not in {'src', 'lib', 'app', '__init__'}]
        return '.'.join(parts)
    
    def _extract_class(self, node: ast.ClassDef, file_path: Path, repository_id: str, module_name: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract class and its methods."""
        nodes = []
        edges = []
        
        class_name = node.name
        qualified_name = f"{module_name}.{class_name}" if module_name else class_name
        class_id = f"{repository_id}:class:{qualified_name}"
        
        # Determine base classes
        base_classes = []
        for base in node.bases:
            if isinstance(base, ast.Name):
                base_classes.append(base.id)
            elif isinstance(base, ast.Attribute):
                base_classes.append(ast.unparse(base))
        
        # Create class node
        class_node = SymbolNode(
            id=class_id,
            repository_id=repository_id,
            name=class_name,
            qualified_name=qualified_name,
            type=SymbolType.CLASS,
            language="Python",
            file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
            line_start=node.lineno,
            line_end=self._get_end_lineno(node),
            signature=f"class {class_name}({', '.join(base_classes)})",
            documentation=ast.get_docstring(node),
            annotations=[ast.unparse(dec) for dec in node.decorator_list],
            metadata={"base_classes": base_classes},
        )
        nodes.append(class_node)
        
        # Extract methods
        for item in node.body:
            if isinstance(item, ast.FunctionDef):
                method_name = item.name
                method_qualified = f"{qualified_name}.{method_name}"
                method_id = f"{repository_id}:method:{method_qualified}"
                
                method_node = SymbolNode(
                    id=method_id,
                    repository_id=repository_id,
                    name=method_name,
                    qualified_name=method_qualified,
                    type=SymbolType.METHOD,
                    language="Python",
                    file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
                    line_start=item.lineno,
                    line_end=self._get_end_lineno(item),
                    signature=self._extract_function_signature(item),
                    documentation=ast.get_docstring(item),
                    visibility=self._determine_visibility(item),
                    annotations=[ast.unparse(dec) for dec in item.decorator_list],
                )
                nodes.append(method_node)
                
                # Add OWNS edge from class to method
                edges.append(Edge(
                    repository_id=repository_id,
                    source_id=class_id,
                    target_id=method_id,
                    edge_type=EdgeType.OWNS,
                ))
        
        # Add EXTENDS edges for base classes
        for base in base_classes:
            base_id = f"{repository_id}:class:{base}"
            edges.append(Edge(
                repository_id=repository_id,
                source_id=class_id,
                target_id=base_id,
                edge_type=EdgeType.EXTENDS,
            ))
        
        return nodes, edges
    
    def _extract_function(self, node: ast.FunctionDef, file_path: Path, repository_id: str, module_name: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract function and its relationships."""
        nodes = []
        edges = []
        
        func_name = node.name
        qualified_name = f"{module_name}.{func_name}" if module_name else func_name
        func_id = f"{repository_id}:function:{qualified_name}"
        
        # Determine if this is a method (has 'self' or 'cls' as first argument)
        is_method = any(arg.arg in {'self', 'cls'} for arg in node.args.args)
        symbol_type = SymbolType.METHOD if is_method else SymbolType.FUNCTION
        
        # Detect decorators for framework hints
        decorators = [ast.unparse(dec) for dec in node.decorator_list]
        framework = self._detect_framework(decorators)
        
        # Create function node
        func_node = SymbolNode(
            id=func_id,
            repository_id=repository_id,
            name=func_name,
            qualified_name=qualified_name,
            type=symbol_type,
            language="Python",
            file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
            line_start=node.lineno,
            line_end=self._get_end_lineno(node),
            signature=self._extract_function_signature(node),
            documentation=ast.get_docstring(node),
            visibility=self._determine_visibility(node),
            annotations=decorators,
            framework=framework,
        )
        nodes.append(func_node)
        
        # Extract function calls
        call_edges = self._extract_function_calls(node, file_path, repository_id, qualified_name)
        edges.extend(call_edges)
        
        return nodes, edges
    
    def _extract_function_signature(self, node: ast.FunctionDef) -> str:
        """Extract function signature as string."""
        args = []
        
        # Positional arguments
        for arg in node.args.args:
            args.append(arg.arg)
        
        # Keyword arguments
        for arg in node.args.kwonlyargs:
            args.append(f"{arg.arg}=?")
        
        # Return annotation
        if node.returns:
            return f"def {node.name}({', '.join(args)}) -> {ast.unparse(node.returns)}"
        return f"def {node.name}({', '.join(args)})"
    
    def _extract_function_calls(self, node: ast.FunctionDef, file_path: Path, repository_id: str, caller_qualified: str) -> List[Edge]:
        """Extract function calls from a function."""
        edges = []
        caller_id = f"{repository_id}:function:{caller_qualified}"
        
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                # Extract called function name
                if isinstance(child.func, ast.Name):
                    called_name = child.func.id
                    called_id = f"{repository_id}:function:{called_name}"
                    edges.append(Edge(
                        repository_id=repository_id,
                        source_id=caller_id,
                        target_id=called_id,
                        edge_type=EdgeType.CALLS,
                    ))
                elif isinstance(child.func, ast.Attribute):
                    called_name = ast.unparse(child.func)
                    called_id = f"{repository_id}:function:{called_name}"
                    edges.append(Edge(
                        repository_id=repository_id,
                        source_id=caller_id,
                        target_id=called_id,
                        edge_type=EdgeType.CALLS,
                    ))
        
        return edges
    
    def _extract_imports(self, tree: ast.Module, file_path: Path, repository_id: str, module_name: str) -> List[Edge]:
        """Extract import relationships."""
        edges = []
        
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_module = alias.name
                    module_id = f"{repository_id}:module:{imported_module}"
                    edges.append(Edge(
                        repository_id=repository_id,
                        source_id=f"{repository_id}:module:{module_name}",
                        target_id=module_id,
                        edge_type=EdgeType.IMPORTS,
                    ))
            elif isinstance(node, ast.ImportFrom):
                imported_module = node.module
                for alias in node.names:
                    full_import = f"{imported_module}.{alias.name}" if imported_module else alias.name
                    module_id = f"{repository_id}:module:{full_import}"
                    edges.append(Edge(
                        repository_id=repository_id,
                        source_id=f"{repository_id}:module:{module_name}",
                        target_id=module_id,
                        edge_type=EdgeType.IMPORTS,
                    ))
        
        return edges
    
    def _determine_visibility(self, node: ast.FunctionDef) -> Visibility:
        """Determine visibility of a function/method."""
        if node.name.startswith('_'):
            return Visibility.PRIVATE
        return Visibility.PUBLIC
    
    def _detect_framework(self, decorators: List[str]) -> str:
        """Detect framework from decorators."""
        decorator_str = ' '.join(decorators).lower()
        
        if 'route' in decorator_str or 'app' in decorator_str:
            return 'FastAPI'
        elif 'api_view' in decorator_str:
            return 'Django REST'
        elif 'blueprint' in decorator_str:
            return 'Flask'
        elif 'router' in decorator_str:
            return 'FastAPI'
        
        return ''
    
    def _get_end_lineno(self, node: ast.AST) -> int:
        """Get the end line number of an AST node."""
        if hasattr(node, 'end_lineno') and node.end_lineno:
            return node.end_lineno
        return node.lineno


class GoSymbolExtractor:
    """Extract symbols from Go code."""
    
    def extract(self, file_path: Path, repository_id: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract symbols and relationships from a Go file."""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
        except Exception as e:
            logger.warning(f"Failed to read {file_path}: {e}")
            return [], []
        
        nodes = []
        edges = []
        
        # Extract package name
        package_name = self._extract_package_name(content)
        if package_name:
            package_node = SymbolNode(
                id=f"{package_name}",
                repository_id=repository_id,
                name=package_name.split('/')[-1],
                qualified_name=package_name,
                type=SymbolType.PACKAGE,
                language="Go",
                file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
                line_start=1,
                line_end=len(content.splitlines()),
            )
            nodes.append(package_node)
        
        # Extract functions
        func_nodes, func_edges = self._extract_functions(content, file_path, repository_id, package_name)
        nodes.extend(func_nodes)
        edges.extend(func_edges)
        
        # Extract structs
        struct_nodes, struct_edges = self._extract_structs(content, file_path, repository_id, package_name)
        nodes.extend(struct_nodes)
        edges.extend(struct_edges)
        
        # Extract interfaces
        interface_nodes, interface_edges = self._extract_interfaces(content, file_path, repository_id, package_name)
        nodes.extend(interface_nodes)
        edges.extend(interface_edges)
        
        # Extract imports
        import_edges = self._extract_imports(content, file_path, repository_id, package_name)
        edges.extend(import_edges)
        
        return nodes, edges
    
    def _extract_package_name(self, content: str) -> str:
        """Extract package name from Go file."""
        forline in content.splitlines():
            if line.strip().startswith('package '):
                return line.strip().replace('package ', '')
        return ""
    
    def _extract_functions(self, content: str, file_path: Path, repository_id: str, package_name: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract functions from Go code."""
        nodes = []
        edges = []
        
        # Pattern: func FunctionName(params) return_type
        func_pattern = re.compile(r'func\s+(\w+)\s*\(([^)]*)\)\s*(?:\(\w+\))?')
        
        for line_num, line in enumerate(content.splitlines(), 1):
            match = func_pattern.match(line)
            if match:
                func_name = match.group(1)
                params = match.group(2)
                return_type = match.group(3) or ""
                
                qualified_name = f"{package_name}.{func_name}" if package_name else func_name
                func_id = f"{repository_id}:function:{qualified_name}"
                
                func_node = SymbolNode(
                    id=func_id,
                    repository_id=repository_id,
                    name=func_name,
                    qualified_name=qualified_name,
                    type = SymbolType.FUNCTION,
                    language="Go",
                    file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
                    line_start=line_num,
                    line_end=line_num,
                    signature=f"func {func_name}({params}) {return_type}".strip(),
                )
                nodes.append(func_node)
        
        return nodes, edges
    
    def _extract_structs(self, content: str, file_path: Path, repository_id: str, package_name: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract structs from Go code."""
        nodes = []
        edges = []
        
        # Pattern: type StructName struct
        struct_pattern = re.compile(r'type\s+(\w+)\s+struct')
        
        for line_num, line in enumerate(content.splitlines(), 1):
            match = struct_pattern.match(line)
            if match:
                struct_name = match.group(1)
                qualified_name = f"{package_name}.{struct_name}" if package_name else struct_name
                struct_id = f"{repository_id}:struct:{qualified_name}"
                
                struct_node = SymbolNode(
                    id=struct_id,
                    repository_id=repository_id,
                    name=struct_name,
                    qualified_name=qualified_name,
                    type=SymbolType.STRUCT,
                    language="Go",
                    file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
                    line_start=line_num,
                    line_end=line_num,
                    signature=f"type {struct_name} struct",
                )
                nodes.append(struct_node)
        
        return nodes, edges
    
    def _extract_interfaces(self, content: str, file_path: Path, repository_id: str, package_name: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract interfaces from Go code."""
        nodes = []
        edges = []
        
        # Pattern: type InterfaceName interface
        interface_pattern = re.compile(r'type\s+(\w+)\s+interface')
        
        for line_num, line in enumerate(content.splitlines(), 1):
            match = interface_pattern.match(line)
            if match:
                interface_name = match.group(1)
                qualified_name = f"{package_name}.{interface_name}" if package_name else interface_name
                interface_id = f"{repository_id}:interface:{qualified_name}"
                
                interface_node = SymbolNode(
                    id=interface_id,
                    repository_id=repository_id,
                    name=interface_name,
                    qualified_name=qualified_name,
                    type=SymbolType.INTERFACE,
                    language="Go",
                    file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
                    line_start=line_num,
                    line_end=line_num,
                    signature=f"type {interface_name} interface",
                )
                nodes.append(interface_node)
        
        return nodes, edges
    
    def _extract_imports(self, content: str, file_path: Path, repository_id: str, package_name: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract imports from Go code."""
        edges = []
        
        # Pattern: import "package/path"
        import_pattern = re.compile(r'import\s+"([^"]+)"')
        
        for line in content.splitlines():
            match = import_pattern.match(line)
            if match:
                imported_package = match.group(1)
                package_id = f"{repository_id}:package:{imported_package}"
                edges.append(Edge(
                    repository_id=repository_id,
                    source_id=f"{repository_id}:package:{package_name}",
                    target_id=package_id,
                    edge_type=EdgeType.IMPORTS,
                ))
        
        return nodes, edges


class JavaScriptSymbolExtractor:
    """Extract symbols from JavaScript/TypeScript code."""
    
    def extract(self, file_path: Path, repository_id: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract symbols and relationships from a JS/TS file."""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
        except Exception as e:
            logger.warning(f"Failed to read {file_path}: {e}")
            return [], []
        
        nodes = []
        edges = []
        
        # Determine if TypeScript
        is_typescript = file_path.suffix in {'.ts', '.tsx'}
        
        # Extract functions
        func_nodes, func_edges = self._extract_functions(content, file_path, repository_id, is_typescript)
        nodes.extend(func_nodes)
        edges.extend(func_edges)
        
        # Extract classes
        class_nodes, class_edges = self._extract_classes(content, file_path, repository_id, is_typescript)
        nodes.extend(class_nodes)
        edges.extend(class_edges)
        
        # Extract imports
        import_edges = self._extract_imports(content, file_path, repository_id)
        edges.extend(import_edges)
        
        return nodes, edges
    
    def _extract_functions(self, content: str, file_path: Path, repository_id: str, is_typescript: bool) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract functions from JS/TS code."""
        nodes = []
        edges = []
        
        # Pattern: function name(params) or const name = (params) =>
        func_pattern = re.compile(r'(?:function|const)\s+(\w+)\s*\(([^)]*)\)')
        
        for line_num, line in enumerate(content.splitlines(), 1):
            match = func_pattern.match(line)
            if match:
                func_name = match.group(1)
                params = match.group(2)
                
                func_id = f"{repository_id}:function:{func_name}"
                
                func_node = SymbolNode(
                    id=func_id,
                    repository_id=repository_id,
                    name=func_name,
                    qualified_name=func_name,
                    type=SymbolType.FUNCTION,
                    language="TypeScript" if is_typescript else "JavaScript",
                    file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
                    line_start=line_num,
                    line_end=line_num,
                    signature=f"function {func_name}({params})",
                )
                nodes.append(func_node)
        
        return nodes, edges
    
    def _extract_classes(self, content: str, file_path: Path, repository_id: str, is_typescript: bool) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract classes from JS/TS code."""
        nodes = []
        edges = []
        
        # Pattern: class ClassName { or class ClassName extends BaseClass {
        class_pattern = re.compile(r'class\s+(\w+)(?:\s+extends\s+(\w+))?')
        
        for line_num, line in content.splitlines(), 1):
            match = class_pattern.match(line)
            if match:
                class_name = match.group(1)
                base_class = match.group(2)
                
                class_id = f"{repository_id}:class:{class_name}"
                
                signature = f"class {class_name}"
                if base_class:
                    signature += f" extends {base_class}"
                
                class_node = SymbolNode(
                    id=class_id,
                    repository_id=repository_id,
                    name=class_name,
                    qualified_name=class_name,
                    type=SymbolType.CLASS,
                    language="TypeScript" if is_typescript else "JavaScript",
                    file_path=str(file_path.relative_to(file_path.parent.parent.parent.parent)),
                    line_start=line_num,
                    line_end=line_num,
                    signature=signature,
                )
                nodes.append(class_node)
                
                # Add EXTENDS edge if base class exists
                if base_class:
                    base_id = f"{repository_id}:class:{base_class}"
                    edges.append(Edge(
                        repository_id=repository_id,
                        source_id=class_id,
                        target_id=base_id,
                        edge_type=EdgeType.EXTENDS,
                    ))
        
        return nodes, edges
    
    def _extract_imports(self, content: str, file_path: Path, repository_id: str) -> Tuple[List[SymbolNode], List[Edge]]:
        """Extract imports from JS/TS code."""
        edges = []
        
        # Pattern: import { x } from 'module' or import x from 'module'
        import_pattern = re.compile(r'import\s+(?:\{[^}]+\}|\w+)\s+from\s+[\'"]([^\'"]+)[\'"]')
        
        for line in content.splitlines():
            match = import_pattern.match(line)
            if match:
                imported_module = match.group(2)
                module_id = f"{repository_id}:module:{imported_module}"
                edges.append(Edge(
                    repository_id=repository_id,
                    source_id=f"{repository_id}:module:{file_path.stem}",
                    target_id=module_id,
                    edge_type=EdgeType.IMPORTS,
                ))
        
        return nodes, edges


class SymbolGraphBuilder:
    """Main builder for constructing Symbol Graphs from repositories."""
    
    def __init__(self, repository_id: str, repo_root: Path):
        self.repository_id = repository_id
        self.repo_root = repo_root
        self.extractors = {
            '.py': PythonSymbolExtractor(),
            '.go': GoSymbolExtractor(),
            '.js': JavaScriptSymbolExtractor(),
            '.ts': JavaScriptSymbolExtractor(),
            '.jsx': JavaScriptSymbolExtractor(),
            '.tsx': JavaScriptSymbolExtractor(),
        }
    
    def build(self) -> SymbolGraph:
        """Build the complete Symbol Graph for the repository."""
        graph = SymbolGraph(repository_id=self.repository_id)
        
        # Scan for source files
        from app.parsers.noise_filter import get_source_files
        source_files = get_source_files(self.repo_root)
        
        logger.info(f"[SymbolGraphBuilder] Building graph for {self.repository_id} from {len(source_files)} files")
        
        # Extract symbols from each file
        for file_path in source_files:
            extractor = self.extractors.get(file_path.suffix)
            if extractor:
                try:
                    nodes, edges = extractor.extract(file_path, self.repository_id)
                    for node in nodes:
                        graph.add_node(node)
                    for edge in edges:
                        graph.add_edge(edge)
                except Exception as e:
                    logger.warning(f"Failed to extract symbols from {file_path}: {e}")
        
        logger.info(f"[SymbolGraphBuilder] Built graph with {len(graph.nodes)} nodes and {len(graph.edges)} edges")
        
        return graph
    
    def build_from_files(self, files: List[Path]) -> SymbolGraph:
        """Build graph from specific files (for testing)."""
        graph = SymbolGraph(repository_id=self.repository_id)
        
        for file_path in files:
            extractor = self.extractors.get(file_path.suffix)
            if extractor:
                try:
                    nodes, edges = extractor.extract(file_path, self.repository_id)
                    for node in nodes:
                        graph.add_node(node)
                    for edge in edges:
                        graph.add_edge(edge)
                except Exception as e:
                    logger.warning(f"Failed to extract symbols from {file_path}: {e}")
        
        return graph
