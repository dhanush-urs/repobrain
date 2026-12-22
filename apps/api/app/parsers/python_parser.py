import ast
import re
from pathlib import Path
from typing import Optional, List, Any
from datetime import datetime

from app.schemas.orm_database import (
    OrmFramework, OrmRelationshipType, DatabaseEngine,
    OrmModelEvidence, RepositoryEvidence, DatabaseClientEvidence,
    OrmQueryEvidence, RawSqlEvidence, DatabaseEngineEvidence,
    OrmColumnEvidence, OrmRelationshipEvidence, OrmEvidence
)
from app.schemas.repository_brain import EvidenceStatus, EvidenceRef


class PythonParser:
    language = "Python"
    SUPPORTED_EXTENSIONS = (".py",)
    backend = "python-ast"

    def supports(self, file_path: Path) -> bool:
        return file_path.suffix.lower() == ".py"

    def parse(self, file_path: Path, rel_path: str = None) -> dict:
        try:
            source = file_path.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            return {
                "symbols": [],
                "dependencies": [],
                "error": f"Failed to read file: {exc}",
            }

        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            return {
                "symbols": [],
                "dependencies": [],
                "error": f"Python syntax error: {exc}",
            }

        source_lines = source.splitlines()
        symbols = []
        dependencies = []
        import_aliases: dict[str, str] = {}
        imported_names: set[str] = set()
        effective_module: str = ""

        current_module_parts = []
        if rel_path:
            rel_parts = rel_path.split("/")
            if rel_parts[-1].endswith(".py"):
                rel_parts[-1] = rel_parts[-1][:-3]
            if rel_parts[-1] == "__init__":
                rel_parts.pop()
            current_module_parts = rel_parts

        # Track context for symbol resolution
        local_function_names: set[str] = set()
        local_class_names: set[str] = set()
        class_methods: dict[str, list[str]] = {}  # class_name -> [method_names]
        current_class: str | None = None
        current_function: str | None = None
        local_symbols: dict[str, str] = {}  # simple_name -> qualified_name
        qual_to_simple: dict[str, str] = {}  # qualified_name -> simple_name
        # Track class attributes for READS/WRITES/ACCESSES
        class_attributes: dict[str, set[str]] = {}  # class_name -> {attr_names}
        # Track route decorators for HANDLES edges
        route_decorators: list[dict] = []  # route info for HANDLES edge creation

        def get_enclosing_class(node: ast.AST) -> str | None:
            """Find the enclosing class name for a node by walking up parent chain."""
            parent = getattr(node, 'parent', None)
            while parent:
                if isinstance(parent, ast.ClassDef):
                    return parent.name
                parent = getattr(parent, 'parent', None)
            return None

        def get_qualified_name(node: ast.AST, name: str, symbol_type: str) -> str:
            """Build qualified name based on current context."""
            enclosing_class = get_enclosing_class(node)
            if enclosing_class and current_function:
                return f"{enclosing_class}.{current_function}"
            elif enclosing_class:
                return f"{enclosing_class}.{name}"
            elif current_function:
                return f"{current_function}"
            elif current_module_parts:
                return ".".join(current_module_parts + [name])
            return name

        def get_snippet(line_start: int, line_end: int) -> str:
            """Extract code snippet for evidence."""
            start = max(0, line_start - 1)
            end = min(len(source_lines), line_end)
            return "\n".join(source_lines[start:end])

        def find_enclosing_function(node: ast.AST) -> str | None:
            """Find the enclosing function name for a node."""
            # Walk up the AST to find enclosing function/class
            parent = getattr(node, 'parent', None)
            while parent:
                if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    enclosing_class = get_enclosing_class(parent)
                    if enclosing_class:
                        return f"{enclosing_class}.{parent.name}"
                    return parent.name
                elif isinstance(parent, ast.ClassDef):
                    return parent.name
                parent = getattr(parent, 'parent', None)
            # Module-level call - return module name
            if current_module_parts:
                return ".".join(current_module_parts)
            return current_function

        # Regex patterns for route decorators
        _FASTAPI_ROUTE_PATTERNS = [
            (r'(?:app|router|api)\.(get|post|put|delete|patch|options|head)\s*\(\s*["\']([^"\']+)["\']', "FastAPI"),
        ]
        _FLASK_ROUTE_PATTERNS = [
            (r'(?:app|bp|blueprint)\.route\s*\(\s*["\']([^"\']+)["\']\s*(?:,\s*methods\s*=\s*\[([^\]]+)\])?', "Flask"),
        ]
        _DJANGO_ROUTE_PATTERNS = [
            (r'(?:path|re_path)\s*\(\s*r?["\']([^"\']+)["\']', "Django"),
        ]

        # First pass: collect all symbols and build context
        for node in ast.walk(tree):
            # Set parent references for context tracking
            for child in ast.iter_child_nodes(node):
                child.parent = node

            if isinstance(node, ast.FunctionDef):
                qual_name = get_qualified_name(node, node.name, "function")
                local_function_names.add(node.name)
                local_symbols[node.name] = qual_name
                qual_to_simple[qual_name] = node.name
                # Track class methods
                enclosing_class = get_enclosing_class(node)
                if enclosing_class:
                    class_methods.setdefault(enclosing_class, []).append(node.name)
                symbols.append(
                    {
                        "name": node.name,
                        "qualified_name": qual_name,
                        "symbol_type": "function",
                        "signature": self._build_function_signature(node),
                        "start_line": getattr(node, "lineno", 0),
                        "end_line": getattr(node, "end_lineno", getattr(node, "lineno", 0)),
                    }
                )

            elif isinstance(node, ast.AsyncFunctionDef):
                qual_name = get_qualified_name(node, node.name, "async_function")
                local_function_names.add(node.name)
                local_symbols[node.name] = qual_name
                qual_to_simple[qual_name] = node.name
                # Track class methods
                enclosing_class = get_enclosing_class(node)
                if enclosing_class:
                    class_methods.setdefault(enclosing_class, []).append(node.name)
                symbols.append(
                    {
                        "name": node.name,
                        "qualified_name": qual_name,
                        "symbol_type": "async_function",
                        "signature": self._build_function_signature(node, async_fn=True),
                        "start_line": getattr(node, "lineno", 0),
                        "end_line": getattr(node, "end_lineno", getattr(node, "lineno", 0)),
                        "summary": ast.get_docstring(node),
                    }
                )

            # Detect route decorators for both FunctionDef and AsyncFunctionDef
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Check decorators for route patterns
                for decorator in node.decorator_list:
                    deco_source = ast.unparse(decorator) if hasattr(ast, 'unparse') else ""
                    
                    # FastAPI patterns
                    for pattern, framework in _FASTAPI_ROUTE_PATTERNS:
                        match = re.search(pattern, deco_source)
                        if match:
                            if len(match.groups()) >= 2:
                                method = match.group(1).upper()
                                path = match.group(2)
                            else:
                                method = match.group(1).upper() if match.group(1).isalpha() else "GET"
                                path = "/"  # fallback
                            route_decorators.append({
                                "handler_name": node.name,
                                "handler_qualified": qual_name,
                                "method": method,
                                "path": path,
                                "framework": framework,
                                "line": node.lineno,
                                "decorator_source": deco_source.strip(),
                            })
                            break
                    
                    # Flask patterns
                    for pattern, framework in _FLASK_ROUTE_PATTERNS:
                        match = re.search(pattern, deco_source)
                        if match:
                            if len(match.groups()) >= 2:
                                path = match.group(1)
                                methods = match.group(2) if len(match.groups()) > 2 else None
                                if methods:
                                    # Parse methods from list like ['GET', 'POST']
                                    method = methods.strip().strip("'\"")
                                else:
                                    method = "GET"
                            else:
                                method = "GET"
                                path = match.group(1) if match.group(1) else "/"
                            route_decorators.append({
                                "handler_name": node.name,
                                "handler_qualified": qual_name,
                                "method": method.upper(),
                                "path": path,
                                "framework": framework,
                                "line": node.lineno,
                                "decorator_source": deco_source.strip(),
                            })
                            break
                        
                    # Django patterns (in decorators, rare)
                    for pattern, framework in _DJANGO_ROUTE_PATTERNS:
                        match = re.search(pattern, deco_source)
                        if match:
                            # Django path() or re_path() - typically in urlpatterns list
                            # We'll handle this differently - mark the function as a route handler
                            pass

            elif isinstance(node, ast.ClassDef):
                local_class_names.add(node.name)
                qual_name = get_qualified_name(node, node.name, "class")
                local_symbols[node.name] = qual_name
                qual_to_simple[qual_name] = node.name
                # Initialize class attributes tracking
                class_attributes[node.name] = set()
                # Extract class attributes
                for item in node.body:
                    if isinstance(item, (ast.AnnAssign, ast.Assign)):
                        if isinstance(item, ast.AnnAssign) and item.target:
                            if isinstance(item.target, ast.Name):
                                class_attributes[node.name].add(item.target.id)
                        elif isinstance(item, ast.Assign):
                            for target in item.targets:
                                if isinstance(target, ast.Name):
                                    class_attributes[node.name].add(target.id)
                                elif isinstance(target, ast.Attribute):
                                    class_attributes[node.name].add(target.attr)
                symbols.append(
                    {
                        "name": node.name,
                        "qualified_name": qual_name,
                        "symbol_type": "class",
                        "signature": self._build_class_signature(node),
                        "start_line": getattr(node, "lineno", 0),
                        "end_line": getattr(node, "end_lineno", getattr(node, "lineno", 0)),
                        "summary": ast.get_docstring(node),
                    }
                )
                # Emit INHERITS edges for base classes (enables override/dynamic-dispatch resolution)
                for base in node.bases:
                    base_expr = ""
                    if isinstance(base, ast.Name):
                        base_expr = base.id
                    elif isinstance(base, ast.Attribute):
                        base_expr = ast.unparse(base) if hasattr(ast, "unparse") else base.attr
                    if base_expr and base_expr not in ("object", "ABC", "Protocol", "Generic"):
                        base_short = base_expr.rsplit(".", 1)[-1]
                        base_ln = getattr(base, "lineno", getattr(node, "lineno", 0))
                        dependencies.append(
                            {
                                "edge_type": "INHERITS",
                                "source_symbol": qual_name,
                                "source_ref": node.name,
                                "target_symbol": base_short,
                                "target_ref": base_short,
                                "target_qualified": base_expr if "." in base_expr else None,
                                "source_line": base_ln,
                                "line_start": base_ln,
                                "line_end": base_ln,
                                "status": "STATIC_VERIFIED" if base_short in local_class_names else "STATIC_INFERRED",
                                "basis": "AST_CLASS_BASE",
                            }
                        )

            elif isinstance(node, ast.Import):
                for alias in node.names:
                    module = alias.name
                    asname = alias.asname or module.split(".")[0]
                    import_aliases[asname] = module
                    imported_names.add(asname)
                    dependencies.append(
                        {
                            "edge_type": "AST_IMPORT",
                            "source_ref": None,
                            "target_ref": module,
                        }
                    )

            elif isinstance(node, ast.ImportFrom):
                module_name = node.module or ""
                level = node.level
                
                if level > 0 and current_module_parts:
                    parent_parts = current_module_parts[:-(level)] if level <= len(current_module_parts) else []
                    resolved_module = ".".join(parent_parts + ([module_name] if module_name else []))
                    effective_module = resolved_module
                elif level > 0:
                    relative_prefix = "." * level
                    effective_module = f"{relative_prefix}{module_name}" if module_name else relative_prefix
                else:
                    effective_module = module_name

                for alias in node.names:
                    imported_names.add(alias.asname or alias.name)
                    dependencies.append(
                        {
                            "edge_type": "AST_IMPORT",
                            "source_ref": effective_module or None,
                            "target_ref": f"{effective_module}.{alias.name}" if effective_module else alias.name,
                        }
                    )

            # Detect route decorators for HANDLES edges
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Check decorators for route patterns
                for decorator in node.decorator_list:
                    deco_source = ast.unparse(decorator) if hasattr(ast, 'unparse') else ""
                    
                    # FastAPI patterns
                    for pattern, framework in _FASTAPI_ROUTE_PATTERNS:
                        match = re.search(pattern, deco_source)
                        if match:
                            if len(match.groups()) >= 2:
                                method = match.group(1).upper()
                                path = match.group(2)
                            else:
                                method = match.group(1).upper() if match.group(1).isalpha() else "GET"
                                path = "/"  # fallback
                            route_decorators.append({
                                "handler_name": node.name,
                                "handler_qualified": get_qualified_name(node, node.name, "function"),
                                "method": method,
                                "path": path,
                                "framework": framework,
                                "line": node.lineno,
                                "decorator_source": deco_source.strip(),
                            })
                            break
                    
                    # Flask patterns
                    for pattern, framework in _FLASK_ROUTE_PATTERNS:
                        match = re.search(pattern, deco_source)
                        if match:
                            if len(match.groups()) >= 2:
                                path = match.group(1)
                                methods = match.group(2) if len(match.groups()) > 2 else None
                                if methods:
                                    # Parse methods from list like ['GET', 'POST']
                                    method = methods.strip().strip("'\"")
                                else:
                                    method = "GET"
                            else:
                                method = "GET"
                                path = match.group(1) if match.group(1) else "/"
                            route_decorators.append({
                                "handler_name": node.name,
                                "handler_qualified": get_qualified_name(node, node.name, "function"),
                                "method": method.upper(),
                                "path": path,
                                "framework": framework,
                                "line": node.lineno,
                                "decorator_source": deco_source.strip(),
                            })
                            break
                    
                    # Django patterns (in decorators, rare)
                    for pattern, framework in _DJANGO_ROUTE_PATTERNS:
                        match = re.search(pattern, deco_source)
                        if match:
                            # Django path() or re_path() - typically in urlpatterns list
                            # We'll handle this differently - mark the function as a route handler
                            pass

        # Also detect Django urlpatterns list in module-level assignments
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "urlpatterns":
                        # Found urlpatterns assignment
                        if isinstance(node.value, ast.List):
                            for elt in node.value.elts:
                                if isinstance(elt, ast.Call):
                                    # Check if it's path() or re_path()
                                    func_name = ""
                                    if isinstance(elt.func, ast.Name):
                                        func_name = elt.func.id
                                    elif isinstance(elt.func, ast.Attribute):
                                        func_name = elt.func.attr
                                    
                                    if func_name in ("path", "re_path"):
                                        # Extract path and view function
                                        if elt.args:
                                            path_arg = elt.args[0]
                                            if isinstance(path_arg, ast.Constant) and isinstance(path_arg.value, str):
                                                path = path_arg.value
                                            else:
                                                path = "/"
                                            
                                            # Find the view function (second argument)
                                            view_func = ""
                                            if len(elt.args) > 1:
                                                view_arg = elt.args[1]
                                                if isinstance(view_arg, ast.Name):
                                                    view_func = view_arg.id
                                                elif isinstance(view_arg, ast.Attribute):
                                                    view_func = view_arg.attr
                                            
                                            if view_func:
                                                route_decorators.append({
                                                    "handler_name": view_func,
                                                    "handler_qualified": view_func,
                                                    "method": "GET",  # Django doesn't specify method in path()
                                                    "path": path,
                                                    "framework": "Django",
                                                    "line": elt.lineno,
                                                    "decorator_source": f"urlpatterns: path('{path}', {view_func})",
                                                })

        # Second pass: extract calls and other relationships with context
        for node in ast.walk(tree):
            source_symbol = find_enclosing_function(node)
            if not source_symbol:
                # Try to find from class context
                enclosing_class = get_enclosing_class(node)
                if enclosing_class:
                    source_symbol = enclosing_class

            source_line = getattr(node, "lineno", 0)
            source_column = getattr(node, "col_offset", 0)
            source_context = get_snippet(max(1, source_line - 2), source_line + 1)
            line_start = source_line
            line_end = getattr(node, "end_lineno", source_line)

            # CONSTRUCTS: Class instantiation - ClassName()
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                name = node.func.id
                if name in local_class_names or (name[0].isupper() and name not in imported_names):
                    # This is likely a class instantiation
                    target_symbol = name
                    target_ref = name
                    target_qualified = local_symbols.get(name)
                    
                    if name in local_class_names:
                        status = "STATIC_VERIFIED"
                    else:
                        status = "STATIC_INFERRED"
                    
                    dependencies.append(
                        {
                            "edge_type": "CONSTRUCTS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": None,
                            "source_line": source_line,
                            "source_column": source_column,
                            "line_start": line_start,
                            "line_end": line_end,
                            "status": status,
                            "basis": "AST_NEW_RESOLUTION",
                            "source_context": source_context,
                        }
                    )

            # CALLS: Function/method calls
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    # func() - local or imported function
                    name = node.func.id
                    target_symbol = name
                    target_ref = name
                    
                    if name in imported_names:
                        status = "STATIC_VERIFIED" if name in import_aliases or any(name in v for v in import_aliases.values()) else "STATIC_INFERRED"
                    elif name in local_function_names:
                        status = "STATIC_VERIFIED"
                    elif name in local_class_names:
                        status = "STATIC_VERIFIED"  # Could be class instantiation (already handled above)
                    else:
                        status = "STATIC_INFERRED"
                        
                    target_qualified = None
                    if name in import_aliases:
                        target_qualified = f"{import_aliases[name]}.{name}"
                    elif effective_module and name:
                        # Try to resolve from imports
                        for imp_mod, imp_name in import_aliases.items():
                            if imp_name == name:
                                target_qualified = f"{imp_mod}.{name}"
                                break
                    elif name in local_symbols:
                        # Local function/class method - get qualified name
                        target_qualified = local_symbols[name]
                    
                    dependencies.append(
                        {
                            "edge_type": "CALLS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": None,
                            "source_line": source_line,
                            "source_column": source_column,
                            "line_start": line_start,
                            "line_end": line_end,
                            "status": status,
                            "basis": "AST_CALL_RESOLUTION",
                            "source_context": source_context,
                        }
                    )
                    
                elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                    # obj.method() or Module.function()
                    obj = node.func.value.id
                    method = node.func.attr
                    target_symbol = method
                    target_ref = method
                    receiver = obj
                    
                    if obj in import_aliases:
                        status = "STATIC_VERIFIED"
                        target_qualified = f"{import_aliases[obj]}.{method}"
                    elif obj == "self":
                        enclosing_cls = get_enclosing_class(node)
                        if enclosing_cls and method in class_methods.get(enclosing_cls, []):
                            status = "STATIC_VERIFIED"
                            target_qualified = f"{enclosing_cls}.{method}"
                        else:
                            status = "STATIC_INFERRED"
                            target_qualified = None
                    elif obj and obj[0].isupper() and obj in local_class_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = f"{obj}.{method}"
                    elif obj in imported_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = f"{obj}.{method}"
                    else:
                        status = "STATIC_INFERRED"
                        target_qualified = None
                    
                    dependencies.append(
                        {
                            "edge_type": "CALLS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": receiver,
                            "source_line": source_line,
                            "source_column": source_column,
                            "line_start": line_start,
                            "line_end": line_end,
                            "status": status,
                            "basis": "AST_CALL_RESOLUTION",
                            "source_context": source_context,
                        }
                    )
                    
                elif (
                    isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Call)
                    and isinstance(node.func.value.func, ast.Name)
                    and node.func.value.func.id == "super"
                ):
                    # super().method(...) call — resolved against parent class in SymbolGraphBuilder
                    method = node.func.attr
                    dependencies.append(
                        {
                            "edge_type": "CALLS",
                            "source_symbol": source_symbol,
                            "target_symbol": f"super().{method}",
                            "target_qualified": None,
                            "target_ref": method,
                            "receiver": "super",
                            "source_line": source_line,
                            "source_column": source_column,
                            "line_start": line_start,
                            "line_end": line_end,
                            "status": "STATIC_INFERRED",
                            "basis": "AST_SUPER_CALL",
                            "source_context": source_context,
                        }
                    )

                elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Attribute):
                    # Module.Class.method() or obj.subobj.method()
                    # Track but mark as inferred
                    target_symbol = node.func.attr
                    target_ref = node.func.attr
                    dependencies.append(
                        {
                            "edge_type": "CALLS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_ref": target_ref,
                            "receiver": ast.unparse(node.func.value) if hasattr(ast, 'unparse') else str(node.func.value),
                            "source_line": source_line,
                            "source_column": source_column,
                            "line_start": line_start,
                            "line_end": line_end,
                            "status": "STATIC_INFERRED",
                            "basis": "AST_CALL_RESOLUTION",
                            "source_context": source_context,
                        }
                    )
                
                # Also extract READS/ACCESSES for the receiver of the call
                if isinstance(node.func, ast.Attribute):
                    receiver_obj = None
                    receiver_attr = None
                    if isinstance(node.func.value, ast.Name):
                        receiver_obj = node.func.value.id
                    elif isinstance(node.func.value, ast.Attribute):
                        # Chain like obj.subobj.method() - get the base object and attribute
                        current = node.func.value
                        while isinstance(current, ast.Attribute):
                            receiver_attr = current.attr
                            current = current.value
                        if isinstance(current, ast.Name):
                            receiver_obj = current.id
                    
                    # Check if this is a class field access
                    # Case 1: receiver is a known class name (e.g., ClassName.field)
                    # Case 2: receiver is 'self' - get containing class
                    target_qualified = None
                    status = "STATIC_INFERRED"
                    
                    if receiver_obj and receiver_obj in local_class_names:
                        # Direct class reference
                        target_qualified = f"{receiver_obj}.{receiver_attr or node.func.attr}"
                        status = "STATIC_VERIFIED"
                    elif receiver_obj == "self":
                        # self.field - find containing class
                        enclosing_class = get_enclosing_class(node)
                        if enclosing_class and receiver_attr:
                            target_qualified = f"{enclosing_class}.{receiver_attr}"
                            status = "STATIC_VERIFIED"
                        elif enclosing_class:
                            target_qualified = f"{enclosing_class}.{node.func.attr}"
                            status = "STATIC_VERIFIED"
                    
                    if target_qualified:
                        attr = receiver_attr or node.func.attr
                        dependencies.append(
                            {
                                "edge_type": "READS",
                                "source_symbol": source_symbol,
                                "target_symbol": attr,
                                "target_qualified": target_qualified,
                                "target_ref": attr,
                                "receiver": receiver_obj,
                                "source_line": source_line,
                                "source_column": source_column,
                                "line_start": line_start,
                                "line_end": line_end,
                                "status": status,
                                "basis": "AST_READ_RESOLUTION",
                                "source_context": source_context,
                            }
                        )
                        dependencies.append(
                            {
                                "edge_type": "ACCESSES",
                                "source_symbol": source_symbol,
                                "target_symbol": attr,
                                "target_qualified": target_qualified,
                                "target_ref": attr,
                                "receiver": receiver_obj,
                                "source_line": source_line,
                                "source_column": source_column,
                                "line_start": line_start,
                                "line_end": line_end,
                                "status": status,
                                "basis": "AST_ACCESS_RESOLUTION",
                                "source_context": source_context,
                            }
                        )

            # READS/ACCESSES: Attribute access - obj.attr (standalone, not in a call)
            if isinstance(node, ast.Attribute):
                # Check if this is a simple attribute access (not a call)
                parent = getattr(node, 'parent', None)
                if not isinstance(parent, ast.Call) or parent.func != node:
                    obj = None
                    attr = node.attr
                    receiver = None
                    
                    if isinstance(node.value, ast.Name):
                        obj = node.value.id
                        receiver = obj
                        # Check if this is a class attribute access
                        if obj in local_class_names or (obj in class_attributes and attr in class_attributes[obj]):
                            target_symbol = attr
                            target_ref = attr
                            target_qualified = f"{obj}.{attr}" if obj in local_class_names else None
                            
                            if obj in local_class_names:
                                status = "STATIC_VERIFIED"
                            else:
                                status = "STATIC_INFERRED"
                            
                            dependencies.append(
                                {
                                    "edge_type": "READS",
                                    "source_symbol": source_symbol,
                                    "target_symbol": target_symbol,
                                    "target_qualified": target_qualified,
                                    "target_ref": target_ref,
                                    "receiver": receiver,
                                    "source_line": source_line,
                                    "source_column": source_column,
                                    "line_start": line_start,
                                    "line_end": line_end,
                                    "status": status,
                                    "basis": "AST_READ_RESOLUTION",
                                    "source_context": source_context,
                                }
                            )
                            
                            dependencies.append(
                                {
                                    "edge_type": "ACCESSES",
                                    "source_symbol": source_symbol,
                                    "target_symbol": target_symbol,
                                    "target_qualified": target_qualified,
                                    "target_ref": target_ref,
                                    "receiver": receiver,
                                    "source_line": source_line,
                                    "source_column": source_column,
                                    "line_start": line_start,
                                    "line_end": line_end,
                                    "status": status,
                                    "basis": "AST_ACCESS_RESOLUTION",
                                    "source_context": source_context,
                                }
                            )

            # WRITES: Attribute assignment - obj.attr = value
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                        obj = target.value.id
                        attr = target.attr
                        receiver = obj
                        
                        target_qualified = None
                        status = "STATIC_INFERRED"
                        
                        if obj in local_class_names:
                            # Direct class attribute assignment (rare)
                            target_qualified = f"{obj}.{attr}"
                            status = "STATIC_VERIFIED"
                        elif obj == "self":
                            # self.field = value - find containing class
                            enclosing_class = get_enclosing_class(node)
                            if enclosing_class:
                                target_qualified = f"{enclosing_class}.{attr}"
                                status = "STATIC_VERIFIED"
                        elif obj in class_attributes and attr in class_attributes[obj]:
                            target_qualified = f"{obj}.{attr}"
                            status = "STATIC_VERIFIED"
                        
                        if target_qualified:
                            target_symbol = attr
                            target_ref = attr
                            
                            dependencies.append(
                                {
                                    "edge_type": "WRITES",
                                    "source_symbol": source_symbol,
                                    "target_symbol": target_symbol,
                                    "target_qualified": target_qualified,
                                    "target_ref": target_ref,
                                    "receiver": receiver,
                                    "source_line": source_line,
                                    "source_column": source_column,
                                    "line_start": line_start,
                                    "line_end": line_end,
                                    "status": status,
                                    "basis": "AST_WRITE_RESOLUTION",
                                    "source_context": source_context,
                                }
                            )

            # THROWS: Raise statements
            if isinstance(node, ast.Raise):
                if node.exc:
                    # Get the exception being raised
                    if isinstance(node.exc, ast.Call) and isinstance(node.exc.func, ast.Name):
                        exc_name = node.exc.func.id
                    elif isinstance(node.exc, ast.Name):
                        exc_name = node.exc.id
                    else:
                        exc_name = "Exception"
                    
                    target_symbol = exc_name
                    target_ref = exc_name
                    target_qualified = None
                    
                    if exc_name in imported_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = import_aliases.get(exc_name)
                    elif exc_name in local_class_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = exc_name
                    else:
                        status = "STATIC_INFERRED"
                    
                    dependencies.append(
                        {
                            "edge_type": "THROWS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": None,
                            "source_line": source_line,
                            "source_column": source_column,
                            "line_start": line_start,
                            "line_end": line_end,
                            "status": status,
                            "basis": "AST_THROW_RESOLUTION",
                            "source_context": source_context,
                        }
                    )

            # CATCHES: Except clauses
            if isinstance(node, ast.ExceptHandler):
                if node.type:
                    if isinstance(node.type, ast.Name):
                        exc_name = node.type.id
                    elif isinstance(node.type, ast.Tuple):
                        # Multiple exceptions in tuple - handle first one
                        for elt in node.type.elts:
                            if isinstance(elt, ast.Name):
                                exc_name = elt.id
                                break
                        else:
                            exc_name = "Exception"
                    else:
                        exc_name = "Exception"
                    
                    target_symbol = exc_name
                    target_ref = exc_name
                    target_qualified = None
                    
                    if exc_name in imported_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = import_aliases.get(exc_name)
                    elif exc_name in local_class_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = exc_name
                    else:
                        status = "STATIC_INFERRED"
                    
                    dependencies.append(
                        {
                            "edge_type": "CATCHES",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": None,
                            "source_line": source_line,
                            "source_column": source_column,
                            "line_start": line_start,
                            "line_end": line_end,
                            "status": status,
                            "basis": "AST_CATCH_RESOLUTION",
                            "source_context": source_context,
                        }
                    )

            # RETURNS: Return statements with values
            if isinstance(node, ast.Return):
                if node.value:
                    # Try to determine what's being returned
                    if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name):
                        ret_name = node.value.func.id
                    elif isinstance(node.value, ast.Name):
                        ret_name = node.value.id
                    elif isinstance(node.value, ast.Attribute):
                        ret_name = node.value.attr
                    else:
                        ret_name = "value"
                    
                    target_symbol = ret_name
                    target_ref = ret_name
                    target_qualified = None
                    
                    if ret_name in imported_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = import_aliases.get(ret_name)
                    elif ret_name in local_symbols:
                        status = "STATIC_VERIFIED"
                        target_qualified = local_symbols.get(ret_name)
                    else:
                        status = "STATIC_INFERRED"
                    
                    dependencies.append(
                        {
                            "edge_type": "RETURNS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": None,
                            "source_line": source_line,
                            "source_column": source_column,
                            "line_start": line_start,
                            "line_end": line_end,
                            "status": status,
                            "basis": "AST_RETURN_RESOLUTION",
                            "source_context": source_context,
                        }
                    )

        # Populate imports_list for fast fallback inference
        import_targets = list(dict.fromkeys(
            dep["source_ref"] or dep["target_ref"]
            for dep in dependencies
            if dep["edge_type"] == "AST_IMPORT"
            and (dep["source_ref"] or dep["target_ref"])
        ))

        # Create HANDLES edges from route decorators to handler functions
        # Deduplicate by (method, path, handler_name)
        seen_routes = set()
        for route in route_decorators:
            key = (route['method'], route['path'], route['handler_name'])
            if key in seen_routes:
                continue
            seen_routes.add(key)
            
            handler_qualified = route["handler_qualified"]
            # Find the handler symbol ID (will be resolved later by symbol graph builder)
            # We add a HANDLES edge with the route info as evidence
            dependencies.append({
                "edge_type": "HANDLES",
                "source_symbol": f"{route['method']} {route['path']}",  # route as source
                "target_symbol": route["handler_name"],  # handler function name
                "target_qualified": handler_qualified,
                "target_ref": route["handler_name"],
                "receiver": None,
                "source_line": route["line"],
                "source_column": 0,
                "line_start": route["line"],
                "line_end": route["line"],
                "status": "STATIC_VERIFIED",
                "basis": "ROUTE_DECORATOR",
                "source_context": route["decorator_source"],
            })

        # Build ORM evidence from detected SQLAlchemy/Django models
        orm_evidence = self._build_orm_evidence(source, rel_path)
        
        return {
            "symbols": symbols,
            "dependencies": dependencies,
            "imports_list": "\n".join(import_targets[:200]),
            "orm_evidence": orm_evidence.model_dump() if orm_evidence else None,
            "error": None,
        }

    def _build_orm_evidence(self, source: str, file_path: str) -> Optional[OrmEvidence]:
        """Build ORM evidence from detected SQLAlchemy/Django models."""
        models = []
        repositories = []
        database_clients = []
        queries = []
        raw_sql = []
        database_engines = []
        relationships = []
        
        # Parse the source again for ORM-specific detection
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return OrmEvidence()
        
        lines = source.split("\n")
        
        # Detect SQLAlchemy models
        sqlalchemy_models = self._detect_sqlalchemy_models(tree, lines, file_path)
        models.extend(sqlalchemy_models)
        
        # Detect Django models
        django_models = self._detect_django_models(tree, lines, file_path)
        models.extend(django_models)
        
        # Detect repositories
        repos = self._detect_repositories(tree, lines, file_path)
        repositories.extend(repos)
        
        # Detect database clients
        clients = self._detect_database_clients(tree, lines, file_path)
        database_clients.extend(clients)
        
        # Detect queries
        query_list = self._detect_queries(tree, lines, file_path)
        queries.extend(query_list)
        
        # Count provenance
        verified_models = sum(1 for m in models if m.provenance == EvidenceStatus.VERIFIED)
        inferred_models = sum(1 for m in models if m.provenance == EvidenceStatus.INFERRED)
        unknown_models = sum(1 for m in models if m.provenance == EvidenceStatus.UNKNOWN)
        
        return OrmEvidence(
            models=models,
            repositories=repositories,
            database_clients=database_clients,
            queries=queries,
            raw_sql=raw_sql,
            database_engines=database_engines,
            relationships=relationships,
            verified_models=verified_models,
            inferred_models=inferred_models,
            unknown_models=unknown_models,
            verified_repositories=sum(1 for r in repositories if r.provenance == EvidenceStatus.VERIFIED),
            inferred_repositories=sum(1 for r in repositories if r.provenance == EvidenceStatus.INFERRED),
            unknown_repositories=sum(1 for r in repositories if r.provenance == EvidenceStatus.UNKNOWN),
            verified_clients=sum(1 for c in database_clients if c.provenance == EvidenceStatus.VERIFIED),
            verified_queries=sum(1 for q in queries if q.provenance == EvidenceStatus.VERIFIED),
            verified_raw_sql=sum(1 for r in raw_sql if r.provenance == EvidenceStatus.VERIFIED),
            verified_engines=sum(1 for e in database_engines if e.provenance == EvidenceStatus.VERIFIED),
        )

    def _detect_sqlalchemy_models(self, tree, lines, file_path: str) -> List[OrmModelEvidence]:
        """Detect SQLAlchemy declarative models."""
        models = []
        
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                # Check if class inherits from SQLAlchemy declarative_base or Base
                has_base = False
                base_class = None
                for base in node.bases:
                    if isinstance(base, ast.Name):
                        # Only SQLAlchemy-specific base classes
                        if base.id in ("Base", "DeclarativeBase", "declarative_base"):
                            has_base = True
                            base_class = base.id
                    elif isinstance(base, ast.Attribute):
                        # SQLAlchemy-specific: Base, DeclarativeBase from sqlalchemy.orm
                        if base.attr in ("Base", "DeclarativeBase"):
                            has_base = True
                            base_class = base.attr
                
                # Also check for @declarative_base decorator
                for decorator in node.decorator_list:
                    if isinstance(decorator, ast.Name) and decorator.id in ("declarative_base", "declared_attr"):
                        has_base = True
                
                if not has_base:
                    continue
                
                # Extract columns and relationships
                columns = []
                relationships = []
                primary_keys = []
                
                for item in node.body:
                    # Column definitions: column_name = Column(...)
                    # Relationships: relationship(...)
                    if isinstance(item, ast.Assign):
                        for target in item.targets:
                            if isinstance(target, ast.Name):
                                field_name = target.id
                                # Check if it's a Column
                                col_info = self._extract_sqlalchemy_column(item.value, field_name, lines, file_path)
                                if col_info:
                                    columns.append(col_info)
                                    if col_info.is_primary_key:
                                        primary_keys.append(field_name)
                                    continue  # Skip relationship check for columns
                                
                                # Check if it's a relationship
                                rel_info = self._extract_sqlalchemy_relationship(item.value, field_name, lines, file_path)
                                if rel_info:
                                    relationships.append(rel_info)
                    
                    # Annotated assignments: column_name: Type = Column(...)
                    elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        col_name = item.target.id
                        if item.value:
                            col_info = self._extract_sqlalchemy_column(item.value, col_name, lines, file_path)
                            if col_info:
                                columns.append(col_info)
                                if col_info.is_primary_key:
                                    primary_keys.append(col_name)
                
                # Determine provenance - VERIFIED if inherits from Base, INFERRED if just has Columns
                provenance = EvidenceStatus.VERIFIED if has_base else EvidenceStatus.INFERRED
                
                model = OrmModelEvidence(
                    symbol_id=f"{file_path}::{node.name}",
                    name=node.name,
                    orm_framework=OrmFramework.SQLALCHEMY,
                    table_name=self._extract_sqlalchemy_table_name(node),
                    columns=columns,
                    relationships=relationships,
                    primary_keys=primary_keys,
                    provenance=provenance,
                    evidence=[EvidenceRef(source_type="ast_sqlalchemy_model", location=f"{file_path}:{node.lineno}")],
                    language="python",
                    file_path=file_path,
                    line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                )
                models.append(model)
        
        return models

    def _extract_sqlalchemy_column(self, value_node, col_name: str, lines: List[str], file_path: str) -> Optional[OrmColumnEvidence]:
        """Extract column info from Column() call."""
        if not isinstance(value_node, ast.Call):
            return None
        
        func_name = ""
        if isinstance(value_node.func, ast.Name):
            func_name = value_node.func.id
        elif isinstance(value_node.func, ast.Attribute):
            func_name = value_node.func.attr
        
        if func_name != "Column":
            return None
        
        # Extract column attributes from keyword arguments
        is_primary_key = False
        is_nullable = True
        is_unique = False
        data_type = None
        length = None
        generated = False
        generated_strategy = None
        
        for kw in value_node.keywords:
            if kw.arg == "primary_key" and isinstance(kw.value, ast.Constant):
                is_primary_key = kw.value.value
            elif kw.arg == "nullable" and isinstance(kw.value, ast.Constant):
                is_nullable = kw.value.value
            elif kw.arg == "unique" and isinstance(kw.value, ast.Constant):
                is_unique = kw.value.value
        
        # Extract type from first positional argument
        if value_node.args:
            type_arg = value_node.args[0]
            if isinstance(type_arg, ast.Call):
                if isinstance(type_arg.func, ast.Name):
                    data_type = type_arg.func.id
                elif isinstance(type_arg.func, ast.Attribute):
                    data_type = type_arg.func.attr
                
                # Extract length for String, etc.
                for kw in type_arg.keywords:
                    if kw.arg == "length" and isinstance(kw.value, ast.Constant):
                        length = kw.value.value
        
        return OrmColumnEvidence(
            name=col_name,
            column_name=col_name,
            data_type=data_type,
            is_primary_key=is_primary_key,
            is_nullable=is_nullable,
            is_unique=is_unique,
            is_generated=generated,
            generated_strategy=generated_strategy,
            length=length,
            provenance=EvidenceStatus.VERIFIED,
            evidence=[EvidenceRef(source_type="ast_sqlalchemy_column", location=f"{file_path}:{value_node.lineno}")],
        )

    def _extract_sqlalchemy_relationship(self, value_node, rel_name: str, lines: List[str], file_path: str) -> Optional[OrmRelationshipEvidence]:
        """Extract relationship info from relationship() call."""
        if not isinstance(value_node, ast.Call):
            return None
        
        func_name = ""
        if isinstance(value_node.func, ast.Name):
            func_name = value_node.func.id
        elif isinstance(value_node.func, ast.Attribute):
            func_name = value_node.func.attr
        
        if func_name != "relationship":
            return None
        
        # Extract relationship arguments
        target_entity = None
        rel_type = OrmRelationshipType.MANY_TO_ONE  # default
        back_populates = None
        lazy = None
        
        # First positional argument is target entity
        if value_node.args:
            arg = value_node.args[0]
            if isinstance(arg, ast.Constant):
                target_entity = arg.value
            elif isinstance(arg, ast.Name):
                target_entity = arg.id
        
        for kw in value_node.keywords:
            if kw.arg == "back_populates" and isinstance(kw.value, ast.Constant):
                back_populates = kw.value.value
            elif kw.arg == "lazy" and isinstance(kw.value, ast.Constant):
                lazy = kw.value.value
            elif kw.arg == "uselist" and isinstance(kw.value, ast.Constant):
                rel_type = OrmRelationshipType.ONE_TO_MANY if kw.value.value else OrmRelationshipType.MANY_TO_ONE
        
        if not target_entity:
            return None
        
        return OrmRelationshipEvidence(
            source_entity="",  # Will be filled by caller
            target_entity=target_entity,
            relationship_type=rel_type,
            source_field=rel_name,
            target_field="",
            mapped_by=back_populates,
            fetch_type=lazy,
            provenance=EvidenceStatus.VERIFIED,
            evidence=[EvidenceRef(source_type="ast_sqlalchemy_relationship", location=f"{file_path}:{value_node.lineno}")],
        )

    def _extract_sqlalchemy_table_name(self, class_node) -> Optional[str]:
        """Extract table name from __tablename__ attribute."""
        for item in class_node.body:
            if isinstance(item, ast.Assign):
                for target in item.targets:
                    if isinstance(target, ast.Name) and target.id == "__tablename__":
                        if isinstance(item.value, ast.Constant) and isinstance(item.value.value, str):
                            return item.value.value
            elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                if item.target.id == "__tablename__" and item.value:
                    if isinstance(item.value, ast.Constant) and isinstance(item.value.value, str):
                        return item.value.value
        return None

    def _detect_django_models(self, tree, lines, file_path: str) -> List[OrmModelEvidence]:
        """Detect Django models (classes inheriting from models.Model)."""
        models = []
        
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                # Check if class inherits from models.Model
                has_model_base = False
                for base in node.bases:
                    if isinstance(base, ast.Attribute):
                        if base.attr == "Model":
                            has_model_base = True
                    elif isinstance(base, ast.Name):
                        if base.id == "Model":
                            has_model_base = True
                
                if not has_model_base:
                    continue
                
                columns = []
                relationships = []
                primary_keys = []
                
                for item in node.body:
                    # Field definitions: field_name = models.CharField(...)
                    if isinstance(item, ast.Assign):
                        for target in item.targets:
                            if isinstance(target, ast.Name):
                                field_name = target.id
                                field_info = self._extract_django_field(item.value, field_name, lines, file_path)
                                if field_info:
                                    columns.append(field_info)
                                    if field_info.is_primary_key:
                                        primary_keys.append(field_name)
                    
                    # Annotated assignments
                    elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        field_name = item.target.id
                        if item.value:
                            field_info = self._extract_django_field(item.value, field_name, lines, file_path)
                            if field_info:
                                columns.append(field_info)
                                if field_info.is_primary_key:
                                    primary_keys.append(field_name)
                
                model = OrmModelEvidence(
                    symbol_id=f"{file_path}::{node.name}",
                    name=node.name,
                    orm_framework=OrmFramework.DJANGO,
                    table_name=self._extract_django_table_name(node),
                    columns=columns,
                    relationships=relationships,
                    primary_keys=primary_keys,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type="ast_django_model", location=f"{file_path}:{node.lineno}")],
                    language="python",
                    file_path=file_path,
                    line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                )
                models.append(model)
        
        return models

    def _extract_django_field(self, value_node, field_name: str, lines: List[str], file_path: str) -> Optional[OrmColumnEvidence]:
        """Extract field info from Django field call."""
        if not isinstance(value_node, ast.Call):
            return None
        
        func_name = ""
        if isinstance(value_node.func, ast.Name):
            func_name = value_node.func.id
        elif isinstance(value_node.func, ast.Attribute):
            func_name = value_node.func.attr
        
        # Django field types
        django_fields = {
            "AutoField", "BigAutoField", "BigIntegerField", "BinaryField",
            "BooleanField", "CharField", "DateField", "DateTimeField",
            "DecimalField", "DurationField", "EmailField", "Field",
            "FileField", "FilePathField", "FloatField", "GenericIPAddressField",
            "ImageField", "IntegerField", "JSONField", "PositiveBigIntegerField",
            "PositiveIntegerField", "PositiveSmallIntegerField", "SlugField",
            "SmallIntegerField", "TextField", "TimeField", "URLField",
            "UUIDField", "ForeignKey", "OneToOneField", "ManyToManyField"
        }
        
        if func_name not in django_fields:
            return None
        
        is_primary_key = func_name in ("AutoField", "BigAutoField")
        is_nullable = True
        is_unique = False
        data_type = func_name
        length = None
        
        for kw in value_node.keywords:
            if kw.arg == "primary_key" and isinstance(kw.value, ast.Constant):
                is_primary_key = kw.value.value
            elif kw.arg == "null" and isinstance(kw.value, ast.Constant):
                is_nullable = kw.value.value
            elif kw.arg == "unique" and isinstance(kw.value, ast.Constant):
                is_unique = kw.value.value
            elif kw.arg == "max_length" and isinstance(kw.value, ast.Constant):
                length = kw.value.value
        
        return OrmColumnEvidence(
            name=field_name,
            column_name=field_name,
            data_type=data_type,
            is_primary_key=is_primary_key,
            is_nullable=is_nullable,
            is_unique=is_unique,
            length=length,
            provenance=EvidenceStatus.VERIFIED,
            evidence=[EvidenceRef(source_type="ast_django_field", location=f"{file_path}:{value_node.lineno}")],
        )

    def _extract_django_table_name(self, class_node) -> Optional[str]:
        """Extract table name from Django Meta class."""
        for item in class_node.body:
            if isinstance(item, ast.ClassDef) and item.name == "Meta":
                for meta_item in item.body:
                    if isinstance(meta_item, ast.Assign):
                        for target in meta_item.targets:
                            if isinstance(target, ast.Name) and target.id == "db_table":
                                if isinstance(meta_item.value, ast.Constant) and isinstance(meta_item.value.value, str):
                                    return meta_item.value.value
        return None

    def _detect_repositories(self, tree, lines, file_path: str) -> List[RepositoryEvidence]:
        """Detect repository patterns."""
        repositories = []
        
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                # Check for repository base classes
                base_names = []
                for base in node.bases:
                    if isinstance(base, ast.Name):
                        base_names.append(base.id)
                    elif isinstance(base, ast.Attribute):
                        base_names.append(base.attr)
                
                # Common repository base classes
                repo_bases = {"Repository", "BaseRepository", "BaseManager", "Manager", "QuerySet"}
                if any(b in repo_bases for b in base_names):
                    repositories.append(RepositoryEvidence(
                        symbol_id=f"{file_path}::{node.name}",
                        name=node.name,
                        orm_framework=OrmFramework.DOMAIN_DRIVEN,
                        repository_type="Repository",
                        entity_name="",
                        base_interfaces=base_names,
                        provenance=EvidenceStatus.VERIFIED,
                        evidence=[EvidenceRef(source_type="ast_repository_class", location=f"{file_path}:{node.lineno}")],
                        language="python",
                        file_path=file_path,
                        line=node.lineno,
                    ))
        
        return repositories

    def _detect_database_clients(self, tree, lines, file_path: str) -> List[DatabaseClientEvidence]:
        """Detect database clients (session, engine, connection)."""
        clients = []
        
        # Look for create_engine, sessionmaker, Session, engine
        import re
        for i, line in enumerate(lines):
            # SQLAlchemy create_engine
            if "create_engine" in line and "import" not in line:
                clients.append(DatabaseClientEvidence(
                    symbol_id=f"{file_path}::engine_{i}",
                    name="SQLAlchemy Engine",
                    client_type="SQLAlchemyEngine",
                    database_engine=DatabaseEngine.UNKNOWN,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type="ast_sqlalchemy_engine", location=f"{file_path}:{i+1}")],
                    language="python",
                    file_path=file_path,
                    line=i+1,
                ))
            # SQLAlchemy sessionmaker
            if "sessionmaker" in line and "import" not in line:
                clients.append(DatabaseClientEvidence(
                    symbol_id=f"{file_path}::sessionmaker_{i}",
                    name="SQLAlchemy SessionFactory",
                    client_type="SessionFactory",
                    database_engine=DatabaseEngine.UNKNOWN,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type="ast_sqlalchemy_session", location=f"{file_path}:{i+1}")],
                    language="python",
                    file_path=file_path,
                    line=i+1,
                ))
            # Django connection
            if "connection" in line and "django.db" in line:
                clients.append(DatabaseClientEvidence(
                    symbol_id=f"{file_path}::django_connection_{i}",
                    name="Django Connection",
                    client_type="DjangoConnection",
                    database_engine=DatabaseEngine.UNKNOWN,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type="ast_django_connection", location=f"{file_path}:{i+1}")],
                    language="python",
                    file_path=file_path,
                    line=i+1,
                ))
        
        return clients

    def _detect_queries(self, tree, lines, file_path: str) -> List[OrmQueryEvidence]:
        """Detect ORM queries."""
        queries = []
        
        for node in ast.walk(tree):
            # SQLAlchemy query() calls
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("query", "filter", "filter_by", "first", "all", "one", "scalar", "execute", "scalars"):
                    if isinstance(node.func.value, ast.Name):
                        receiver = node.func.value.id
                        # Check if receiver is a Session or Query
                        queries.append(OrmQueryEvidence(
                            symbol_id=f"{file_path}::query_{node.lineno}",
                            operation_type=node.func.attr,
                            entity_name="",
                            method_name=node.func.attr,
                            provenance=EvidenceStatus.INFERRED,
                            evidence=[EvidenceRef(source_type="ast_sqlalchemy_query", location=f"{file_path}:{node.lineno}")],
                            language="python",
                            file_path=file_path,
                            line=node.lineno,
                        ))
            
            # Django ORM queries
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("filter", "exclude", "get", "first", "last", "all", "create", "update", "delete", "objects"):
                    queries.append(OrmQueryEvidence(
                        symbol_id=f"{file_path}::django_query_{node.lineno}",
                        operation_type=node.func.attr,
                        entity_name="",
                        method_name=node.func.attr,
                        provenance=EvidenceStatus.INFERRED,
                        evidence=[EvidenceRef(source_type="ast_django_query", location=f"{file_path}:{node.lineno}")],
                        language="python",
                        file_path=file_path,
                        line=node.lineno,
                    ))
        
        return queries

    def _build_function_signature(self, node: ast.FunctionDef | ast.AsyncFunctionDef, async_fn: bool = False) -> str:
        arg_names = [arg.arg for arg in node.args.args]
        prefix = "async def" if async_fn else "def"
        return f"{prefix} {node.name}({', '.join(arg_names)})"

    def _build_class_signature(self, node: ast.ClassDef) -> str:
        bases = []
        for base in node.bases:
            if isinstance(base, ast.Name):
                bases.append(base.id)
            elif isinstance(base, ast.Attribute):
                bases.append(base.attr)

        if bases:
            return f"class {node.name}({', '.join(bases)})"
        return f"class {node.name}"


# For backward compatibility
JavaScriptParser = PythonParser