"""
Tree-sitter based JavaScript/TypeScript parser.
Supports .js, .jsx, .ts, .tsx files.
"""
from pathlib import Path
from typing import Any, Optional, List

from tree_sitter import Language, Parser, Node
import tree_sitter_javascript as tsjs
import tree_sitter_typescript as tsts

from app.parsers.treesitter_base import TreeSitterParser, get_node_text, get_line_number, get_column, get_snippet
from app.schemas.orm_database import (
    OrmFramework, OrmRelationshipType, DatabaseEngine,
    OrmModelEvidence, RepositoryEvidence, DatabaseClientEvidence,
    OrmQueryEvidence, RawSqlEvidence, DatabaseEngineEvidence,
    OrmColumnEvidence, OrmRelationshipEvidence, OrmEvidence
)
from app.schemas.repository_brain import EvidenceStatus, EvidenceRef


# Initialize Tree-sitter languages
JS_LANGUAGE = Language(tsjs.language())
TS_LANGUAGE = Language(tsts.language_typescript())
TSX_LANGUAGE = Language(tsts.language_tsx())


class JavaScriptTreeSitterParser:
    """Tree-sitter based JavaScript/TypeScript parser."""
    
    language = "JavaScript/TypeScript"
    SUPPORTED_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}

    def __init__(self):
        self.language = "JavaScript/TypeScript"
    
    def supports(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}

    def _get_parser(self, file_path: Path):
        """Get appropriate parser based on file extension."""
        ext = file_path.suffix.lower()
        if ext in {".ts", ".tsx"}:
            return Parser(TS_LANGUAGE if ext == ".ts" else TSX_LANGUAGE)
        return Parser(Language(tsjs.language()))

    def parse(self, file_path: Path, rel_path: str = None) -> dict:
        try:
            source = file_path.read_text(encoding="utf-8", errors="ignore")
            source_bytes = source.encode("utf-8")
        except Exception as exc:
            return {
                "symbols": [],
                "dependencies": [],
                "error": f"Failed to read file: {exc}",
            }

        parser = self._get_parser(file_path)
        tree = parser.parse(source_bytes)
        
        source_lines = source.splitlines()
        
        symbols = []
        dependencies = []
        import_targets = []
        
        # Track context for symbol resolution
        imported_names: set[str] = set()
        import_targets: list[str] = []
        import_aliases: dict[str, str] = {}  # alias -> module path
        local_function_names: set[str] = set()
        local_class_names: set[str] = set()
        local_symbols: dict[str, str] = {}  # simple_name -> qualified_name
        current_class: str | None = None
        current_function: str | None = None
        import_map: dict[str, str] = {}  # local name -> module path
        export_names: set[str] = set()
        class_fields: dict[str, set[str]] = {}  # class_name -> {field_names}

        # NestJS tracking
        nestjs_imports: set[str] = set()  # Track NestJS framework imports
        nestjs_controller_paths: dict[str, str] = {}  # class_name -> controller path
        pending_controller_path: list[str | None] = [None]  # Controller path from decorator before class (mutable for closure)

        # Stack-based context tracking
        class_stack = []
        function_stack = []
        
        def get_text(node):
            return source_bytes[node.start_byte:node.end_byte].decode("utf-8")

        def get_line(node):
            return node.start_point[0] + 1

        def get_snippet(line_start: int, line_end: int) -> str:
            """Extract code snippet for evidence."""
            start = max(0, line_start - 2)
            end = min(len(source_lines), line_end + 1)
            return "\n".join(source_lines[start:end])

        def get_enclosing_class(node):
            """Find enclosing class by walking up the tree."""
            parent = node.parent
            while parent:
                if parent.type in ("class_declaration", "abstract_class_declaration"):
                    for child in parent.children:
                        if child.type in ("type_identifier", "identifier"):
                            return get_text(child)
                parent = parent.parent
            return None

        def get_enclosing_function(node):
            """Find enclosing function by walking up the tree."""
            parent = node.parent
            while parent:
                if parent.type in ("function_declaration", "arrow_function", "function_expression", "method_definition"):
                    for child in parent.children:
                        if child.type in ("identifier", "property_identifier"):
                            func_name = get_text(child)
                            enclosing_class = get_enclosing_class(parent)
                            if enclosing_class:
                                return f"{enclosing_class}.{func_name}"
                            return func_name
                parent = parent.parent
            return None

        def walk(node, rel_path: str = None):
            nonlocal current_class, current_function, dependencies, symbols, imported_names, import_aliases, local_function_names, local_class_names, local_symbols, export_names, class_fields, class_stack, function_stack, import_targets, pending_controller_path, pending_controller_path
            _pushed_fn_depth = len(function_stack)
            _prev_current_fn = current_function
                        
            # Track class context (including TypeScript abstract classes)
            if node.type in ("class_declaration", "abstract_class_declaration"):
                class_name = None
                for child in node.children:
                    if child.type in ("type_identifier", "identifier"):
                        class_name = get_text(child)
                        break
                if class_name:
                    class_stack.append(current_class)
                    current_class = class_name
                    local_class_names.add(class_name)
                    class_fields[class_name] = set()
                    
                    # Apply pending controller path from @Controller decorator
                    if pending_controller_path[0] is not None:
                        nestjs_controller_paths[class_name] = pending_controller_path[0]
                        pending_controller_path[0] = None
                    
                    # Add class symbol
                    symbols.append({
                        "name": class_name,
                        "qualified_name": class_name,
                        "symbol_type": "class",
                        "signature": f"class {class_name}",
                        "start_line": node.start_point[0] + 1,
                        "end_line": node.end_point[0] + 1,
                    })
                    export_names.add(class_name)

                    # Extract extends / implements relationships (JS + TS AST shapes)
                    for child in node.children:
                        if child.type == "class_heritage":
                            for hc in child.children:
                                if hc.type in ("identifier", "type_identifier"):
                                    base_name = get_text(hc)
                                    if base_name and base_name != class_name:
                                        dependencies.append({
                                            "edge_type": "INHERITS",
                                            "source_symbol": class_name,
                                            "target_ref": base_name,
                                            "status": "STATIC_VERIFIED" if base_name in local_class_names or base_name in imported_names else "STATIC_INFERRED",
                                            "basis": "AST_INHERITANCE",
                                            "source_line": node.start_point[0] + 1,
                                            "line_start": node.start_point[0] + 1,
                                            "graph_layer": "runtime",
                                        })
                                elif hc.type == "extends_clause":
                                    for ec in hc.children:
                                        if ec.type in ("identifier", "type_identifier"):
                                            base_name = get_text(ec)
                                            if base_name and base_name != class_name:
                                                dependencies.append({
                                                    "edge_type": "INHERITS",
                                                    "source_symbol": class_name,
                                                    "target_ref": base_name,
                                                    "status": "STATIC_VERIFIED" if base_name in local_class_names or base_name in imported_names else "STATIC_INFERRED",
                                                    "basis": "AST_INHERITANCE",
                                                    "source_line": node.start_point[0] + 1,
                                                    "line_start": node.start_point[0] + 1,
                                                    "graph_layer": "runtime",
                                                })
                                elif hc.type == "implements_clause":
                                    for ic in hc.children:
                                        if ic.type in ("identifier", "type_identifier"):
                                            iface_name = get_text(ic)
                                            if iface_name:
                                                dependencies.append({
                                                    "edge_type": "IMPLEMENTS",
                                                    "source_symbol": class_name,
                                                    "target_ref": iface_name,
                                                    "status": "STATIC_VERIFIED" if iface_name in local_class_names or iface_name in imported_names else "STATIC_INFERRED",
                                                    "basis": "AST_IMPLEMENTS",
                                                    "source_line": node.start_point[0] + 1,
                                                    "line_start": node.start_point[0] + 1,
                                                    "graph_layer": "runtime",
                                                })
                                        elif ic.type == "generic_type":
                                            for gc in ic.children:
                                                if gc.type == "type_identifier":
                                                    iface_name = get_text(gc)
                                                    dependencies.append({
                                                        "edge_type": "IMPLEMENTS",
                                                        "source_symbol": class_name,
                                                        "target_ref": iface_name,
                                                        "status": "STATIC_INFERRED",
                                                        "basis": "AST_IMPLEMENTS",
                                                        "source_line": node.start_point[0] + 1,
                                                        "line_start": node.start_point[0] + 1,
                                                        "graph_layer": "runtime",
                                                    })
                                                    break

            # Track TypeScript interface declarations and extends_type_clause
            if node.type == "interface_declaration":
                iface_name = None
                for child in node.children:
                    if child.type in ("type_identifier", "identifier"):
                        iface_name = get_text(child)
                        break
                if iface_name:
                    local_class_names.add(iface_name)
                    symbols.append({
                        "name": iface_name,
                        "qualified_name": iface_name,
                        "symbol_type": "interface",
                        "signature": f"interface {iface_name}",
                        "start_line": node.start_point[0] + 1,
                        "end_line": node.end_point[0] + 1,
                    })
                    for child in node.children:
                        if child.type == "extends_type_clause":
                            for ec in child.children:
                                if ec.type in ("type_identifier", "identifier"):
                                    parent_iface = get_text(ec)
                                    dependencies.append({
                                        "edge_type": "INHERITS",
                                        "source_symbol": iface_name,
                                        "target_ref": parent_iface,
                                        "status": "STATIC_INFERRED",
                                        "basis": "AST_INHERITANCE",
                                        "source_line": node.start_point[0] + 1,
                                        "line_start": node.start_point[0] + 1,
                                        "graph_layer": "runtime",
                                    })

            # Track super.method() calls
            if node.type == "call_expression":
                fn_node = node.children[0] if node.children else None
                if fn_node and fn_node.type == "member_expression":
                    obj_node = fn_node.child_by_field_name("object")
                    prop_node = fn_node.child_by_field_name("property")
                    if obj_node and prop_node and obj_node.type == "super":
                        dependencies.append({
                            "edge_type": "CALLS",
                            "source_symbol": current_function,
                            "target_ref": get_text(prop_node),
                            "receiver": "super",
                            "status": "STATIC_INFERRED",
                            "basis": "AST_SUPER_CALL",
                            "source_line": node.start_point[0] + 1,
                            "line_start": node.start_point[0] + 1,
                            "graph_layer": "runtime",
                        })
            
            # Track class fields (property definitions)
            if node.type in ("public_field_definition", "field_definition") and current_class:
                field_name = None
                for child in node.children:
                    if child.type in ("property_identifier", "identifier"):
                        field_name = get_text(child)
                        break
                if field_name:
                    class_fields[current_class].add(field_name)

            # Track function context
            if node.type in ("function_declaration", "arrow_function", "function_expression", "method_definition"):
                func_name = None
                for child in node.children:
                    if child.type in ("identifier", "property_identifier"):
                        func_name = get_text(child)
                        break
                if func_name:
                    function_stack.append(current_function)
                    if current_class:
                        current_function = f"{current_class}.{func_name}"
                    else:
                        current_function = func_name
                    local_function_names.add(func_name)
            
            # Import statements
            if node.type == "import_statement":
                import_target = None
                
                # First pass: Extract the target module string
                for child in node.children:
                    if child.type == "string":
                        import_target = source_bytes[child.start_byte:child.end_byte].decode("utf-8").strip('"\'')
                        import_targets.append(import_target)
                        dependencies.append({
                            "edge_type": "import",
                            "source_ref": None,
                            "target_ref": import_target,
                        })
                        # Track NestJS framework imports
                        if import_target.startswith("@nestjs/"):
                            nestjs_imports.add(import_target)
                
                # Second pass: Associate imported identifiers with the target
                for child in node.children:
                    if child.type == "import_clause":
                        for gc in child.children:
                            if gc.type == "named_imports":
                                # named_imports contains import_specifier nodes, each with an identifier
                                for gc2 in gc.children:
                                    if gc2.type == "import_specifier":
                                        for gc3 in gc2.children:
                                            if gc3.type == "identifier":
                                                imported_name = get_text(gc3)
                                                imported_names.add(imported_name)
                                                if import_target:
                                                    import_aliases[imported_name] = import_target
                                                # Track NestJS decorators imported
                                                if imported_name in ("Controller", "Get", "Post", "Put", "Patch", "Delete", "Options", "Head", "All", "Param", "Body", "Query", "Headers", "Session", "Req", "Res", "Next", "Injectable", "Module", "Inject"):
                                                    nestjs_imports.add(imported_name)
                            elif gc.type == "identifier":
                                    # Default import: import Foo from 'module'
                                    alias = get_text(gc)
                                    imported_names.add(alias)
                                    if import_target:
                                        import_aliases[alias] = import_target
            
            # Export statements
            elif node.type == "export_statement":
                found_default = False
                for child in node.children:
                    if child.type == "default":
                        found_default = True
                    elif found_default and child.type == "identifier":
                        export_name = get_text(child)
                        export_names.add(export_name)
                        dependencies.append({
                            "edge_type": "export",
                            "source_ref": export_name,
                            "target_ref": export_name,
                        })
                # Also handle named exports
                for child in node.children:
                    if child.type == "export_clause":
                        for gc in child.children:
                            if gc.type == "export_specifier":
                                for gc2 in gc.children:
                                    if gc2.type == "identifier":
                                        export_name = get_text(gc2)
                                        export_names.add(export_name)
                                        dependencies.append({
                                            "edge_type": "export",
                                            "source_ref": export_name,
                                            "target_ref": export_name,
                                        })
                
                # Next.js Pages Router detection: default export in pages/api/**/*.ts
                # Check if this is a Pages Router API route file
                rel_path_check = rel_path if rel_path else file_path.name
                if ("/pages/api/" in rel_path_check or "pages/api/" in rel_path_check) and (rel_path_check.endswith(".ts") or rel_path_check.endswith(".tsx") or rel_path_check.endswith(".js") or rel_path_check.endswith(".jsx")):
                    # This is a Next.js Pages Router route file
                    # Default export is the handler
                    route_path = self._extract_nextjs_pages_route_path(rel_path_check)
                    if route_path:
                        source_symbol = f"DEFAULT {route_path}"
                        target_symbol = "default"
                        target_qualified = f"Next.js Pages Router: {route_path}"
                        
                        dependencies.append({
                            "edge_type": "HANDLES",
                            "source_symbol": source_symbol,
                            "target_symbol": "default",
                            "target_qualified": target_qualified,
                            "target_ref": "default",
                            "receiver": None,
                            "source_line": node.start_point[0] + 1,
                            "source_column": node.start_point[1],
                            "status": "STATIC_VERIFIED",
                            "basis": "AST_NEXTJS_PAGES_ROUTE",
                            "source_context": get_snippet(node.start_point[0] + 1, node.end_point[0] + 1),
                        })
            
            # Decorator handling for NestJS and other frameworks
            if node.type == "decorator":
                self._process_decorator(node, get_text, get_snippet, dependencies, 
                                        nestjs_imports, nestjs_controller_paths, 
                                        current_class, source_bytes, source_lines,
                                        pending_controller_path)
            
            # Class declarations - unified handler for both context and symbol
            if node.type == "class_declaration":
                for child in node.children:
                    if child.type == "type_identifier":
                        class_name = get_text(child)
                        symbols.append({
                            "name": class_name,
                            "qualified_name": class_name,
                            "symbol_type": "class",
                            "signature": f"class {class_name}",
                            "start_line": node.start_point[0] + 1,
                            "end_line": node.end_point[0] + 1,
                        })
                        export_names.add(class_name)
                        local_class_names.add(class_name)
            
            # Function declarations
            elif node.type == "function_declaration":
                func_name = None
                for child in node.children:
                    if child.type == "identifier":
                        func_name = get_text(child)
                        break
                if func_name:
                    symbols.append({
                        "name": func_name,
                        "qualified_name": func_name,
                        "symbol_type": "function",
                        "signature": f"function {func_name}(...)",
                        "start_line": node.start_point[0] + 1,
                        "end_line": node.end_point[0] + 1,
                    })
                    export_names.add(func_name)
                    local_function_names.add(func_name)
                
                # Next.js App Router detection: export async function GET/POST/PUT/DELETE/PATCH in app/api/**/route.ts
                nextjs_methods = {"get", "post", "put", "delete", "patch", "head", "options"}
                if func_name and func_name.lower() in nextjs_methods:
                    rel_path_check = rel_path if rel_path else file_path.name
                    # Handle both with and without leading slash
                    if ("/app/api/" in rel_path_check or "app/api/" in rel_path_check) and (rel_path_check.endswith("/route.ts") or rel_path_check.endswith("/route.tsx")):
                        route_path = self._extract_nextjs_app_route_path(rel_path_check)
                        if route_path:
                            source_symbol = f"{func_name.upper()} {route_path}"
                            target_symbol = func_name.upper()
                            target_qualified = f"Next.js App Router: {func_name.upper()} {route_path}"
                            
                            dependencies.append({
                                "edge_type": "HANDLES",
                                "source_symbol": source_symbol,
                                "target_symbol": target_symbol,
                                "target_qualified": target_qualified,
                                "target_ref": func_name.upper(),
                                "receiver": None,
                                "source_line": node.start_point[0] + 1,
                                "source_column": node.start_point[1],
                                "status": "STATIC_VERIFIED",
                                "basis": "AST_NEXTJS_APP_ROUTE",
                                "source_context": get_snippet(node.start_point[0] + 1, node.end_point[0] + 1),
                            })
            
            # Arrow functions in const declarations
            elif node.type == "lexical_declaration":
                for child in node.children:
                    if child.type == "variable_declarator":
                        var_name = None
                        for gc in child.children:
                            if gc.type == "identifier":
                                var_name = get_text(gc)
                            elif gc.type == "arrow_function":
                                line_start = gc.start_point[0] + 1
                                line_end = gc.end_point[0] + 1
                                symbols.append({
                                    "name": var_name,
                                    "qualified_name": var_name,
                                    "symbol_type": "arrow_function",
                                    "signature": f"const {var_name} = (...) =>",
                                    "start_line": gc.start_point[0] + 1,
                                    "end_line": gc.end_point[0] + 1,
                                })
                                export_names.add(var_name)
                                local_function_names.add(var_name)
            
            # Method definitions and TypeScript abstract method signatures
            elif node.type in ("method_definition", "abstract_method_signature"):
                for child in node.children:
                    if child.type == "property_identifier":
                        method_name = get_text(child)
                        is_abstract = node.type == "abstract_method_signature"
                        symbols.append({
                            "name": method_name,
                            "qualified_name": f"{current_class}.{method_name}" if current_class else method_name,
                            "symbol_type": "method",
                            "signature": f"abstract {method_name}(...)" if is_abstract else f"method {method_name}(...)",
                            "start_line": node.start_point[0] + 1 if is_abstract else child.start_point[0] + 1,
                            "end_line": node.end_point[0] + 1 if is_abstract else child.end_point[0] + 1,
                        })
                        local_function_names.add(method_name)
                        break
            
            # CommonJS property function/arrow assignments:
            # e.g., app.handle = function handle(...) { ... }, exports.foo = () => ...
            if node.type == "assignment_expression":
                left = node.child_by_field_name("left")
                right = node.child_by_field_name("right")
                if left is not None and right is not None and right.type in ("function_expression", "arrow_function"):
                    lhs_text = get_text(left).strip()
                    if "." in lhs_text and len(lhs_text) <= 120:
                        prop_name = lhs_text.rsplit(".", 1)[-1].strip()
                        if prop_name and prop_name.isidentifier():
                            sig_line = get_text(node).splitlines()[0][:200]
                            sym_type = "arrow_function" if right.type == "arrow_function" else "method"
                            symbols.append({
                                "name": prop_name,
                                "qualified_name": lhs_text,
                                "symbol_type": sym_type,
                                "signature": sig_line,
                                "start_line": node.start_point[0] + 1,
                                "end_line": node.end_point[0] + 1,
                            })
                            export_names.add(lhs_text)
                            local_function_names.add(prop_name)
                            local_symbols[prop_name] = lhs_text
                            function_stack.append(current_function)
                            current_function = lhs_text

            # Public field definitions (arrow function properties)
            elif node.type == "public_field_definition":
                field_name = None
                for child in node.children:
                    if child.type == "property_identifier":
                        field_name = get_text(child)
                    elif child.type == "arrow_function":
                        line_start = child.start_point[0] + 1
                        line_end = child.end_point[0] + 1
                        symbols.append({
                            "name": field_name,
                            "qualified_name": f"{current_class}.{field_name}" if current_class else field_name,
                            "symbol_type": "arrow_function",
                            "signature": f"const {field_name} = (...) =>",
                            "start_line": child.start_point[0] + 1,
                            "end_line": child.end_point[0] + 1,
                        })
                        export_names.add(field_name)
                        local_function_names.add(field_name)
            
            # CONSTRUCTS: new ClassName() - handle new_expression nodes
            if node.type == "new_expression":
                # Find source symbol (enclosing function/class)
                source_symbol = function_stack[-1] if function_stack else current_function
                if not source_symbol:
                    source_symbol = get_enclosing_function(node)
                
                source_line = node.start_point[0] + 1
                source_context = get_snippet(source_line - 2, source_line + 1)
                
                constructor = node.child_by_field_name("constructor")
                if constructor:
                    target_name = get_text(constructor)
                    target_symbol = target_name
                    target_ref = target_name
                    
                    if target_name in imported_names or target_name in import_aliases:
                        status = "STATIC_VERIFIED"
                        target_qualified = import_aliases.get(target_name, target_name)
                    elif target_name in local_class_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = target_name
                    else:
                        status = "STATIC_INFERRED"
                        target_qualified = None
                    
                    dependencies.append({
                        "edge_type": "CONSTRUCTS",
                        "source_symbol": source_symbol,
                        "target_symbol": target_name,
                        "target_qualified": target_qualified,
                        "target_ref": target_name,
                        "receiver": None,
                        "source_line": source_line,
                        "source_column": node.start_point[1],
                        "status": status,
                        "basis": "AST_NEW_RESOLUTION",
                        "source_context": source_context,
                    })
            
            # Call expressions - handle all call types
            if node.type == "call_expression":
                # Find source symbol (enclosing function/class)
                source_symbol = function_stack[-1] if function_stack else current_function
                if not source_symbol:
                    source_symbol = get_enclosing_function(node)
                
                source_line = node.start_point[0] + 1
                source_context = "\n".join(source_lines[max(0, source_line - 3):source_line + 1])
                
                callee = node.child_by_field_name("function")
                if callee:
                    # CONSTRUCTS: new ClassName()
                    if callee.type == "new_expression":
                        constructor = callee.child_by_field_name("constructor")
                        if constructor:
                            target_name = get_text(constructor)
                            target_symbol = target_name
                            target_ref = target_name
                            
                            if target_name in imported_names or target_name in import_aliases:
                                status = "STATIC_VERIFIED"
                                target_qualified = import_aliases.get(target_name, target_name)
                            elif target_name in local_class_names:
                                status = "STATIC_VERIFIED"
                                target_qualified = target_name
                            else:
                                status = "STATIC_INFERRED"
                                target_qualified = None
                            
                            dependencies.append({
                                "edge_type": "CONSTRUCTS",
                                "source_symbol": source_symbol,
                                "target_symbol": target_name,
                                "target_qualified": target_qualified,
                                "target_ref": target_name,
                                "receiver": None,
                                "source_line": source_line,
                                "source_column": node.start_point[1],
                                "status": status,
                                "basis": "AST_NEW_RESOLUTION",
                                "source_context": source_context,
                            })
                    
                    elif callee.type == "identifier":
                        # func() - local or imported function
                        target_name = get_text(callee)
                        target_symbol = target_name
                        target_ref = target_name

                        # Emit AST_IMPORT edge for CommonJS require('...')
                        if target_name == "require":
                            arguments_node = node.child_by_field_name("arguments")
                            if arguments_node:
                                for arg in arguments_node.children:
                                    if arg.type == "string":
                                        mod_path = source_bytes[arg.start_byte:arg.end_byte].decode("utf-8", errors="ignore").strip("'\"")
                                        if mod_path:
                                            import_targets.append(mod_path)
                                            dependencies.append({
                                                "edge_type": "AST_IMPORT",
                                                "source_ref": source_symbol,
                                                "target_ref": mod_path,
                                                "source_line": source_line,
                                                "source_column": node.start_point[1],
                                                "status": "STATIC_VERIFIED" if mod_path.startswith(".") else "STATIC_INFERRED",
                                                "basis": "AST_REQUIRE_RESOLUTION",
                                                "source_context": source_context,
                                            })
                                        break
                        
                        if target_name in imported_names or target_name in import_aliases:
                            status = "STATIC_VERIFIED"
                            target_qualified = import_aliases.get(target_name, target_name)
                        elif target_name in local_function_names:
                            status = "STATIC_VERIFIED"
                            target_qualified = target_name
                        elif target_name in local_class_names:
                            status = "STATIC_VERIFIED"
                            target_qualified = target_name
                        else:
                            status = "STATIC_INFERRED"
                            target_qualified = None
                        
                        dependencies.append({
                            "edge_type": "CALLS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_name,
                            "target_qualified": target_qualified,
                            "target_ref": target_name,
                            "receiver": None,
                            "source_line": source_line,
                            "source_column": node.start_point[1],
                            "status": status,
                            "basis": "AST_CALL_RESOLUTION",
                            "source_context": source_context,
                        })
                    
                    elif callee.type == "member_expression":
                        # Express.js route detection: app.get('/path', handler), router.get('/path', handler), etc.
                        express_methods = {"get", "post", "put", "delete", "patch", "head", "options", "use"}
                        express_objects = {"app", "router", "api"}
                        
                        obj_node = callee.child_by_field_name("object")
                        prop_node = callee.child_by_field_name("property")
                        
                        receiver = get_text(obj_node) if obj_node else None
                        method = get_text(prop_node) if prop_node else None
                        
                        if receiver in express_objects and method in express_methods:
                            # Extract route path from first argument (arguments node)
                            route_path = None
                            arguments_node = node.child_by_field_name("arguments")
                            if arguments_node:
                                for arg in arguments_node.children:
                                    if arg.type == "string":
                                        route_path = source_bytes[arg.start_byte:arg.end_byte].decode("utf-8").strip('"\'')
                                        break
                            
                            # Get handler name from LAST function/identifier in arguments (skip string literals)
                            # In Express: app.get('/path', middleware1, middleware2, handler)
                            # The LAST function/identifier is the actual handler
                            handler_name = None
                            candidate_handlers = []
                            if arguments_node:
                                for arg in arguments_node.children:
                                    if arg.type in ("identifier", "arrow_function", "function_expression"):
                                        if arg.type == "identifier":
                                            candidate = get_text(arg)
                                        elif arg.type in ("arrow_function", "function_expression"):
                                            candidate = f"inline_{method}_{route_path}" if route_path else f"inline_{method}"
                                        candidate_handlers.append(candidate)
                            
                            if candidate_handlers:
                                handler_name = candidate_handlers[-1]  # Take the LAST handler (actual handler, not middleware)
                            
