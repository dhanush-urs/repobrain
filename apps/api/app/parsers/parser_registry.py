"""Parser registry — single source of truth for registered language parsers."""
from __future__ import annotations

from pathlib import Path


class ParserRegistry:
    def __init__(self) -> None:
        self._parsers: list = []
        self._initialized = False

    def register(self, parser) -> None:
        cls_name = type(parser).__name__
        if any(type(p).__name__ == cls_name for p in self._parsers):
            return
        self._parsers.append(parser)

    def ensure_defaults(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        for mod_path, cls_name in [
            ("app.parsers.python_parser", "PythonParser"),
            ("app.parsers.javascript_parser", "JavaScriptParser"),
            ("app.parsers.java_parser", "JavaParser"),
            ("app.parsers.go_parser", "GoParser"),
        ]:
            try:
                mod = __import__(mod_path, fromlist=[cls_name])
                cls = getattr(mod, cls_name)
                self.register(cls())
            except Exception:
                continue

    def get_parser(self, file_path: Path):
        self.ensure_defaults()
        for parser in self._parsers:
            if parser.supports(file_path):
                return parser
        return None

    def describe(self) -> list[dict]:
        self.ensure_defaults()
        info = []
        for parser in self._parsers:
            exts = sorted(getattr(parser, "SUPPORTED_EXTENSIONS", []))
            backend = getattr(parser, "backend", None)
            if not backend:
                mod_name = type(parser).__module__
                if "python" in mod_name:
                    backend = "python-ast"
                elif "javascript" in mod_name:
                    backend = "tree-sitter"
                elif "go_parser" in mod_name:
                    backend = "tree-sitter-go"
                else:
                    backend = "native"
            info.append({
                "language": getattr(parser, "language", type(parser).__name__),
                "parser": type(parser).__name__,
                "extensions": exts,
                "backend": backend,
                "status": "unavailable" if backend == "unavailable" else "installed",
            })
        return info


parser_registry = ParserRegistry()
