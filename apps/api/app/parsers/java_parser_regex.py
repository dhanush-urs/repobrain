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
from .java_parser_regex import JavaParser as _JavaRegexParser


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
        if _TREE_SITTER_AVAILABLE:
            self._ts_parser = _JavaTreeSitterParser()
        else:
            self._ts_parser = None
        # Fallback regex parser
        self._regex_parser = None  # Lazy init

    def supports(self, file_path) -> bool:
        return file_path.suffix.lower() == ".java"

    def parse(self, file_path, rel_path: str = None) -> dict:
        # Try Tree-sitter first
        if self._ts_parser is not None:
            try:
                result = _JavaTreeSitterParser().parse(file_path)
                if not result.get("error"):
                    return result
            except Exception as exc:
                # Fall through to regex parser
                pass
        
        # Fallback to regex parser
        if self._regex_parser is None:
            from .java_parser_regex import JavaParser as _JavaRegexParser
            self._regex_parser = _JavaRegexParser()
        return self._regex_parser.parse(file_path)

    def supports(self, file_path) -> bool:
        return file_path.suffix.lower() == ".java"


# For backward compatibility, export the Tree-sitter parser as the default when available
if _TREE_SITTER_AVAILABLE:
    JavaParser = _JavaTreeSitterParser
else:
    from .java_parser_regex import JavaParser as _JavaRegexParser
    JavaParser = _JavaRegexParser