# Create HANDLES edge for Express route
                            if route_path and handler_name:
                                source_symbol = f"{method.upper()} {route_path}"
                                target_symbol = handler_name
                                target_qualified = f"{receiver}.{handler_name}" if receiver else handler_name
                                
                                dependencies.append({
                                    "edge_type": "HANDLES",
                                    "source_symbol": source_symbol,
                                    "target_symbol": handler_name,
                                    "target_qualified": target_qualified,
                                    "target_ref": handler_name,
                                    "receiver": receiver,
                                    "source_line": node.start_point[0] + 1,
                                    "source_column": node.start_point[1],
                                    "status": "STATIC_VERIFIED",
                                    "basis": "AST_EXPRESS_ROUTE",
                                    "source_context": source_context,
                                })
                        
                        # Also handle member expression calls (obj.method() or Module.function())
                        obj_node = callee.child_by_field_name("object")
                        prop_node = callee.child_by_field_name("property")
                        
                        receiver = get_text(obj_node) if obj_node else None
                        method = get_text(prop_node) if prop_node else None
                                                
                        target_symbol = f"{receiver}.{method}" if receiver else method
                        target_ref = method
                        target_qualified = None
                        
                        if receiver in import_aliases:
                            status = "STATIC_VERIFIED"
                            target_qualified = f"{import_aliases[receiver]}.{method}"
                        elif receiver and receiver[0].isupper() and receiver in local_class_names:
                            status = "STATIC_VERIFIED"
                            target_qualified = f"{receiver}.{method}"
                        elif receiver in imported_names:
                            status = "STATIC_VERIFIED"
                            target_qualified = f"{receiver}.{method}"
                        else:
                            status = "STATIC_INFERRED"
                        
                        dependencies.append({
                            "edge_type": "CALLS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": receiver,
                            "source_line": source_line,
                            "source_column": node.start_point[1],
                            "status": status,
                            "basis": "AST_CALL_RESOLUTION",
                            "source_context": source_context,
                        })
                
            # THROWS: Throw statements
            if node.type == "throw_statement":
                # throw_statement children: [0] throw, [1] expression, [2] ;
                argument = node.children[1] if len(node.children) > 1 else None
                if argument:
                    if argument.type == "new_expression":
                        constructor = argument.child_by_field_name("constructor")
                        if constructor:
                            exc_name = get_text(constructor)
                        else:
                            exc_name = "Error"
                    elif argument.type == "identifier":
                        exc_name = get_text(argument)
                    else:
                        exc_name = "Error"
                    
                    target_symbol = exc_name
                    target_ref = exc_name
                    target_qualified = None
                    
                    if exc_name in imported_names or exc_name in import_aliases:
                        status = "STATIC_VERIFIED"
                        target_qualified = import_aliases.get(exc_name, exc_name)
                    elif exc_name in local_class_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = exc_name
                    else:
                        status = "STATIC_INFERRED"
                    
                    source_symbol = function_stack[-1] if function_stack else current_function
                    if not source_symbol:
                        source_symbol = get_enclosing_function(node)
                    
                    source_line = node.start_point[0] + 1
                    source_context = get_snippet(source_line - 2, source_line + 1)
                    
                    dependencies.append({
                        "edge_type": "THROWS",
                        "source_symbol": source_symbol,
                        "target_symbol": target_symbol,
                        "target_qualified": target_qualified,
                        "target_ref": target_ref,
                        "receiver": None,
                        "source_line": source_line,
                        "source_column": node.start_point[1],
                        "status": status,
                        "basis": "AST_THROW_RESOLUTION",
                        "source_context": source_context,
                    })
            
            # Try/Catch statements - CATCHES
            if node.type == "catch_clause":
                parameter = node.child_by_field_name("parameter")
                if parameter:
                    if parameter.type == "identifier":
                        exc_name = get_text(parameter)
                    else:
                        exc_name = "Error"
                    
                    target_symbol = exc_name
                    target_ref = exc_name
                    target_qualified = None
                    
                    if exc_name in imported_names or exc_name in import_aliases:
                        status = "STATIC_VERIFIED"
                        target_qualified = import_aliases.get(exc_name, exc_name)
                    elif exc_name in local_class_names:
                        status = "STATIC_VERIFIED"
                        target_qualified = exc_name
                    else:
                        status = "STATIC_INFERRED"
                    
                    source_symbol = function_stack[-1] if function_stack else current_function
                    if not source_symbol:
                        source_symbol = get_enclosing_function(node)
                    
                    source_line = node.start_point[0] + 1
                    source_context = get_snippet(source_line - 2, source_line + 1)
                    
                    dependencies.append({
                        "edge_type": "CATCHES",
                        "source_symbol": source_symbol,
                        "target_symbol": target_symbol,
                        "target_qualified": target_qualified,
                        "target_ref": target_ref,
                        "receiver": None,
                        "source_line": source_line,
                        "source_column": node.start_point[1],
                        "status": status,
                        "basis": "AST_CATCH_RESOLUTION",
                        "source_context": source_context,
                    })
            
            # Return statements - RETURNS
            if node.type == "return_statement":
                argument = node.child_by_field_name("argument")
                if argument:
                    if argument.type == "call_expression":
                        callee = argument.child_by_field_name("function")
                        if callee and callee.type == "identifier":
                            ret_name = get_text(callee)
                        else:
                            ret_name = "value"
                    elif argument.type == "identifier":
                        ret_name = get_text(argument)
                    elif argument.type == "member_expression":
                        prop_node = argument.child_by_field_name("property")
                        if prop_node:
                            ret_name = get_text(prop_node)
                        else:
                            ret_name = "value"
                    else:
                        ret_name = "value"
                    
                    target_symbol = ret_name
                    target_ref = ret_name
                    target_qualified = None
                    
                    if ret_name in imported_names or ret_name in import_aliases:
                        status = "STATIC_VERIFIED"
                        target_qualified = import_aliases.get(ret_name, ret_name)
                    elif ret_name in local_symbols:
                        status = "STATIC_VERIFIED"
                        target_qualified = local_symbols.get(ret_name)
                    else:
                        status = "STATIC_INFERRED"
                    
                    source_symbol = function_stack[-1] if function_stack else current_function
                    if not source_symbol:
                        source_symbol = get_enclosing_function(node)
                    
                    source_line = node.start_point[0] + 1
                    source_context = get_snippet(source_line - 2, source_line + 1)
                    
                    dependencies.append({
                        "edge_type": "RETURNS",
                        "source_symbol": source_symbol,
                        "target_symbol": target_symbol,
                        "target_qualified": target_qualified,
                        "target_ref": target_ref,
                        "receiver": None,
                        "source_line": source_line,
                        "source_column": node.start_point[1],
                        "status": status,
                        "basis": "AST_RETURN_RESOLUTION",
                        "source_context": source_context,
                    })
            
            # Member expressions (property access) - READS/ACCESSES
            if node.type == "member_expression":
                obj_node = node.child_by_field_name("object")
                prop_node = node.child_by_field_name("property")
                
                if obj_node and prop_node:
                    receiver = get_text(obj_node)
                    prop = get_text(prop_node)
                    
                    # Check if this is a class field access (this.field or ClassName.field)
                    is_class_field = False
                    target_qualified = None
                    status = "STATIC_INFERRED"
                    
                    if receiver in local_class_names:
                        # ClassName.field
                        is_class_field = True
                        target_qualified = f"{receiver}.{prop}"
                        status = "STATIC_VERIFIED"
                    elif receiver == "this" and current_class:
                        # this.field inside a class method
                        is_class_field = True
                        target_qualified = f"{current_class}.{prop}"
                        status = "STATIC_VERIFIED" if prop in class_fields.get(current_class, set()) else "STATIC_INFERRED"
                    elif receiver in class_fields and prop in class_fields[receiver]:
                        # receiver.field where receiver is a tracked object
                        is_class_field = True
                        status = "STATIC_VERIFIED"
                    
                    if is_class_field:
                        target_symbol = prop
                        target_ref = prop
                        
                        source_symbol = function_stack[-1] if function_stack else current_function
                        if not source_symbol:
                            source_symbol = get_enclosing_function(node)
                        
                        source_line = node.start_point[0] + 1
                        source_context = get_snippet(source_line - 2, source_line + 1)
                        
                        dependencies.append({
                            "edge_type": "READS",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": receiver,
                            "source_line": source_line,
                            "source_column": node.start_point[1],
                            "status": status,
                            "basis": "AST_READ_RESOLUTION",
                            "source_context": source_context,
                        })
                        
                        dependencies.append({
                            "edge_type": "ACCESSES",
                            "source_symbol": source_symbol,
                            "target_symbol": target_symbol,
                            "target_qualified": target_qualified,
                            "target_ref": target_ref,
                            "receiver": receiver,
                            "source_line": source_line,
                            "source_column": node.start_point[1],
                            "status": status,
                            "basis": "AST_ACCESS_RESOLUTION",
                            "source_context": source_context,
                        })
            
