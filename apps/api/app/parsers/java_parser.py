"""
java_parser.py — Java static analysis parser for RepoBrain.

This is a wrapper that uses Tree-sitter Java as the primary parser,
with the original regex-based parser as a fallback.
"""

from __future__ import annotations

from pathlib import Path

# Try to use Tree-sitter parser first (more accurate)
try:
    from app.parsers.java_treesitter_parser import JavaTreeSitterParser as _JavaTreeSitterParser
    _TREE_SITTER_AVAILABLE = True
except Exception:
    _TREE_SITTER_AVAILABLE = False

# Fallback to regex-based parser
_REGEX_PARSER_AVAILABLE = False
try:
    from .java_parser_regex import JavaParser as _JavaRegexParser
    _REGEX_PARSER_AVAILABLE = True
except Exception:
    pass


class JavaParser:
    """
    Java static analysis parser with Tree-sitter primary, regex fallback.
    
    Produces:
    - symbols: class/interface/method definitions with qualified names
    - dependencies: import (compile-time), CALLS (runtime), event_trigger (event-driven)
    - imports_list: newline-separated import targets for fast fallback inference
    """

    language = "Java"
    SUPPORTED_EXTENSIONS = {".java"}

    def __init__(self):
        self.language = "Java"
        # Initialize Tree-sitter parser if available
        self._ts_parser = None
        if _TREE_SITTER_AVAILABLE:
            try:
                self._ts_parser = JavaTreeSitterParser()
            except Exception:
                self._ts_parser = None
        # Fallback regex parser (lazy init)
        self._regex_parser = None

    def supports(self, file_path) -> bool:
        return file_path.suffix.lower() == ".java"

    def parse(self, file_path, rel_path: str = None) -> dict:
        # Try Tree-sitter first
        if _TREE_SITTER_AVAILABLE:
            try:
                ts_parser = JavaTreeSitterParser()
                result = ts_parser.parse(file_path)
                if not result.get("error"):
                    return result
            except Exception:
                # Fall through to regex parser
                pass
        
        # Fallback to regex parser
        if _REGEX_PARSER_AVAILABLE:
            try:
                from .java_parser_regex import JavaParser as _JavaRegexParser
                regex_parser = _JavaRegexParser()
                return regex_parser.parse(file_path)
            except Exception:
                pass
        
        # If both fail, return empty result
        return {
            "symbols": [],
            "dependencies": [],
            "imports_list": "",
            "error": "Both Tree-sitter and regex parsers failed",
        }

    def supports(self, file_path) -> bool:
        return file_path.suffix.lower() == ".java"


# For backward compatibility, export the Tree-sitter parser as the default when available
try:
    from app.parsers.java_treesitter_parser import JavaTreeSitterParser
    JavaParser = JavaTreeSitterParser
except Exception:
    try:
        from .java_parser_regex import JavaParser
    except Exception:
        pass