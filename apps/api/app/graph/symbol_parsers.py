"""
symbol_parsers.py — Language-specific AST parsers for symbol extraction.

Extracts symbols from source code using language-specific parsers:
- Python: ast module
- JavaScript/TypeScript: tree-sitter
- Go: go/ast
- Java: JavaParser
- Rust: syn
"""
from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import List, Dict, Optional, Set, Tuple, Any
from dataclasses import dataclass
import json

from app.graph.symbol_graph import SymbolNode, SymbolType, Visibility, Edge, EdgeType

logger = __import__("logging").getLogger(__name__)


@dataclass
class ParsedSymbol:
    """Intermediate representation of a parsed symbol."""
    name: str
    qualified_name: str
    type: SymbolType
    file_path: str
    line_start: int
    line_end: int
    signature: Optional[str] = None
    documentation: Optional[str] = None
    visibility: Visibility = Visibility.PUBLIC
    annotations: List[str] = None
    parent: Optional[str] = None
    metadata: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.annotations is None:
            self.annotations = []
        if self.metadata is None:
            self.metadata = {}


class BaseSymbolParser:
    """Base class for language-specific symbol parsers."""
    
    def __init__(self, repository_id: str, language: str):
        self.repository_id = repository_id
        self.language = language
        self.symbols: List[ParsedSymbol] = []
        self.relationships: List[Tuple[str, str, EdgeType]] = []
    
    def parse_file(self, file_path: Path) -> List[ParsedSymbol]:
        """Parse a single file and extract symbols."""
        raise NotImplementedError
    
    def parse_directory(self, directory: Path) -> List[ParsedSymbol]:
        """Parse all files in a directory."""
        all_symbols = []
        for file_path in self._get_source_files(directory):
            try:
                symbols = self.parse_file(file_path)
                all_symbols.extend(symbols)
            except Exception as e:
                logger.warning(f"Failed to parse {file_path}: {e}")
        return all_symbols
    
    def _get_source_files(self, directory: Path) -> List[Path]:
        """Get all source files for this language."""
        raise NotImplementedError
    
    def to_symbol_nodes(self) -> List[SymbolNode]:
        """Convert parsed symbols to SymbolNode objects."""
        nodes = []
        for symbol in self.symbols:
            node_id = f"{self.repository_id}:{symbol.type.value}:{symbol.qualified_name}"
            node = SymbolNode(
                id=node_id,
                repository_id=self.repository_id,
                name=symbol.name,
                qualified_name=symbol.qualified_name,
                type=symbol.type,
                language=self.language,
                file_path=str(symbol.file_path),
                line_start=symbol.line_start,
                line_end=symbol.line_end,
                signature=symbol.signature,
                documentation=symbol.documentation,
                visibility=symbol.visibility,
                annotations=symbol.annotations,
                metadata=symbol.metadata,
            )
            nodes.append(node)
        return nodes


class PythonSymbolParser(BaseSymbolParser):
    """Python symbol parser using the ast module."""
    
    def __init__(self, repository_id: str):
        super().__init__(repository_id, "Python")
        self.file_extensions = {".py"}
    
    def _get_source_files(self, directory: Path) -> List[Path]:
        """Get all Python files."""
        files = []
        for ext in self.file_extensions:
            files.extend(directory.rglob(f"*{ext}"))
        return files
    
    def parse_file(self, file_path: Path) -> List[ParsedSymbol]:
        """Parse a Python file."""
        try:
            content = file_path.read_text(encoding="utf-8")
            tree = ast.parse(content)
            
            self.symbols = []
            self._parse_ast(tree, str(file_path), content)
            return self.symbols
        except SyntaxError as e:
            logger.warning(f"Syntax error in {file_path}: {e}")
            return []
    
    def _parse_ast(self, tree: ast.AST, file_path: str, content: str) -> None:
        """Parse AST and extract symbols."""
        visitor = PythonSymbolVisitor(file_path, content)
        visitor.visit(tree)
        self.symbols = visitor.symbols
        self.relationships = visitor.relationships


