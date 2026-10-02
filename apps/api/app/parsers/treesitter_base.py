"""
Tree-sitter base parser infrastructure.
Provides common functionality for Tree-sitter based parsers.
"""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Optional

from tree_sitter import Language, Parser, Node, Query

from app.parsers.base import BaseParser


class TreeSitterParser(BaseParser, ABC):
    """Base class for Tree-sitter based parsers."""
    
    # Language-specific Tree-sitter language
    TS_LANGUAGE: Language
    
    # Supported file extensions
    SUPPORTED_EXTENSIONS: set[str]
    
    # Language name for identification
    LANGUAGE_NAME: str
    
    def __init__(self):
        self._parser = Parser(self.TS_LANGUAGE)
        self._queries: dict[str, Query] = {}
    
    def supports(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in self.SUPPORTED_EXTENSIONS
    
    def _get_parser(self) -> Parser:
        return self._parser
    
    def _get_language(self) -> Language:
        return self.TS_LANGUAGE
    
    def _load_query(self, query_name: str) -> Query:
        """Load a Tree-sitter query from the queries directory."""
        if query_name not in self._queries:
            query_path = Path(__file__).parent / "queries" / self.LANGUAGE_NAME.lower() / f"{query_name}.scm"
            if query_path.exists():
                query_text = query_path.read_text()
                self._queries[query_name] = self.TS_LANGUAGE.query(query_text)
            else:
                raise FileNotFoundError(f"Query file not found: {query_path}")
        return self._queries[query_name]
    
    def parse(self, file_path: Path, rel_path: str | None = None) -> dict:
        """Parse a file and extract symbols and dependencies using Tree-sitter."""
        try:
            source = file_path.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            return {
                "symbols": [],
                "dependencies": [],
                "error": f"Failed to read file: {exc}",
            }
        
        source_bytes = source.encode("utf-8")
        tree = self._parser.parse(source_bytes)
        
        source_lines = source.splitlines()
        
        symbols = []
        dependencies = []
        import_targets = []
        
        # Extract symbols and dependencies using Tree-sitter queries
        symbols = self._extract_symbols(tree.root_node, source, source_lines, source_bytes)
        dependencies = self._extract_dependencies(tree.root_node, source, source_lines, source_bytes)
        
        # Deduplicate import targets for imports_list
        unique_targets = list(dict.fromkeys(import_targets))
        
        return {
            "symbols": symbols,
            "dependencies": dependencies,
            "imports_list": "\n".join(import_targets[:200]),
            "error": None,
        }
    
    @abstractmethod
    def _extract_symbols(self, root_node: Node, source: str, source_lines: list[str], source_bytes: bytes) -> list[dict]:
        """Extract symbols from the AST."""
        pass
    
    @abstractmethod
    def _extract_dependencies(self, root_node: Node, source: str, source_lines: list[str], source_bytes: bytes) -> list[dict]:
        """Extract dependencies/relationships from the AST."""
        pass
    
    def _get_text(self, node: Node, source_bytes: bytes) -> str:
        """Get text content of a node."""
        return source_bytes[node.start_byte:node.end_byte].decode("utf-8")
    
    def _get_line(self, node: Node) -> int:
        """Get 1-based line number of a node."""
        return node.start_point[0] + 1
    
    def _get_column(self, node: Node) -> int:
        """Get 0-based column of a node."""
        return node.start_point[1]
    
    def _get_snippet(self, source_lines: list[str], line_start: int, line_end: int) -> str:
        """Extract code snippet for evidence."""
        start = max(0, line_start - 2)
        end = min(len(source_lines), line_end + 1)
        return "\n".join(source_lines[start:end])
    
    def _get_qualified_name(self, node: Node, source_bytes: bytes, parent_map: dict[int, Node]) -> str:
        """Build qualified name by walking up the AST."""
        parts = []
        current = node
        while current and current.type != "program":
            if current.type in ("class_declaration", "class", "interface_declaration"):
                name_node = current.child_by_field_name("name")
                if name_node:
                    parts.append(self._get_text(name_node, source_bytes))
            elif current.type in ("function_declaration", "function", "method_declaration", "method", "arrow_function"):
                name_node = current.child_by_field_name("name")
                if name_node:
                    parts.append(self._get_text(name_node, source_bytes))
            current = parent_map.get(id(current))
        return ".".join(reversed(parts)) if parts else ""
    
    def _build_parent_map(self, root_node: Node) -> dict[int, Node]:
        """Build a map from child node id to parent node."""
        parent_map = {}
        def walk(node: Node):
            for child in node.children:
                parent_map[id(child)] = node
                walk(child)
        walk(node)
        return parent_map
    
    def _find_enclosing_function(self, node: Node, source_bytes: bytes, parent_map: dict[int, Node]) -> str | None:
        """Find the enclosing function/method name for a node."""
        current = node
        while current:
            if current.type in ("function_declaration", "function", "arrow_function", "function_expression", "method_declaration", "method_definition"):
                name_node = current.child_by_field_name("name")
                if name_node:
                    return self._get_text(name_node, source_bytes)
            current = parent_map.get(id(current))
        return None
    
    def _find_enclosing_class(self, node: Node, source_bytes: bytes, parent_map: dict[int, Node]) -> str | None:
        """Find the enclosing class name for a node."""
        current = node
        while current:
            if current.type in ("class_declaration", "class", "class_declaration"):
                name_node = current.child_by_field_name("name")
                if name_node:
                    return self._get_text(name_node, source_bytes)
            current = parent_map.get(id(current))
        return None


def get_node_text(node: Node, source_bytes: bytes) -> str:
    """Helper to get text content of a node."""
    return source_bytes[node.start_byte:node.end_byte].decode("utf-8")


def get_line_number(node: Node) -> int:
    """Get 1-based line number of a node."""
    return node.start_point[0] + 1


def get_column(node: Node) -> int:
    """Get 0-based column of a node."""
    return node.start_point[1]


def get_snippet(source_lines: list[str], line_start: int, line_end: int) -> str:
    """Extract code snippet for evidence."""
    start = max(0, line_start - 2)
    end = min(len(source_lines), line_end + 1)
    return "\n".join(source_lines[start:end])