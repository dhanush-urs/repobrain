"""
java_parser_regex.py — Regex-based fallback parser for Java source files.

Used when tree-sitter-java is unavailable or raises an error.
Extracts package, imports, classes/interfaces/enums/records, extends/implements,
methods, constructors, and basic method call references without external deps.
"""
from __future__ import annotations

import re
from pathlib import Path

_PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.*]+)\s*;", re.MULTILINE)
_TYPE_RE = re.compile(
    r"^\s*(?:(?:public|protected|private|abstract|final|static|sealed|non-sealed)\s+)*"
    r"(class|interface|enum|record)\s+(\w+)"
    r"(?:\s*<[^>]+>)?"
    r"(?:\s+extends\s+([\w.,\s<>]+?))?"
    r"(?:\s+implements\s+([\w.,\s<>]+?))?"
    r"\s*\{",
    re.MULTILINE,
)
_METHOD_RE = re.compile(
    r"^\s*(?:(?:public|protected|private|static|final|abstract|synchronized|native|default)\s+)*"
    r"(?:<[^>]+>\s+)?"
    r"(?:[\w\[\]<>.,?\s]+\s+)?(\w+)\s*\(([^)]*)\)\s*(?:throws\s+[\w.,\s]+)?\s*[{;]",
    re.MULTILINE,
)
_CALL_RE = re.compile(r"\b(?:(\w+)\.)?(\w+)\s*\(")
_JAVA_KEYWORDS = frozenset({
    "if", "else", "for", "while", "switch", "catch", "try", "finally", "return",
    "new", "throw", "super", "this", "synchronized", "assert", "case", "do",
    "class", "interface", "enum", "record", "package", "import", "extends", "implements",
})


def _split_types(raw: str | None) -> list[str]:
    if not raw:
        return []
    cleaned = re.sub(r"<[^>]*>", "", raw)
    return [p.strip().split(".")[-1] for p in cleaned.split(",") if p.strip()]