# Assignment expressions - WRITES
            if node.type in ("assignment_expression", "update_expression"):
                left = node.child_by_field_name("left") if node.type == "assignment_expression" else node.child_by_field_name("argument")
                if left and left.type == "member_expression":
                    obj_node = left.child_by_field_name("object")
                    prop_node = left.child_by_field_name("property")
                    
                    if obj_node and prop_node:
                        receiver = get_text(obj_node)
                        prop = get_text(prop_node)
                        
                        target_qualified = None
                        status = "STATIC_INFERRED"
                        
                        # Check if this is a class field write (this.field or ClassName.field)
                        is_class_field = False
                        if receiver in local_class_names:
                            # ClassName.field
                            is_class_field = True
                            target_qualified = f"{receiver}.{prop}"
                            status = "STATIC_VERIFIED"
                        elif receiver == "this" and current_class:
                            # this.field inside a class method
                            is_class_field = True
                            target_qualified = f"{current_class}.{prop}"
                            status = "STATIC_VERIFIED" if prop in class_fields.get(current_class, set()) else "STATIC_INFERRED"
                        elif receiver in class_fields and prop in class_fields[receiver]:
                            # receiver.field where receiver is a tracked object
                            is_class_field = True
                            status = "STATIC_VERIFIED"
                        
                        if is_class_field:
                            target_symbol = prop
                            target_ref = prop
                            
                            source_symbol = function_stack[-1] if function_stack else current_function
                            if not source_symbol:
                                source_symbol = get_enclosing_function(node)
                            
                            source_line = node.start_point[0] + 1
                            source_context = get_snippet(source_line - 2, source_line + 1)
                            
                            dependencies.append({
                                "edge_type": "WRITES",
                                "source_symbol": source_symbol,
                                "target_symbol": target_symbol,
                                "target_qualified": target_qualified,
                                "target_ref": target_ref,
                                "receiver": receiver,
                                "source_line": source_line,
                                "source_column": node.start_point[1],
                                "status": status,
                                "basis": "AST_WRITE_RESOLUTION",
                                "source_context": source_context,
                            })
            
            for child in node.children:
                walk(child, rel_path)
            if len(function_stack) > _pushed_fn_depth:
                del function_stack[_pushed_fn_depth:]
                current_function = _prev_current_fn
        
        # Single pass walk
        walk_rel_path = rel_path if rel_path else file_path.name
        walk(tree.root_node, walk_rel_path)
        
        # Deduplicate import targets
        unique_targets = list(dict.fromkeys(import_targets))

        # Build ORM evidence from detected Prisma/TypeORM/Sequelize/Mongoose models
        orm_evidence = self._build_orm_evidence(source, rel_path or file_path.name)
        
        return {
            "symbols": symbols,
            "dependencies": dependencies,
            "imports_list": "\n".join(import_targets[:200]),
            "orm_evidence": orm_evidence.model_dump() if orm_evidence else None,
            "error": None,
        }

    
    def _build_orm_evidence(self, source: str, file_path: str) -> Optional[OrmEvidence]:
        """Build ORM evidence from detected Prisma/TypeORM/Sequelize/Mongoose models."""
        models = []
        repositories = []
        database_clients = []
        queries = []
        raw_sql = []
        database_engines = []
        relationships = []
        
        lines = source.split('\n')
        
        # Detect Prisma models (schema.prisma files)
        if file_path.endswith('.prisma') or 'schema.prisma' in file_path:
            prisma_models = self._detect_prisma_models(source, lines, file_path)
            models.extend(prisma_models)
        else:
            # Detect TypeORM models
            typeorm_models = self._detect_typeorm_models(source, lines, file_path)
            models.extend(typeorm_models)
            
            # Detect Sequelize models
            sequelize_models = self._detect_sequelize_models(source, lines, file_path)
            models.extend(sequelize_models)
            
            # Detect Mongoose models
            mongoose_models = self._detect_mongoose_models(source, lines, file_path)
            models.extend(mongoose_models)
        
        # Detect repositories
        repos = self._detect_repositories(source, lines, file_path)
        repositories.extend(repos)
        
        # Detect database clients
        clients = self._detect_database_clients(source, lines, file_path)
        database_clients.extend(clients)
        
        # Detect queries
        query_list = self._detect_queries(source, lines, file_path)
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

    def _detect_prisma_models(self, source: str, lines: List[str], file_path: str) -> List[OrmModelEvidence]:
        """Detect Prisma models from schema.prisma."""
        models = []
        
        import re
        # Prisma model pattern: model ModelName { ... }
        model_pattern = re.compile(r'model\s+(\w+)\s*\{([^}]+)\}', re.DOTALL)
        
        for match in model_pattern.finditer(source):
            model_name = match.group(1)
            model_body = match.group(2)
            
            columns = []
            primary_keys = []
            relationships = []
            
            # Parse fields: fieldName Type @attributes
            field_pattern = re.compile(r'(\w+)\s+(\w+)(?:\s*(@@?[\w\(\)\[\]".\s,]+))?')
            
            for line in model_body.split('\n'):
                line = line.strip()
                if not line or line.startswith('//'):
                    continue
                
                field_match = field_pattern.match(line)
                if field_match:
                    field_name = field_match.group(1)
                    field_type = field_match.group(2)
                    attributes = field_match.group(3) or ''
                    
                    is_primary_key = '@id' in attributes
                    is_unique = '@unique' in attributes
                    is_nullable = '?' not in line  # Prisma uses ? for optional
                    
                    if is_primary_key:
                        primary_keys.append(field_name)
                    
                    col = OrmColumnEvidence(
                        name=field_name,
                        column_name=field_name,
                        data_type=field_type,
                        is_primary_key=is_primary_key,
                        is_nullable=is_nullable,
                        is_unique=is_unique,
                        provenance=EvidenceStatus.VERIFIED,
                        evidence=[EvidenceRef(source_type='ast_prisma_model', location=f'{file_path}:{source[:match.start()].count(chr(10)) + 1}')],
                    )
                    columns.append(col)
                
                # Detect relations: posts Post[]
                rel_match = re.match(r'(\w+)\s+(\w+)\[\]', line)
                if rel_match:
                    rel_name = rel_match.group(1)
                    target_entity = rel_match.group(2)
                    relationships.append(OrmRelationshipEvidence(
                        source_entity=model_name,
                        target_entity=target_entity,
                        relationship_type=OrmRelationshipType.ONE_TO_MANY,
                        source_field=rel_name,
                        target_field='',
                        provenance=EvidenceStatus.VERIFIED,
                        evidence=[EvidenceRef(source_type='ast_prisma_relation', location=f'{file_path}:{source[:match.start()].count(chr(10)) + 1}')],
                    ))
            
            models.append(OrmModelEvidence(
                symbol_id=f'{file_path}::{model_name}',
                name=model_name,
                orm_framework=OrmFramework.PRISMA,
                table_name=model_name.lower(),
                columns=columns,
                relationships=relationships,
                primary_keys=primary_keys,
                provenance=EvidenceStatus.VERIFIED,
                evidence=[EvidenceRef(source_type='ast_prisma_model', location=f'{file_path}:{source[:match.start()].count(chr(10)) + 1}')],
                language='typescript',
                file_path=file_path,
            ))
        
        return models

    def _detect_typeorm_models(self, source: str, lines: List[str], file_path: str) -> List[OrmModelEvidence]:
        """Detect TypeORM entities."""
        models = []
        
        import re
        # TypeORM @Entity decorator
        entity_pattern = re.compile(r'@Entity\s*\(?\s*(?P<quote>["\']?)(?P<name>\w+)(?P=quote)\s*\)?')
        
        lines_with_idx = list(enumerate(lines))
        for i, line in lines_with_idx:
            entity_match = entity_pattern.search(line)
            if entity_match:
                table_name = entity_match.group(2)
                
                # Find the class declaration after this decorator
                class_name = None
                for j in range(i + 1, min(i + 10, len(lines))):
                    class_match = re.search(r'export\s+class\s+(\w+)', lines[j])
                    if class_match:
                        class_name = class_match.group(1)
                        break
                
                if not class_name:
                    continue
                
                # Extract columns and relationships from class body
                columns = []
                relationships = []
                primary_keys = []
                
                # Look for @Column, @PrimaryColumn, @CreateDateColumn, etc.
                col_pattern = re.compile(r'@(PrimaryColumn|Column|CreateDateColumn|UpdateDateColumn|DeleteDateColumn|VersionColumn|OneToOne|OneToMany|ManyToOne|ManyToMany|JoinColumn|JoinTable)\s*\(?([^)]*)\)?')
                
                # Find class body
                class_start = None
                for j in range(i, len(lines)):
                    if 'class ' in lines[j] and '{' in lines[j]:
                        class_start = j
                        break
                
                if class_start is not None:
                    # Find end of class (simple brace matching)
                    brace_count = 0
                    class_end = None
                    for j in range(class_start, len(lines)):
                        brace_count += lines[j].count('{')
                        brace_count -= lines[j].count('}')
                        if brace_count == 0 and j > class_start:
                            class_end = j
                            break
                    
                    if class_end:
                        class_body = '\n'.join(lines[class_start:class_end + 1])
                        
                        # Find all decorators in class body
                        for col_match in col_pattern.finditer(class_body):
                            decorator_type = col_match.group(1)
                            args = col_match.group(2) if col_match.group(2) else ''
                            
                            if decorator_type in ('PrimaryColumn', 'Column', 'CreateDateColumn', 'UpdateDateColumn', 'DeleteDateColumn', 'VersionColumn'):
                                # Extract field name from next line
                                field_line_idx = class_body[:col_match.start()].count('\n') + class_start
                                if field_line_idx + 1 < len(lines):
                                    next_line = lines[field_line_idx + 1].strip()
                                    field_match = re.match(r'(\w+)\s*:\s*\w+', next_line)
                                    if field_match:
                                        field_name = field_match.group(1)
                                        is_pk = decorator_type == 'PrimaryColumn' or 'primary' in args.lower()
                                        if is_pk:
                                            primary_keys.append(field_name)
                                        
                                        col = OrmColumnEvidence(
                                            name=field_name,
                                            column_name=field_name,
                                            data_type=None,
                                            is_primary_key=is_pk,
                                            provenance=EvidenceStatus.VERIFIED,
                                            evidence=[EvidenceRef(source_type='ast_typeorm_column', location=f'{file_path}:{field_line_idx + 1}')],
                                        )
                                        columns.append(col)
                            
                            elif decorator_type in ('OneToOne', 'OneToMany', 'ManyToOne', 'ManyToMany'):
                                # Extract field name
                                field_line_idx = class_body[:col_match.start()].count('\n') + class_start
                                if field_line_idx + 1 < len(lines):
                                    next_line = lines[field_line_idx + 1].strip()
                                    field_match = re.match(r'(\w+)\s*:\s*\w+', next_line)
                                    if field_match:
                                        field_name = field_match.group(1)
                                        target_entity = None
                                        # Extract target entity from args
                                        entity_match = re.search(r'=>\s*\w+\s*\.\s*(\w+)', args)
                                        if not entity_match:
                                            entity_match = re.search(r'"(\w+)"', args)
                                        if entity_match:
                                            target_entity = entity_match.group(1)
                                        
                                        rel_type_map = {
                                            'OneToOne': OrmRelationshipType.ONE_TO_ONE,
                                            'OneToMany': OrmRelationshipType.ONE_TO_MANY,
                                            'ManyToOne': OrmRelationshipType.MANY_TO_ONE,
                                            'ManyToMany': OrmRelationshipType.MANY_TO_MANY,
                                        }
                                        
                                        relationships.append(OrmRelationshipEvidence(
                                            source_entity=class_name,
                                            target_entity=target_entity or '',
                                            relationship_type=rel_type_map.get(decorator_type, OrmRelationshipType.MANY_TO_ONE),
                                            source_field=field_name,
                                            target_field='',
                                            provenance=EvidenceStatus.VERIFIED,
                                            evidence=[EvidenceRef(source_type='ast_typeorm_relation', location=f'{file_path}:{field_line_idx + 1}')],
                                        ))
                
                models.append(OrmModelEvidence(
                    symbol_id=f'{file_path}::{class_name}',
                    name=class_name,
                    orm_framework=OrmFramework.TYPEORM,
                    table_name=table_name,
                    columns=columns,
                    relationships=relationships,
                    primary_keys=primary_keys,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type='ast_typeorm_entity', location=f'{file_path}:{i + 1}')],
                    language='typescript',
                    file_path=file_path,
                ))
        
        return models

    def _detect_sequelize_models(self, source: str, lines: List[str], file_path: str) -> List[OrmModelEvidence]:
        """Detect Sequelize models."""
        models = []
        
        import re
        # Sequelize model definition: sequelize.define('ModelName', { ... }) or class ModelName extends Model
        # Class-based: class User extends Model { ... }
        class_pattern = re.compile(r'class\s+(\w+)\s+extends\s+Model')
        
        for match in class_pattern.finditer(source):
            class_name = match.group(1)
            
            # Find class body
            class_start_idx = source[:match.start()].count('\n')
            brace_count = 0
            class_end = None
            for j in range(class_start_idx, len(lines)):
                brace_count += lines[j].count('{')
                brace_count -= lines[j].count('}')
                if brace_count == 0 and j > class_start_idx:
                    class_end = j
                    break
            
            if class_end is None:
                continue
            
            class_body = '\n'.join(lines[class_start_idx:class_end + 1])
            
            columns = []
            primary_keys = []
            relationships = []
            
            # Look for static initAttributes or field definitions
            # Static initAttributes: static initAttributes(sequelize) { ... }
            init_attr_match = re.search(r'static\s+initAttributes\s*\([^)]*\)\s*\{([^}]+)\}', class_body, re.DOTALL)
            if init_attr_match:
                attr_body = init_attr_match.group(1)
                # Parse fields: fieldName: { type: DataTypes.STRING, ... }
                field_pattern = re.compile(r'(\w+):\s*\{[^}]*type:\s*DataTypes\.(\w+)')
                for field_match in field_pattern.finditer(attr_body):
                    field_name = field_match.group(1)
                    field_type = field_match.group(2)
                    
                    col = OrmColumnEvidence(
                        name=field_name,
                        column_name=field_name,
                        data_type=field_type,
                        provenance=EvidenceStatus.VERIFIED,
                        evidence=[EvidenceRef(source_type='ast_sequelize_model', location=f'{file_path}:{class_start_idx + 1}')],
                    )
                    columns.append(col)
            
            # Also check for @Column decorators if using sequelize-typescript
            col_decorator_pattern = re.compile(r'@Column\s*\(?([^)]*)\)?')
            for col_match in col_decorator_pattern.finditer(class_body):
                field_line_idx = class_body[:col_match.start()].count('\n') + class_start_idx
                if field_line_idx + 1 < len(lines):
                    next_line = lines[field_line_idx + 1].strip()
                    field_match = re.match(r'(\w+)\s*:', next_line)
                    if field_match:
                        field_name = field_match.group(1)
                        col = OrmColumnEvidence(
                            name=field_name,
                            column_name=field_name,
                            provenance=EvidenceStatus.VERIFIED,
                            evidence=[EvidenceRef(source_type='ast_sequelize_column', location=f'{file_path}:{field_line_idx + 1}')],
                        )
                        columns.append(col)
            
            models.append(OrmModelEvidence(
                symbol_id=f'{file_path}::{class_name}',
                name=class_name,
                orm_framework=OrmFramework.SEQUELIZE,
                table_name=class_name.lower(),
                columns=columns,
                relationships=relationships,
                primary_keys=primary_keys,
                provenance=EvidenceStatus.VERIFIED,
                evidence=[EvidenceRef(source_type='ast_sequelize_model', location=f'{file_path}:{class_start_idx + 1}')],
                language='typescript',
                file_path=file_path,
            ))
        
        return models

    def _detect_mongoose_models(self, source: str, lines: List[str], file_path: str) -> List[OrmModelEvidence]:
        """Detect Mongoose models."""
        models = []
        
        import re
        # Mongoose schema: const UserSchema = new Schema({ ... })
        schema_pattern = re.compile(r'const\s+(\w+)Schema\s*=\s*new\s+Schema\s*\(([^)]+)\)', re.DOTALL)
        
        for match in schema_pattern.finditer(source):
            schema_name = match.group(1).replace('Schema', '')
            schema_body = match.group(2)
            
            columns = []
            primary_keys = []
            
            # Parse schema fields: fieldName: { type: String, ... }
            field_pattern = re.compile(r'(\w+):\s*\{[^}]*type:\s*([^,\}]+)')
            for field_match in field_pattern.finditer(schema_body):
                field_name = field_match.group(1)
                field_type = field_match.group(2).strip()
                
                is_pk = field_name in ('_id', 'id') or '_id' in field_type
                if is_pk:
                    primary_keys.append(field_name)
                
                col = OrmColumnEvidence(
                    name=field_name,
                    column_name=field_name,
                    data_type=field_type,
                    is_primary_key=is_pk,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type='ast_mongoose_schema', location=f'{file_path}:{source[:match.start()].count(chr(10)) + 1}')],
                )
                columns.append(col)
            
            models.append(OrmModelEvidence(
                symbol_id=f'{file_path}::{schema_name}',
                name=schema_name,
                orm_framework=OrmFramework.MONGOOSE,
                table_name=schema_name.lower(),
                columns=columns,
                primary_keys=primary_keys,
                provenance=EvidenceStatus.VERIFIED,
                evidence=[EvidenceRef(source_type='ast_mongoose_schema', location=f'{file_path}:{source[:match.start()].count(chr(10)) + 1}')],
                language='typescript',
                file_path=file_path,
            ))
        
        # Also check for mongoose.model('ModelName', schema)
        # Pattern for mongoose.model('ModelName', schema) - handles both single and double quotes
        model_call_pattern = re.compile("mongoose\\.model\\s*\\(\\s*[\"\'](\\w+)[\"\']")
        for match in model_call_pattern.finditer(source):
            model_name = match.group(1)
            # If we already have this model from schema, skip
            if not any(m.name == model_name for m in models):
                models.append(OrmModelEvidence(
                    symbol_id=f'{file_path}::{model_name}',
                    name=model_name,
                    orm_framework=OrmFramework.MONGOOSE,
                    table_name=model_name.lower(),
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type='ast_mongoose_model', location=f'{file_path}:{source[:match.start()].count(chr(10)) + 1}')],
                    language='typescript',
                    file_path=file_path,
                ))
        
        return models

    def _detect_repositories(self, source: str, lines: List[str], file_path: str) -> List[RepositoryEvidence]:
        """Detect repository patterns."""
        repositories = []
        
        import re
        # TypeORM Repository
        repo_pattern = re.compile(r'Repository\s*<\s*(\w+)\s*>')
        for match in repo_pattern.finditer(source):
            entity_name = match.group(1)
            repositories.append(RepositoryEvidence(
                symbol_id=f'{file_path}::Repository_{entity_name}',
                name=f'{entity_name}Repository',
                orm_framework=OrmFramework.TYPEORM,
                repository_type='Repository',
                entity_name=entity_name,
                base_interfaces=['Repository'],
                provenance=EvidenceStatus.INFERRED,
                evidence=[EvidenceRef(source_type='ast_typeorm_repository', location=f'{file_path}:{source[:match.start()].count(chr(10)) + 1}')],
                language='typescript',
                file_path=file_path,
            ))
        
        return repositories

    def _detect_database_clients(self, source: str, lines: List[str], file_path: str) -> List[DatabaseClientEvidence]:
        """Detect database clients."""
        clients = []
        
        import re
        # PrismaClient
        if 'PrismaClient' in source:
            clients.append(DatabaseClientEvidence(
                symbol_id=f'{file_path}::PrismaClient',
                name='PrismaClient',
                client_type='PrismaClient',
                database_engine=DatabaseEngine.POSTGRESQL,  # Default assumption
                provenance=EvidenceStatus.VERIFIED,
                evidence=[EvidenceRef(source_type='ast_prisma_client', location=f'{file_path}:1')],
                language='typescript',
                file_path=file_path,
            ))
        
        # TypeORM DataSource/Connection
        if 'DataSource' in source or 'createConnection' in source:
            clients.append(DatabaseClientEvidence(
                symbol_id=f'{file_path}::TypeORMDataSource',
                name='TypeORM DataSource',
                client_type='DataSource',
                database_engine=DatabaseEngine.UNKNOWN,
                provenance=EvidenceStatus.INFERRED,
                evidence=[EvidenceRef(source_type='ast_typeorm_datasource', location=f'{file_path}:1')],
                language='typescript',
                file_path=file_path,
            ))
        
        # Sequelize
        if 'sequelize' in source.lower() and ('new Sequelize' in source or 'createConnection' in source):
            clients.append(DatabaseClientEvidence(
                symbol_id=f'{file_path}::Sequelize',
                name='Sequelize',
                client_type='Sequelize',
                database_engine=DatabaseEngine.UNKNOWN,
                provenance=EvidenceStatus.INFERRED,
                evidence=[EvidenceRef(source_type='ast_sequelize_connection', location=f'{file_path}:1')],
                language='typescript',
                file_path=file_path,
            ))
        
        # Mongoose
        if 'mongoose' in source and ('connect' in source or 'createConnection' in source):
            clients.append(DatabaseClientEvidence(
                symbol_id=f'{file_path}::Mongoose',
                name='Mongoose',
                client_type='Mongoose',
                database_engine=DatabaseEngine.MONGODB,
                provenance=EvidenceStatus.INFERRED,
                evidence=[EvidenceRef(source_type='ast_mongoose_connection', location=f'{file_path}:1')],
                language='typescript',
                file_path=file_path,
            ))
        
        return clients

    def _detect_queries(self, source: str, lines: List[str], file_path: str) -> List[OrmQueryEvidence]:
        """Detect ORM queries."""
        queries = []
        
        import re
        # Prisma queries: prisma.model.findUnique, prisma.model.findMany, etc.
        prisma_query_pattern = re.compile(r'prisma\.(\w+)\.(findUnique|findFirst|findMany|create|update|delete|upsert|count|aggregate|groupBy)\s*\(')
        for match in prisma_query_pattern.finditer(source):
            model_name = match.group(1)
            operation = match.group(2)
            queries.append(OrmQueryEvidence(
                symbol_id=f'{file_path}::PrismaQuery_{model_name}_{operation}',
                operation_type=operation,
                entity_name=model_name,
                method_name=operation,
                provenance=EvidenceStatus.VERIFIED,
                evidence=[EvidenceRef(source_type='ast_prisma_query', location=f'{file_path}:{source[:match.start()].count(chr(10)) + 1}')],
                language='typescript',
                file_path=file_path,
            ))
        
        # TypeORM queries: repository.find, repository.findOne, etc.
        typeorm_query_pattern = re.compile(r"(repository|manager|connection)\.(\w+)\s*\([^)]*\.(?:find|findOne|findBy|create|save|update|delete|remove)")
        # Simplified
        for i, line in enumerate(lines):
            if 'repository' in line.lower() and any(m in line for m in ['.find', '.findOne', '.findBy', '.create', '.save', '.update', '.delete', '.remove']):
                queries.append(OrmQueryEvidence(
                    symbol_id=f'{file_path}::TypeORMQuery_{i}',
                    operation_type='query',
                    method_name='repository_query',
                    provenance=EvidenceStatus.INFERRED,
                    evidence=[EvidenceRef(source_type='ast_typeorm_query', location=f'{file_path}:{i + 1}')],
                    language='typescript',
                    file_path=file_path,
                ))
        
        return queries

    def _extract_nextjs_app_route_path(self, rel_path: str) -> str | None:
        """Extract Next.js App Router route path from file path.
        
        e.g., app/api/users/route.ts -> /api/users
              app/api/users/[id]/route.ts -> /api/users/:id
        """
        if "/app/api/" not in rel_path and "app/api/" not in rel_path:
            return None
        if not rel_path.endswith("/route.ts") and not rel_path.endswith("/route.tsx"):
            return None
        
        # Extract path between /app/api/ or app/api/ and /route.ts
        prefix = "/app/api/" if "/app/api/" in rel_path else "app/api/"
        suffix = "/route.ts"
        if rel_path.endswith("/route.tsx"):
            suffix = "/route.tsx"
        
        start = rel_path.find(prefix)
        if start == -1:
            return None
        start += len(prefix)
        end = rel_path.rfind(suffix)
        if end == -1:
            return None
        
        path = rel_path[start:end]
        # Convert [param] to :param
        import re
        path = re.sub(r'\[([^\]]+)\]', r':\1', path)
        return "/" + path if path else "/"

    def _extract_nextjs_pages_route_path(self, rel_path: str) -> str | None:
        """Extract Next.js Pages Router route path from file path.
        
        e.g., pages/api/users.ts -> /api/users
              pages/api/users/[id].ts -> /api/users/:id
        """
        if "/pages/api/" not in rel_path and "pages/api/" not in rel_path:
            return None
        if not rel_path.endswith(".ts") and not rel_path.endswith(".js") and not rel_path.endswith(".tsx") and not rel_path.endswith(".jsx"):
            return None
        
        prefix = "/pages/api/" if "/pages/api/" in rel_path else "pages/api/"
        start = rel_path.find(prefix)
        if start == -1:
            return None
        start += len(prefix)
        
        # Remove extension
        path = rel_path[start:]
        if path.endswith(".ts") or path.endswith(".js"):
            path = path[:-3]
        elif path.endswith(".tsx") or path.endswith(".jsx"):
            path = path[:-4]
        
        # Remove index file
        if path.endswith("/index"):
            path = path[:-6]
        
        # Convert [param] to :param
        import re
        path = re.sub(r'\[([^\]]+)\]', r':\1', path)
        return "/" + path if path else "/"

    def _line_number_from_index(self, source: str, index: int) -> int:
        return source.count("\n", 0, index) + 1

    def _process_decorator(self, node, get_text, get_snippet, dependencies,
                           nestjs_imports, nestjs_controller_paths,
                           current_class, source_bytes, source_lines,
                           pending_controller_path):
        """Process decorator nodes for NestJS route detection."""
        # Decorator structure: decorator -> call_expression -> identifier (decorator name) + arguments
        call_expr = None
        for child in node.children:
            if child.type == "call_expression":
                call_expr = child
                break
        
        if not call_expr:
            return
        
        # Get decorator name (e.g., Controller, Get, Post, etc.)
        decorator_name = None
        for child in call_expr.children:
            if child.type == "identifier":
                decorator_name = get_text(child)
                break
        
        if not decorator_name:
            return
        
        # Extract arguments (path string)
        decorator_args = []
        args_node = call_expr.child_by_field_name("arguments")
        if args_node:
            for arg in args_node.children:
                if arg.type == "string":
                    arg_text = source_bytes[arg.start_byte:arg.end_byte].decode("utf-8").strip('"\'')
                    decorator_args.append(arg_text)
        
        # Handle @Controller decorator - class level
        if decorator_name == "Controller":
            controller_path = decorator_args[0] if decorator_args else "/"
            # Store the path to be associated with the next class_declaration
            pending_controller_path[0] = controller_path
            return
        
        # HTTP method decorators - method level
        # Only process if we have NestJS framework evidence
        nestjs_http_methods = {"Get", "Post", "Put", "Patch", "Delete", "Options", "Head", "All"}
        if decorator_name not in nestjs_http_methods:
            return
        
        # Require NestJS framework evidence
        has_nestjs_evidence = (
            "@nestjs/common" in nestjs_imports or
            "@nestjs/core" in nestjs_imports or
            "Controller" in nestjs_imports or
            decorator_name in nestjs_imports
        )
        
        if not has_nestjs_evidence:
            return
        
        # Find the method this decorator belongs to
        # The decorator is a sibling of the method_definition in the class_body
        method_name = None
        method_node = None
        parent = node.parent
        if parent and parent.type == "class_body":
            # Look at next sibling for method_definition
            found_decorator = False
            for sibling in parent.children:
                if sibling == node:
                    found_decorator = True
                    continue
                if found_decorator and sibling.type == "method_definition":
                    method_node = sibling
                    break
        
        if not method_node:
            return
        
        # Get method name
        for child in method_node.children:
            if child.type == "property_identifier":
                method_name = get_text(child)
                break
        
        if not method_name:
            return
        
        # Combine class-level path with method-level path
        class_path = nestjs_controller_paths.get(current_class, "")
        method_path = decorator_args[0] if decorator_args else "/"
        
        # Normalize paths
        class_path = class_path.strip("/")
        method_path = method_path.strip("/")
        
        if class_path and method_path:
            full_path = f"/{class_path}/{method_path}"
        elif class_path:
            full_path = f"/{class_path}"
        elif method_path:
            full_path = f"/{method_path}"
        else:
            full_path = "/"
        
        # Convert [param] to :param
        import re
        full_path = re.sub(r'\[([^\]]+)\]', r':\1', full_path)
        
        http_method = decorator_name.upper()
        source_symbol = f"{http_method} {full_path}"
        target_symbol = f"{current_class}.{method_name}" if current_class else method_name
        target_qualified = f"NestJS: {http_method} {full_path} -> {target_symbol}"
        
        dependencies.append({
            "edge_type": "HANDLES",
            "source_symbol": source_symbol,
            "target_symbol": target_symbol,
            "target_qualified": target_qualified,
            "target_ref": method_name,
            "receiver": current_class,
            "source_line": node.start_point[0] + 1,
            "source_column": node.start_point[1],
            "status": "STATIC_VERIFIED",
            "basis": "AST_NESTJS_CONTROLLER_ROUTE",
            "source_context": get_snippet(node.start_point[0] + 1, node.end_point[0] + 1),
        })


