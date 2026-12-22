"""
chunker.py — AST-aware semantic chunker for RepoBrain.

Produces function/class-level chunks for Python and JS/TS,
falling back to sliding-window chunks for other languages.

Chunk types:
  - function_def   — a single function/method definition
  - class_def      — a class definition (header + body)
  - code_window    — fixed-size sliding window (fallback)
  - file_header    — first N lines of any file (imports, module docstring)
"""
from __future__ import annotations

import ast
import re
from pathlib import Path


# ---------------------------------------------------------------------------
# AST-based Python chunker
# ---------------------------------------------------------------------------

def _chunk_python_ast(lines: list[str], path: str) -> list[dict]:
    """
    Extract function and class definitions from Python source using AST.
    Falls back to sliding window if AST parse fails.
    """
    source = "\n".join(lines)
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    chunks: list[dict] = []

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue

        start = node.lineno - 1  # 0-indexed
        end = getattr(node, "end_lineno", start + 1)  # 0-indexed exclusive

        # Include decorators
        if node.decorator_list:
            start = min(start, node.decorator_list[0].lineno - 1)

        chunk_lines = lines[start:end]
        content = "\n".join(chunk_lines).strip()
        if not content or len(content) < 10:
            continue

        chunk_type = (
            "function_def" if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            else "class_def"
        )

        # Build a rich header for context
        header = f"# File: {path}\n# Lines: {start + 1}-{end}\n"
        if isinstance(node, ast.ClassDef):
            header += f"# Class: {node.name}\n"
        else:
            header += f"# Function: {node.name}\n"

        chunks.append({
            "chunk_type": chunk_type,
            "symbol_name": node.name,
            "content": header + content,
            "start_line": start + 1,
            "end_line": end,
        })

    return chunks


# ---------------------------------------------------------------------------
# Regex-based JS/TS chunker
# ---------------------------------------------------------------------------

_JS_FUNCTION_RE = re.compile(
    r"^(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(",
    re.MULTILINE,
)
_JS_ARROW_RE = re.compile(
    r"^(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(",
    re.MULTILINE,
)
_JS_CLASS_RE = re.compile(
    r"^(?:export\s+)?(?:abstract\s+)?class\s+(\w+)",
    re.MULTILINE,
)
_JS_METHOD_RE = re.compile(
    r"^\s+(?:async\s+)?(?:static\s+)?(?:get\s+|set\s+)?(\w+)\s*\([^)]*\)\s*\{",
    re.MULTILINE,
)


def _chunk_js_regex(lines: list[str], path: str) -> list[dict]:
    """
    Extract function/class definitions from JS/TS using regex.
    Finds the opening brace and tracks brace depth to find the end.
    """
    source = "\n".join(lines)
    chunks: list[dict] = []

    def _find_block_end(src: str, start_pos: int) -> int:
        """Find the closing brace matching the first { after start_pos."""
        depth = 0
        i = start_pos
        while i < len(src):
            if src[i] == "{":
                depth += 1
            elif src[i] == "}":
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        return len(src) - 1

    def _pos_to_line(src: str, pos: int) -> int:
        return src[:pos].count("\n") + 1

    for pattern, chunk_type in [
        (_JS_CLASS_RE, "class_def"),
        (_JS_FUNCTION_RE, "function_def"),
        (_JS_ARROW_RE, "function_def"),
    ]:
        for m in pattern.finditer(source):
            name = m.group(1)
            brace_pos = source.find("{", m.end())
            if brace_pos == -1:
                continue
            end_pos = _find_block_end(source, brace_pos)
            start_line = _pos_to_line(source, m.start())
            end_line = _pos_to_line(source, end_pos)

            # Skip very short blocks (likely false positives)
            if end_line - start_line < 2:
                continue

            chunk_lines = lines[start_line - 1:end_line]
            content = "\n".join(chunk_lines).strip()
            if not content or len(content) < 15:
                continue

            header = f"// File: {path}\n// Lines: {start_line}-{end_line}\n// {chunk_type.replace('_', ' ').title()}: {name}\n"
            chunks.append({
                "chunk_type": chunk_type,
                "symbol_name": name,
                "content": header + content,
                "start_line": start_line,
                "end_line": end_line,
            })

    return chunks


# ---------------------------------------------------------------------------
# Sliding-window fallback
# ---------------------------------------------------------------------------

def _chunk_sliding_window(
    lines: list[str],
    path: str,
    max_lines: int = 60,
    overlap: int = 10,
) -> list[dict]:
    """Fixed-size sliding window — used for non-Python/JS files."""
    chunks: list[dict] = []
    start = 0
    while start < len(lines):
        end = min(start + max_lines, len(lines))
        content = "\n".join(lines[start:end]).strip()
        if content:
            chunks.append({
                "chunk_type": "code_window",
                "symbol_name": None,
                "content": content,
                "start_line": start + 1,
                "end_line": end,
            })
        if end >= len(lines):
            break
        start = max(start + max_lines - overlap, start + 1)
    return chunks


# ---------------------------------------------------------------------------
# File header chunk (always added for context)
# ---------------------------------------------------------------------------

def _chunk_file_header(lines: list[str], path: str, max_lines: int = 30) -> list[dict]:
    """Extract the first N lines as a file-header chunk (imports, module docstring)."""
    header_lines = lines[:max_lines]
    content = "\n".join(header_lines).strip()
    if not content or len(content) < 10:
        return []
    return [{
        "chunk_type": "file_header",
        "symbol_name": None,
        "content": f"# File: {path}\n{content}",
        "start_line": 1,
        "end_line": min(max_lines, len(lines)),
    }]


# ---------------------------------------------------------------------------
# Main Chunker class
# ---------------------------------------------------------------------------

class Chunker:
    """
    AST-aware semantic chunker.

    For Python: uses ast module to extract function/class definitions.
    For JS/TS:  uses regex to extract function/class definitions.
    For others: uses sliding-window fallback.

    Always adds a file_header chunk for import/module context.
    """

    def __init__(self, max_lines: int = 60, overlap: int = 10):
        self.max_lines = max_lines
        self.overlap = overlap

    def chunk_file(self, file_path: Path, display_path: str | None = None) -> list[dict]:
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return []

        lines = text.splitlines()
        if not lines:
            return []

        from app.utils.path_utils import sanitize_repo_path
        path_str = sanitize_repo_path(display_path or file_path.name)
        ext = file_path.suffix.lower()
        chunks: list[dict] = []

        # Always add file header for import/module context
        chunks.extend(_chunk_file_header(lines, path_str))

        # AST-aware chunking by language
        if ext == ".py":
            ast_chunks = _chunk_python_ast(lines, path_str)
            if ast_chunks:
                chunks.extend(ast_chunks)
            else:
                # AST failed — fall back to sliding window
                chunks.extend(_chunk_sliding_window(lines, path_str, self.max_lines, self.overlap))

        elif ext in (".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"):
            js_chunks = _chunk_js_regex(lines, path_str)
            if js_chunks:
                chunks.extend(js_chunks)
            else:
                chunks.extend(_chunk_sliding_window(lines, path_str, self.max_lines, self.overlap))

        else:
            # All other languages: sliding window
            chunks.extend(_chunk_sliding_window(lines, path_str, self.max_lines, self.overlap))

        # Deduplicate by (start_line, end_line)
        seen: set[tuple[int, int]] = set()
        deduped: list[dict] = []
        for c in chunks:
            key = (c.get("start_line", 0), c.get("end_line", 0))
            if key not in seen:
                seen.add(key)
                deduped.append(c)

        return deduped