class JavaParser:
    """Regex-based fallback Java parser producing RepoBrain symbol/dependency dicts."""

    language = "Java"
    SUPPORTED_EXTENSIONS = {".java"}
    backend = "regex-fallback"

    def supports(self, file_path: Path) -> bool:
        return file_path.suffix.lower() == ".java"

    def parse(self, file_path: Path, rel_path: str | None = None) -> dict:
        try:
            source = Path(file_path).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            return {
                "symbols": [],
                "dependencies": [],
                "imports_list": "",
                "error": f"Failed to read file: {exc}",
            }

        lines = source.splitlines()
        symbols: list[dict] = []
        dependencies: list[dict] = []
        imports: list[str] = []

        # Strip block/line comments roughly while keeping newlines so line numbers stay accurate
        stripped = re.sub(
            r"/\*[\s\S]*?\*/|//[^\n]*",
            lambda m: "\n" * m.group(0).count("\n"),
            source,
        )

        pkg_match = _PACKAGE_RE.search(stripped)
        package_name = pkg_match.group(1) if pkg_match else ""

        for m in _IMPORT_RE.finditer(stripped):
            target = m.group(1).strip()
            line_no = stripped.count("\n", 0, m.start()) + 1
            imports.append(target)
            dependencies.append({
                "edge_type": "AST_IMPORT",
                "source_ref": package_name or None,
                "target_ref": target,
                "source_line": line_no,
                "line_start": line_no,
                "line_end": line_no,
                "status": "STATIC_VERIFIED",
                "basis": "REGEX_IMPORT_FALLBACK",
            })

        # Track brace-delimited type spans so methods get qualified names
        type_spans: list[tuple[int, int, str, str]] = []
        for m in _TYPE_RE.finditer(stripped):
            kind, name, ext_raw, impl_raw = m.group(1), m.group(2), m.group(3), m.group(4)
            start_line = stripped.count("\n", 0, m.start()) + 1
            # Walk braces to find closing line
            brace_idx = m.end() - 1
            depth = 0
            end_pos = len(stripped)
            for idx in range(brace_idx, len(stripped)):
                ch = stripped[idx]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end_pos = idx
                        break
            end_line = stripped.count("\n", 0, end_pos) + 1
            qual = f"{package_name}.{name}" if package_name else name
            sig = lines[start_line - 1].strip()[:200] if start_line <= len(lines) else f"{kind} {name}"
            symbols.append({
                "name": name,
                "qualified_name": name,
                "symbol_type": kind,
                "signature": sig,
                "start_line": start_line,
                "end_line": max(start_line, end_line),
                "scope": "package",
            })
            type_spans.append((start_line, max(start_line, end_line), name, qual))

            for base in _split_types(ext_raw):
                dependencies.append({
                    "edge_type": "INHERITS",
                    "source_symbol": name,
                    "source_ref": name,
                    "target_symbol": base,
                    "target_ref": base,
                    "source_line": start_line,
                    "line_start": start_line,
                    "line_end": start_line,
                    "status": "STATIC_INFERRED",
                    "basis": "REGEX_EXTENDS_FALLBACK",
                })
            for iface in _split_types(impl_raw):
                dependencies.append({
                    "edge_type": "IMPLEMENTS",
                    "source_symbol": name,
                    "source_ref": name,
                    "target_symbol": iface,
                    "target_ref": iface,
                    "source_line": start_line,
                    "line_start": start_line,
                    "line_end": start_line,
                    "status": "STATIC_INFERRED",
                    "basis": "REGEX_IMPLEMENTS_FALLBACK",
                })

        def _enclosing_type(line_no: int) -> str | None:
            candidates = [(e - s, name) for s, e, name, _ in type_spans if s <= line_no <= e]
            return min(candidates)[1] if candidates else None

        seen_methods: set[tuple[str, int]] = set()
        method_spans: list[tuple[int, int, str]] = []
        for m in _METHOD_RE.finditer(stripped):
            name = m.group(1)
            if name in _JAVA_KEYWORDS:
                continue
            start_line = stripped.count("\n", 0, m.start()) + 1
            if (name, start_line) in seen_methods:
                continue
            seen_methods.add((name, start_line))
            enclosing = _enclosing_type(start_line)
            qual = f"{enclosing}.{name}" if enclosing else name
            end_line = start_line
            if m.group(0).rstrip().endswith("{"):
                brace_idx = m.end() - 1
                depth = 0
                end_pos = brace_idx
                for idx in range(brace_idx, len(stripped)):
                    if stripped[idx] == "{":
                        depth += 1
                    elif stripped[idx] == "}":
                        depth -= 1
                        if depth == 0:
                            end_pos = idx
                            break
                end_line = stripped.count("\n", 0, end_pos) + 1
                method_spans.append((start_line, end_line, qual))
            sig = lines[start_line - 1].strip()[:200] if start_line <= len(lines) else f"{name}({m.group(2)})"
            sym_type = "constructor" if (enclosing and name == enclosing) else "method"
            symbols.append({
                "name": name,
                "qualified_name": qual,
                "symbol_type": sym_type,
                "signature": sig,
                "start_line": start_line,
                "end_line": max(start_line, end_line),
                "scope": "class" if enclosing else "file",
            })

        def _enclosing_method(line_no: int) -> str | None:
            candidates = [(e - s, qual) for s, e, qual in method_spans if s <= line_no <= e]
            return min(candidates)[1] if candidates else None

        defined_names = {s["name"] for s in symbols}
        for line_no, line in enumerate(stripped.splitlines(), start=1):
            caller = _enclosing_method(line_no)
            if not caller:
                continue
            for cm in _CALL_RE.finditer(line):
                recv, callee = cm.group(1), cm.group(2)
                if callee in _JAVA_KEYWORDS or callee == caller.split(".")[-1]:
                    continue
                # Skip method declarations themselves
                if re.search(rf"\b(public|protected|private|static|void)\b.*\b{re.escape(callee)}\s*\(", line):
                    continue
                status = "STATIC_VERIFIED" if callee in defined_names and (recv is None or recv == "this") else "STATIC_INFERRED"
                dependencies.append({
                    "edge_type": "CALLS",
                    "source_symbol": caller,
                    "source_ref": caller,
                    "target_symbol": f"{recv}.{callee}" if recv else callee,
                    "target_ref": callee,
                    "receiver": recv,
                    "source_line": line_no,
                    "line_start": line_no,
                    "line_end": line_no,
                    "status": status,
                    "basis": "REGEX_CALL_FALLBACK",
                })

        return {
            "symbols": symbols,
            "dependencies": dependencies,
            "imports_list": "\n".join(imports),
            "backend": "regex-fallback",
        }