# Keep the regex-based parser as fallback
import re
from pathlib import Path as _Path

IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:.+?\s+from\s+)?['"]([^'"]+)['"]\s*;?""",
    re.MULTILINE,
)

REQUIRE_RE = re.compile(
    r"""require\(\s*['"]([^'"]+)['"]\s*\)"""
)

CLASS_RE = re.compile(
    r"""^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)""",
    re.MULTILINE,
)

FUNCTION_RE = re.compile(
    r"""^\s*(?:export\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(""",
    re.MULTILINE,
)

ARROW_FUNCTION_RE = re.compile(
    r"""^\s*(?:export\s+)?const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>""",
    re.MULTILINE,
)

# Named import extraction: import { Foo, Bar } from './module'
NAMED_IMPORT_RE = re.compile(
    r"""import\s+\{([^}]+)\}\s+from\s+['"]([^'"]+)['"]""",
    re.MULTILINE,
)

# Default import: import Foo from './module'
DEFAULT_IMPORT_RE = re.compile(
    r"""import\s+([A-Za-z_][A-Za-z0-9_]*)\s+from\s+['"]([^'"]+)['"]""",
    re.MULTILINE,
)


class JavaScriptParser:
    """Regex-based JavaScript/TypeScript parser (fallback)."""
    language = "JavaScript/TypeScript"
    SUPPORTED_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}

    def supports(self, file_path: _Path) -> bool:
        return file_path.suffix.lower() in self.SUPPORTED_EXTENSIONS

    def parse(self, file_path: _Path) -> dict:
        try:
            source = file_path.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            return {
                "symbols": [],
                "dependencies": [],
                "error": f"Failed to read file: {exc}",
            }

        # Try tree-sitter first
        try:
            ts_parser = JSTSParser()
            return ts_parser.parse(file_path)
        except Exception as ts_err:
            # Fall back to regex if tree-sitter fails
            pass

        # Regex fallback
        symbols = []
        dependencies = []
        imported_names: set[str] = set()
        import_targets: list[str] = []

        for match in IMPORT_RE.finditer(source):
            target = match.group(1)
            dependencies.append({
                "edge_type": "import",
                "source_ref": None,
                "target_ref": target,
            })
            import_targets.append(target)

        for match in REQUIRE_RE.finditer(source):
            target = match.group(1)
            dependencies.append({
                "edge_type": "require",
                "source_ref": None,
                "target_ref": target,
            })
            import_targets.append(target)

        for match in NAMED_IMPORT_RE.finditer(source):
            names_str = match.group(1)
            for name in re.split(r"[,\s]+", names_str):
                name = name.strip()
                if name and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                    imported_names.add(name)

        for match in DEFAULT_IMPORT_RE.finditer(source):
            imported_names.add(match.group(1))

        for match in CLASS_RE.finditer(source):
            name = match.group(1)
            line_no = self._line_number_from_index(source, match.start())
            symbols.append({
                "name": name,
                "symbol_type": "class",
                "signature": f"class {name}",
                "start_line": line_no,
                "end_line": line_no,
            })

        for match in FUNCTION_RE.finditer(source):
            name = match.group(1)
            line_no = self._line_number_from_index(source, match.start())
            symbols.append({
                "name": name,
                "symbol_type": "function",
                "signature": f"function {name}(...)",
                "start_line": line_no,
                "end_line": line_no,
            })

        for match in ARROW_FUNCTION_RE.finditer(source):
            name = match.group(1)
            line_no = self._line_number_from_index(source, match.start())
            symbols.append({
                "name": name,
                "symbol_type": "arrow_function",
                "signature": f"const {name} = (...) =>",
                "start_line": line_no,
                "end_line": line_no,
            })

        EXPORT_RE = re.compile(r"export\s+(?:const|let|var|function|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
        for match in EXPORT_RE.finditer(source):
            dependencies.append({
                "edge_type": "export",
                "source_ref": match.group(1),
                "target_ref": match.group(1),
            })

        all_trackable_names = set(imported_names)
        for sym in symbols:
            if sym["name"] and sym["name"][0].isupper():
                all_trackable_names.add(sym["name"])

        if all_trackable_names:
            names_to_track = list(all_trackable_names)[:80]
            call_pattern = re.compile(
                r"\b(" + "|".join(re.escape(n) for n in names_to_track) + r")\s*\("
            )
            seen_calls = set()
            for match in call_pattern.finditer(source):
                name = match.group(1)
                if name not in seen_calls:
                    seen_calls.add(name)
                    is_imported = name in imported_names
                    dependencies.append({
                        "edge_type": "call",
                        "source_ref": None,
                        "target_ref": name,
                        "graph_layer": "runtime",
                    })

        unique_targets = list(dict.fromkeys(import_targets))

        return {
            "symbols": symbols,
            "dependencies": dependencies,
            "imports_list": "\n".join(unique_targets[:200]),
            "error": None,
        }


# For backward compatibility, export the tree-sitter parser as the default
JavaScriptParser = JavaScriptTreeSitterParser