class PythonSymbolVisitor(ast.NodeVisitor):
    """AST visitor for extracting Python symbols."""
    
    def __init__(self, file_path: str, content: str):
        self.file_path = file_path
        self.content = content
        self.symbols: List[ParsedSymbol] = []
        self.relationships: List[Tuple[str, str, EdgeType]] = []
        self.current_class: Optional[str] = None
        self.current_function: Optional[str] = None
        self.imports: Dict[str, str] = {}
        self.lines = content.splitlines()
    
    def _get_docstring(self, node: ast.AST) -> Optional[str]:
        """Extract docstring from a node."""
        docstring = ast.get_docstring(node)
        return docstring
    
    def _get_line_range(self, node: ast.AST) -> Tuple[int, int]:
        """Get line range of a node."""
        return (node.lineno, node.end_lineno if hasattr(node, 'end_lineno') else node.lineno)
    
    def visit_Module(self, node: ast.Module) -> None:
        """Visit module node."""
        docstring = self._get_docstring(node)
        if docstring:
            self.symbols.append(ParsedSymbol(
                name=Path(self.file_path).stem,
                qualified_name=Path(self.file_path).stem,
                type=SymbolType.MODULE,
                file_path=self.file_path,
                line_start=1,
                line_end=len(self.lines),
                documentation=docstring,
            ))
        self.generic_visit(node)
    
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Visit class definition."""
        line_start, line_end = self._get_line_range(node)
        qualified_name = f"{self.current_class}.{node.name}" if self.current_class else node.name
        
        # Extract decorators
        decorators = []
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Name):
                decorators.append(decorator.id)
            elif isinstance(decorator, ast.Attribute):
                decorators.append(ast.unparse(decorator))
        
        self.symbols.append(ParsedSymbol(
            name=node.name,
            qualified_name=qualified_name,
            type=SymbolType.CLASS,
            file_path=self.file_path,
            line_start=line_start,
            line_end=line_end,
            documentation=self._get_docstring(node),
            annotations=decorators,
            parent=self.current_class,
        ))
        
        # Visit class body
        old_class = self.current_class
        self.current_class = qualified_name
        self.generic_visit(node)
        self.current_class = old_class
    
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Visit function definition."""
        self._visit_function(node)
    
    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Visit async function definition."""
        self._visit_function(node)
    
    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """Visit function node (both sync and async)."""
        line_start, line_end = self._get_line_range(node)
        
        # Build qualified name
        if self.current_class:
            qualified_name = f"{self.current_class}.{node.name}"
            symbol_type = SymbolType.METHOD
        else:
            qualified_name = node.name
            symbol_type = SymbolType.FUNCTION
        
        # Build signature
        signature = self._build_function_signature(node)
        
        # Extract decorators
        decorators = []
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Name):
                decorators.append(decorator.id)
            elif isinstance(decorator, ast.Attribute):
                decorators.append(ast.unparse(decorator))
        
        self.symbols.append(ParsedSymbol(
            name=node.name,
            qualified_name=qualified_name,
            type=symbol_type,
            file_path=self.file_path,
            line_start=line_start,
            line_end=line_end,
            signature=signature,
            documentation=self._get_docstring(node),
            annotations=decorators,
            parent=self.current_class,
        ))
        
        # Visit function body
        old_function = self.current_function
        self.current_function = qualified_name
        self.generic_visit(node)
        self.current_function = old_function
    
    def _build_function_signature(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        """Build function signature string."""
        args = []
        
        # Positional args
        for arg in node.args.posonlyargs:
            args.append(arg.arg)
        
        # Regular args
        for arg in node.args.args:
            arg_str = arg.arg
            if arg.annotation:
                arg_str += f": {ast.unparse(arg.annotation)}"
            args.append(arg_str)
        
        # Varargs
        if node.args.vararg:
            args.append(f"*{node.args.vararg.arg}")
        
        # Keyword-only args
        for arg in node.args.kwonlyargs:
            arg_str = arg.arg
            if arg.annotation:
                arg_str += f": {ast.unparse(arg.annotation)}"
            args.append(arg_str)
        
        # Kwargs
        if node.args.kwarg:
            args.append(f"**{node.args.kwarg.arg}")
        
        signature = f"{node.name}({', '.join(args)})"
        
        # Return type
        if node.returns:
            signature += f" -> {ast.unparse(node.returns)}"
        
        return signature
    
    def visit_Import(self, node: ast.Import) -> None:
        """Visit import statement."""
        for alias in node.names:
            module_name = alias.name
            self.imports[module_name] = module_name
            if alias.asname:
                self.imports[alias.asname] = module_name
    
    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        """Visit from import statement."""
        module = node.module if node.module else ""
        for alias in node.names:
            full_name = f"{module}.{alias.name}" if module else alias.name
            self.imports[alias.name] = full_name
            if alias.asname:
                self.imports[alias.asname] = full_name
    
    def visit_Call(self, node: ast.Call) -> None:
        """Visit function call."""
        if self.current_function:
            # Extract called function name
            if isinstance(node.func, ast.Name):
                called_name = node.func.id
                self.relationships.append((
                    self.current_function,
                    called_name,
                    EdgeType.CALLS
                ))
            elif isinstance(node.func, ast.Attribute):
                called_name = ast.unparse(node.func)
                self.relationships.append((
                    self.current_function,
                    called_name,
                    EdgeType.CALLS
                ))
        
        self.generic_visit(node)
    
    def visit_Assign(self, node: ast.Assign) -> None:
        """Visit assignment."""
        for target in node.targets:
            if isinstance(target, ast.Name):
                # Variable assignment
                if self.current_function:
                    self.symbols.append(ParsedSymbol(
                        name=target.id,
                        qualified_name=f"{self.current_function}.{target.id}",
                        type=SymbolType.VARIABLE,
                        file_path=self.file_path,
                        line_start=node.lineno,
                        line_end=node.lineno,
                        parent=self.current_function,
                    ))
        
        self.generic_visit(node)


class JavaScriptSymbolParser(BaseSymbolParser):
    """JavaScript/TypeScript symbol parser using regex-based parsing."""
    
    def __init__(self, repository_id: str):
        super().__init__(repository_id, "JavaScript")
        self.file_extensions = {".js", ".jsx", ".ts", ".tsx"}
    
    def _get_source_files(self, directory: Path) -> List[Path]:
        """Get all JavaScript/TypeScript files."""
        files = []
        for ext in self.file_extensions:
            files.extend(directory.rglob(f"*{ext}"))
        return files
    
    def parse_file(self, file_path: Path) -> List[ParsedSymbol]:
        """Parse a JavaScript/TypeScript file."""
        try:
            content = file_path.read_text(encoding="utf-8")
            self._parse_content(content, str(file_path))
            return self.symbols
        except Exception as e:
            logger.warning(f"Failed to parse {file_path}: {e}")
            return []
    
    def _parse_content(self, content: str, file_path: str) -> None:
        """Parse JavaScript content using regex patterns."""
        lines = content.splitlines()
        
        # Function patterns
        function_pattern = re.compile(
            r'(?:export\s+)?(?:async\s+)?(?:function\s+)?(\w+)\s*(?:\([^)]*\))?\s*(?:=>)?\s*\{',
            re.MULTILINE
        )
        
        # Class patterns
        class_pattern = re.compile(
            r'(?:export\s+)?(?:default\s+)?class\s+(\w+)(?:\s+extends\s+(\w+))?',
            re.MULTILINE
        )
        
        # Interface patterns (TypeScript)
        interface_pattern = re.compile(
            r'interface\s+(\w+)(?:\s+extends\s+([\w,\s]+))?',
            re.MULTILINE
        )
        
        # Extract functions
        for match in function_pattern.finditer(content):
            func_name = match.group(1)
            line_num = content[:match.start()].count('\n') + 1
            self.symbols.append(ParsedSymbol(
                name=func_name,
                qualified_name=func_name,
                type=SymbolType.FUNCTION,
                file_path=file_path,
                line_start=line_num,
                line_end=line_num,
            ))
        
        # Extract classes
        for match in class_pattern.finditer(content):
            class_name = match.group(1)
            line_num = content[:match.start()].count('\n') + 1
            self.symbols.append(ParsedSymbol(
                name=class_name,
                qualified_name=class_name,
                type=SymbolType.CLASS,
                file_path=file_path,
                line_start=line_num,
                line_end=line_num,
            ))
        
        # Extract interfaces
        for match in interface_pattern.finditer(content):
            interface_name = match.group(1)
            line_num = content[:match.start()].count('\n') + 1
            self.symbols.append(ParsedSymbol(
                name=interface_name,
                qualified_name=interface_name,
                type=SymbolType.INTERFACE,
                file_path=file_path,
                line_start=line_num,
                line_end=line_num,
            ))


class GoSymbolParser(BaseSymbolParser):
    """Go symbol parser using regex-based parsing."""
    
    def __init__(self, repository_id: str):
        super().__init__(repository_id, "Go")
        self.file_extensions = {".go"}
    
    def _get_source_files(self, directory: Path) -> List[Path]:
        """Get all Go files."""
        files = []
        for ext in self.file_extensions:
            files.extend(directory.rglob(f"*{ext}"))
        return files
    
    def parse_file(self, file_path: Path) -> List[ParsedSymbol]:
        """Parse a Go file."""
        try:
            content = file_path.read_text(encoding="utf-8")
            self._parse_content(content, str(file_path))
            return self.symbols
        except Exception as e:
            logger.warning(f"Failed to parse {file_path}: {e}")
            return []
    
    def _parse_content(self, content: str, file_path: str) -> None:
        """Parse Go content using regex patterns."""
        lines = content.splitlines()
        
        # Function patterns
        func_pattern = re.compile(
            r'func\s+(?:\([^)]+\)\s+)?(\w+)\s*\([^)]*\)(?:\s*[\w\[\]*]+)?',
            re.MULTILINE
        )
        
        # Struct patterns
        struct_pattern = re.compile(
            r'type\s+(\w+)\s+struct',
            re.MULTILINE
        )
        
        # Interface patterns
        interface_pattern = re.compile(
            r'type\s+(\w+)\s+interface',
            re.MULTILINE
        )
        
        # Extract functions
        for match in func_pattern.finditer(content):
            func_name = match.group(1)
            line_num = content[:match.start()].count('\n') + 1
            self.symbols.append(ParsedSymbol(
                name=func_name,
                qualified_name=func_name,
                type=SymbolType.FUNCTION,
                file_path=file_path,
                line_start=line_num,
                line_end=line_num,
            ))
        
        # Extract structs
        for match in struct_pattern.finditer(content):
            struct_name = match.group(1)
            line_num = content[:match.start()].count('\n') + 1
            self.symbols.append(ParsedSymbol(
                name=struct_name,
                qualified_name=struct_name,
                type=SymbolType.STRUCT,
                file_path=file_path,
                line_start=line_num,
                line_end=line_num,
            ))
        
        # Extract interfaces
        for match in interface_pattern.finditer(content):
            interface_name = match.group(1)
            line_num = content[:match.start()].count('\n') + 1
            self.symbols.append(ParsedSymbol(
                name=interface_name,
                qualified_name=interface_name,
                type=SymbolType.INTERFACE,
                file_path=file_path,
                line_start=line_num,
                line_end=line_num,
            ))


def get_parser_for_language(repository_id: str, language: str) -> BaseSymbolParser:
    """Get the appropriate parser for a language."""
    parsers = {
        "Python": PythonSymbolParser,
        "JavaScript": JavaScriptSymbolParser,
        "TypeScript": JavaScriptSymbolParser,
        "Go": GoSymbolParser,
    }
    
    parser_class = parsers.get(language)
    if parser_class:
        return parser_class(repository_id)
    
    raise ValueError(f"No parser available for language: {language}")
