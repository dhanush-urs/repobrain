"""
java_parser.py — Java static analysis parser for RepoBrain.

Uses Tree-sitter Java as the primary parser, falling back cleanly to the
maintained regex parser (`java_parser_regex.JavaParser`) if Tree-sitter is
unavailable or fails on a file.
"""
from __future__ import annotations

from pathlib import Path

try:
    from app.parsers.java_treesitter_parser import JavaTreeSitterParser as _JavaTreeSitterParser
    _TREE_SITTER_AVAILABLE = True
except Exception:
    _JavaTreeSitterParser = None  # type: ignore[assignment]
    _TREE_SITTER_AVAILABLE = False

try:
    from app.parsers.java_parser_regex import JavaParser as _JavaRegexParser
    _REGEX_PARSER_AVAILABLE = True
except Exception:
    _JavaRegexParser = None  # type: ignore[assignment]
    _REGEX_PARSER_AVAILABLE = False


class JavaParser:
    """Java parser with Tree-sitter primary and regex fallback."""

    language = "Java"
    SUPPORTED_EXTENSIONS = {".java"}

    def __init__(self) -> None:
        self.language = "Java"
        self._ts_parser = None
        if _TREE_SITTER_AVAILABLE and _JavaTreeSitterParser is not None:
            try:
                self._ts_parser = _JavaTreeSitterParser()
            except Exception:
                self._ts_parser = None
        self._regex_parser = None

    @property
    def backend(self) -> str:
        if self._ts_parser is not None:
            return "tree-sitter (fallback: regex)"
        if _REGEX_PARSER_AVAILABLE:
            return "regex-fallback"
        return "unavailable"

    def supports(self, file_path: Path) -> bool:
        return Path(file_path).suffix.lower() == ".java"

    def parse(self, file_path: Path, rel_path: str | None = None) -> dict:
        if self._ts_parser is not None:
            try:
                result = self._ts_parser.parse(file_path, rel_path=rel_path)
            except TypeError:
                result = self._ts_parser.parse(file_path)
            except Exception:
                result = {"error": "tree-sitter exception"}
            if isinstance(result, dict) and not result.get("error"):
                return result

        if _REGEX_PARSER_AVAILABLE and _JavaRegexParser is not None:
            if self._regex_parser is None:
                self._regex_parser = _JavaRegexParser()
            try:
                return self._regex_parser.parse(file_path, rel_path=rel_path)
            except Exception as exc:
                return {
                    "symbols": [],
                    "dependencies": [],
                    "imports_list": "",
                    "error": f"Regex fallback failed: {exc}",
                }

        return {
            "symbols": [],
            "dependencies": [],
            "imports_list": "",
            "error": "No Java parser available",
        }
