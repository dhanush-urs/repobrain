"""
go_parser.py — Tree-sitter Go static analysis parser for RepoBrain.

Extracts:
- Package declaration
- Imports (including explicit package aliases, blank/dot imports)
- Types: struct (including embedded struct INHERITS edges) & interface (with method specs)
- Top-level functions & receiver methods (qualified as Receiver.Method)
- Call sites: local package calls, receiver method calls (STATIC_VERIFIED when receiver
  type is in scope), package-aliased calls, and unresolved/dynamic calls
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import tree_sitter_go as tsg
from tree_sitter import Language, Parser

GO_LANGUAGE = Language(tsg.language())


def _unwrap_type_name(node, src: bytes) -> str:
    """Strip pointer/slice/generic decorations to recover bare Go type identifier."""
    if node is None:
        return ""
    if node.type == "pointer_type":
        for ch in node.children:
            if ch.type != "*":
                return _unwrap_type_name(ch, src)
    if node.type == "generic_type":
        t = node.child_by_field_name("type")
        if t is not None:
            return _unwrap_type_name(t, src)
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="replace").strip()


class GoTreeSitterParser:
    """Tree-sitter Go parser producing RepoBrain symbol/dependency dicts."""

    language = "Go"
    SUPPORTED_EXTENSIONS = {".go"}
    backend = "tree-sitter-go"

    def supports(self, file_path: Path) -> bool:
        return Path(file_path).suffix.lower() == ".go"

    def parse(self, file_path: Path, rel_path: str | None = None) -> dict[str, Any]:
        try:
            source = Path(file_path).read_text(encoding="utf-8", errors="replace")
            src_bytes = source.encode("utf-8")
        except Exception as exc:
            return {
                "symbols": [],
                "dependencies": [],
                "imports_list": "",
                "error": f"Failed to read file: {exc}",
            }

        parser = Parser(GO_LANGUAGE)
        tree = parser.parse(src_bytes)
        root = tree.root_node
        lines = source.splitlines()

        def text(node) -> str:
            return src_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace")

        def line_of(node) -> int:
            return node.start_point[0] + 1

        package_name = ""
        imports: list[str] = []
        import_aliases: dict[str, str] = {}  # alias/pkg_base -> import path
        symbols: list[dict[str, Any]] = []
        dependencies: list[dict[str, Any]] = []
        local_funcs: set[str] = set()
        local_types: set[str] = set()
        type_methods: dict[str, set[str]] = {}
        interface_methods: dict[str, list[str]] = {}

        # First pass: package, imports, type definitions, function/method declarations
        for child in root.children:
            if child.type == "package_clause":
                for sub in child.children:
                    if sub.type == "package_identifier":
                        package_name = text(sub).strip()
            elif child.type == "import_declaration":
                self._extract_imports(child, src_bytes, imports, import_aliases, dependencies, package_name)
            elif child.type == "type_declaration":
                for spec in child.children:
                    if spec.type != "type_spec":
                        continue
                    name_node = spec.child_by_field_name("name")
                    type_node = spec.child_by_field_name("type")
                    if name_node is None:
                        continue
                    tname = text(name_node).strip()
                    local_types.add(tname)
                    s_line = line_of(spec)
                    e_line = spec.end_point[0] + 1
                    sig = lines[s_line - 1].strip()[:200] if s_line <= len(lines) else f"type {tname}"
                    if type_node is not None and type_node.type == "struct_type":
                        sym_type = "struct"
                        # Embedded structs -> INHERITS (composition embedding)
                        self._extract_struct_embeds(type_node, tname, src_bytes, s_line, dependencies)
                    elif type_node is not None and type_node.type == "interface_type":
                        sym_type = "interface"
                        imethods = self._extract_interface_methods(type_node, tname, src_bytes, dependencies)
                        interface_methods[tname] = imethods
                    else:
                        sym_type = "type"

                    symbols.append({
                        "name": tname,
                        "qualified_name": tname,
                        "symbol_type": sym_type,
                        "signature": sig,
                        "start_line": s_line,
                        "end_line": e_line,
                        "scope": package_name or "package",
                        "summary": (
                            f"Interface methods: {', '.join(interface_methods[tname])}"
                            if sym_type == "interface" and interface_methods.get(tname)
                            else None
                        ),
                    })
            elif child.type == "function_declaration":
                name_node = child.child_by_field_name("name")
                if name_node is None:
                    continue
                fname = text(name_node).strip()
                local_funcs.add(fname)
                s_line = line_of(child)
                e_line = child.end_point[0] + 1
                sig = lines[s_line - 1].strip()[:200] if s_line <= len(lines) else f"func {fname}(...)"
                symbols.append({
                    "name": fname,
                    "qualified_name": fname,
                    "symbol_type": "function",
                    "signature": sig,
                    "start_line": s_line,
                    "end_line": e_line,
                    "scope": package_name or "package",
                })
            elif child.type == "method_declaration":
                name_node = child.child_by_field_name("name")
                recv_node = child.child_by_field_name("receiver")
                if name_node is None:
                    continue
                mname = text(name_node).strip()
                recv_type = ""
                if recv_node is not None:
                    for p in recv_node.children:
                        if p.type == "parameter_declaration":
                            recv_type = _unwrap_type_name(p.child_by_field_name("type"), src_bytes)
                            break
                qname = f"{recv_type}.{mname}" if recv_type else mname
                if recv_type:
                    type_methods.setdefault(recv_type, set()).add(mname)
                s_line = line_of(child)
                e_line = child.end_point[0] + 1
                sig = lines[s_line - 1].strip()[:200] if s_line <= len(lines) else f"func {qname}(...)"
                symbols.append({
                    "name": mname,
                    "qualified_name": qname,
                    "symbol_type": "method",
                    "signature": sig,
                    "start_line": s_line,
                    "end_line": e_line,
                    "scope": recv_type or package_name or "package",
                })

        # Second pass: walk function/method bodies for CALLS (with receiver + param var type tracking)
        for child in root.children:
            if child.type not in ("function_declaration", "method_declaration"):
                continue
            name_node = child.child_by_field_name("name")
            body_node = child.child_by_field_name("body")
            if name_node is None or body_node is None:
                continue

            var_types: dict[str, str] = {}
            source_sym = text(name_node).strip()
            if child.type == "method_declaration":
                recv_node = child.child_by_field_name("receiver")
                if recv_node is not None:
                    for p in recv_node.children:
                        if p.type == "parameter_declaration":
                            rtype = _unwrap_type_name(p.child_by_field_name("type"), src_bytes)
                            rname_node = p.child_by_field_name("name")
                            if rtype:
                                source_sym = f"{rtype}.{source_sym}"
                                if rname_node is not None:
                                    var_types[text(rname_node).strip()] = rtype
                            break

            # Track parameter types for slightly richer receiver resolution
            params_node = child.child_by_field_name("parameters")
            if params_node is not None:
                for p in params_node.children:
                    if p.type == "parameter_declaration":
                        ptype = _unwrap_type_name(p.child_by_field_name("type"), src_bytes)
                        pname_node = p.child_by_field_name("name")
                        if ptype and pname_node is not None:
                            var_types[text(pname_node).strip()] = ptype

            self._walk_calls(
                body_node, src_bytes, source_sym, var_types,
                local_funcs, type_methods, import_aliases, dependencies,
            )

        return {
            "symbols": symbols,
            "dependencies": dependencies,
            "imports_list": "\n".join(imports),
            "package": package_name,
            "backend": "tree-sitter-go",
        }

    def _extract_imports(
        self,
        decl_node,
        src: bytes,
        imports: list[str],
        import_aliases: dict[str, str],
        dependencies: list[dict[str, Any]],
        package_name: str,
    ) -> None:
        stack = [decl_node]
        while stack:
            n = stack.pop()
            if n.type == "import_spec":
                path_node = n.child_by_field_name("path")
                name_node = n.child_by_field_name("name")
                if path_node is not None:
                    mod_path = src[path_node.start_byte:path_node.end_byte].decode("utf-8", errors="replace").strip('"`')
                    alias = src[name_node.start_byte:name_node.end_byte].decode("utf-8", errors="replace").strip() if name_node is not None else ""
                    effective_alias = alias if alias and alias not in ("_", ".") else mod_path.rsplit("/", 1)[-1]
                    imports.append(mod_path)
                    if effective_alias:
                        import_aliases[effective_alias] = mod_path
                    ln = n.start_point[0] + 1
                    dependencies.append({
                        "edge_type": "AST_IMPORT",
                        "source_ref": package_name or None,
                        "target_ref": mod_path,
                        "target_qualified": mod_path,
                        "source_line": ln,
                        "line_start": ln,
                        "line_end": ln,
                        "status": "STATIC_VERIFIED",
                        "basis": "AST_GO_IMPORT",
                    })
                continue
            stack.extend(reversed(n.children))

    def _extract_struct_embeds(
        self,
        struct_node,
        struct_name: str,
        src: bytes,
        start_line: int,
        dependencies: list[dict[str, Any]],
    ) -> None:
        for ch in struct_node.children:
            if ch.type == "field_declaration_list":
                for field in ch.children:
                    if field.type != "field_declaration":
                        continue
                    # Embedded field has a type and no field name
                    if field.child_by_field_name("name") is None:
                        t_node = field.child_by_field_name("type")
                        emb = _unwrap_type_name(t_node, src)
                        if emb and emb not in ("struct{}", "interface{}"):
                            emb_short = emb.rsplit(".", 1)[-1]
                            ln = field.start_point[0] + 1
                            dependencies.append({
                                "edge_type": "INHERITS",
                                "source_symbol": struct_name,
                                "source_ref": struct_name,
                                "target_symbol": emb_short,
                                "target_qualified": emb,
                                "target_ref": emb_short,
                                "source_line": ln,
                                "line_start": ln,
                                "line_end": ln,
                                "status": "STATIC_VERIFIED",
                                "basis": "AST_GO_EMBED",
                            })

    def _extract_interface_methods(
        self,
        iface_node,
        iface_name: str,
        src: bytes,
        dependencies: list[dict[str, Any]],
    ) -> list[str]:
        methods: list[str] = []
        for ch in iface_node.children:
            if ch.type == "method_elem":
                nm = ch.child_by_field_name("name")
                if nm is not None:
                    methods.append(src[nm.start_byte:nm.end_byte].decode("utf-8", errors="replace").strip())
            elif ch.type == "type_elem":
                emb = _unwrap_type_name(ch, src)
                if emb:
                    ln = ch.start_point[0] + 1
                    dependencies.append({
                        "edge_type": "INHERITS",
                        "source_symbol": iface_name,
                        "source_ref": iface_name,
                        "target_symbol": emb.rsplit(".", 1)[-1],
                        "target_qualified": emb,
                        "target_ref": emb.rsplit(".", 1)[-1],
                        "source_line": ln,
                        "line_start": ln,
                        "line_end": ln,
                        "status": "STATIC_VERIFIED",
                        "basis": "AST_GO_IFACE_EMBED",
                    })
        return methods

    def _walk_calls(
        self,
        node,
        src: bytes,
        source_sym: str,
        var_types: dict[str, str],
        local_funcs: set[str],
        type_methods: dict[str, set[str]],
        import_aliases: dict[str, str],
        dependencies: list[dict[str, Any]],
    ) -> None:
        if node.type == "call_expression":
            fn = node.child_by_field_name("function")
            if fn is not None:
                ln = node.start_point[0] + 1
                col = node.start_point[1]
                if fn.type == "identifier":
                    callee = src[fn.start_byte:fn.end_byte].decode("utf-8", errors="replace").strip()
                    if callee in local_funcs:
                        status, tqual, basis = "STATIC_VERIFIED", callee, "AST_CALL_RESOLUTION"
                    else:
                        status, tqual, basis = "STATIC_INFERRED", None, "AST_CALL_RESOLUTION"
                    dependencies.append({
                        "edge_type": "CALLS",
                        "source_symbol": source_sym,
                        "source_ref": source_sym,
                        "target_symbol": callee,
                        "target_ref": callee,
                        "target_qualified": tqual,
                        "receiver": None,
                        "source_line": ln,
                        "source_column": col,
                        "line_start": ln,
                        "line_end": ln,
                        "status": status,
                        "basis": basis,
                    })
                elif fn.type == "selector_expression":
                    op_node = fn.child_by_field_name("operand")
                    fld_node = fn.child_by_field_name("field")
                    if op_node is not None and fld_node is not None:
                        recv_expr = src[op_node.start_byte:op_node.end_byte].decode("utf-8", errors="replace").strip()
                        method = src[fld_node.start_byte:fld_node.end_byte].decode("utf-8", errors="replace").strip()
                        # Resolve receiver: variable of known struct type vs imported package alias vs dynamic
                        recv_root = recv_expr.split(".")[0]
                        if recv_expr in var_types:
                            rtype = var_types[recv_expr]
                            tqual = f"{rtype}.{method}"
                            if method in type_methods.get(rtype, set()):
                                status = "STATIC_VERIFIED"
                            else:
                                # Method may be promoted via embedded struct or defined in another file of same package
                                status = "STATIC_INFERRED"
                            dependencies.append({
                                "edge_type": "CALLS",
                                "source_symbol": source_sym,
                                "source_ref": source_sym,
                                "target_symbol": f"{recv_expr}.{method}",
                                "target_ref": method,
                                "target_qualified": tqual,
                                "receiver": recv_expr,
                                "source_line": ln,
                                "source_column": col,
                                "line_start": ln,
                                "line_end": ln,
                                "status": status,
                                "basis": "AST_GO_METHOD_CALL",
                            })
                        elif recv_root in import_aliases:
                            pkg_path = import_aliases[recv_root]
                            dependencies.append({
                                "edge_type": "CALLS",
                                "source_symbol": source_sym,
                                "source_ref": source_sym,
                                "target_symbol": f"{recv_expr}.{method}",
                                "target_ref": method,
                                "target_qualified": f"{pkg_path}.{method}",
                                "receiver": recv_expr,
                                "source_line": ln,
                                "source_column": col,
                                "line_start": ln,
                                "line_end": ln,
                                "status": "STATIC_VERIFIED",
                                "basis": "AST_GO_PKG_CALL",
                            })
                        else:
                            # Unknown/chained/interface receiver — mark inferred, never claim verified
                            dependencies.append({
                                "edge_type": "CALLS",
                                "source_symbol": source_sym,
                                "source_ref": source_sym,
                                "target_symbol": f"{recv_expr}.{method}",
                                "target_ref": method,
                                "target_qualified": None,
                                "receiver": recv_expr,
                                "source_line": ln,
                                "source_column": col,
                                "line_start": ln,
                                "line_end": ln,
                                "status": "STATIC_INFERRED",
                                "basis": "AST_GO_SELECTOR_INFERRED",
                            })

        for ch in node.children:
            self._walk_calls(
                ch, src, source_sym, var_types,
                local_funcs, type_methods, import_aliases, dependencies,
            )


GoParser = GoTreeSitterParser
