def _extract_generated_value(self, annotation_node) -> dict | None:
        """Extract generation strategy from @GeneratedValue."""
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        name = None
                        value = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("identifier", "field_access"):
                                if name == "strategy":
                                    value = pair_child.text.decode("utf-8")
                                    if "GenerationType." in value:
                                        return {"strategy": value.split(".")[-1]}
        return None

    def _combine_paths(self, class_path: str, method_path: str) -> str:
        """Combine class-level and method-level paths."""
        if not class_path:
            class_path = ""
        if not method_path:
            method_path = ""
        
        class_path = class_path.strip("/")
        method_path = method_path.strip("/")
        
        if class_path and method_path:
            return f"/{class_path}/{method_path}"
        elif class_path:
            return f"/{class_path}"
        elif method_path:
            return f"/{method_path}"
        return "/"

    def _extract_method_info(self, node, source_bytes, source_lines, class_line_ranges):
        """Extract method info from method_declaration node."""
        method_name = self._get_method_name(node)
        if not method_name or method_name[0].isupper():
            return None
        if method_name in ("if", "for", "while", "switch", "catch", "try"):
            return None
        
        start_line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1
        
        # Find containing class
        containing_class = None
        for class_name, (cls_start, cls_end) in class_line_ranges.items():
            if cls_start <= node.start_point[0] + 1 <= cls_end:
                containing_class = class_name
                break
        
        qualified_name = f"{containing_class}.{method_name}" if containing_class else method_name
        return (method_name, start_line, end_line, "", containing_class, qualified_name)

    def _process_spring_annotation(self, node, current_class, current_function, dependencies, spring_request_mappings):
        """Process Spring MVC annotations for HANDLES edges using AST."""
        if node.type not in ("annotation", "marker_annotation"):
            return
        
        annotation_name = self._get_annotation_name(node)
        if not annotation_name:
            return
        
        # Method-level Spring annotations
        spring_http_annotations = {
            "GetMapping": "GET",
            "PostMapping": "POST", 
            "PutMapping": "PUT",
            "DeleteMapping": "DELETE",
            "PatchMapping": "PATCH",
            "RequestMapping": None  # HTTP method determined by method attribute
        }
        
        if annotation_name not in spring_http_annotations:
            return
        
        # Find the method this annotation belongs to
        parent = node.parent
        while parent and parent.type != "method_declaration":
            parent = parent.parent
        
        if not parent:
            return
        
        method_name = None
        for child in parent.children:
            if child.type == "identifier":
                method_name = child.text.decode("utf-8")
                break
        
        if not method_name:
            return
        
        # Get class-level path from tracked mappings
        class_path = spring_request_mappings.get(current_class, "") if current_class else ""
        
        # Extract method-level path and HTTP method from annotation
        method_path, http_methods = self._extract_spring_method_mapping(node, spring_http_annotations.get(annotation_name))
        
        # If no HTTP method found from annotation (e.g., RequestMapping without method), default to GET
        if not http_methods:
            http_methods = ["GET"]
        
        # Create HANDLES edge for each HTTP method
        for http_method in http_methods:
            full_path = self._combine_paths(class_path, method_path)
            
            source_symbol = f"{http_method} {full_path}"
            handler_qualified = f"{current_class}.{method_name}" if current_class else method_name
            
            dependencies.append({
                "edge_type": "HANDLES",
                "source_symbol": source_symbol,
                "target_symbol": method_name,
                "target_qualified": f"{current_class}.{method_name}" if current_class else method_name,
                "target_ref": method_name,
                "receiver": None,
                "source_line": node.start_point[0] + 1,
                "source_column": node.start_point[1],
                "line_start": node.start_point[0] + 1,
                "line_end": node.end_point[0] + 1,
                "status": "STATIC_VERIFIED",
                "basis": "AST_SPRING_ROUTE",
                "source_context": f"@{annotation_name} annotation on {method_name}",
            })

    def _extract_spring_method_mapping(self, annotation_node, default_method):
        """Extract path and HTTP methods from Spring method annotation using AST."""
        method_path = ""
        http_methods = []
        
        if default_method:
            # @GetMapping, @PostMapping, etc. - single HTTP method
            http_methods = [default_method]
        else:
            # @RequestMapping - need to extract method attribute
            pass  # Will be handled below
        
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        name = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type == "string_literal" and name == "value":
                                method_path = pair_child.text.decode("utf-8").strip("'").strip('"')
                            elif pair_child.type == "array_initializer" and name == "value":
                                # Handle array of paths: value={"/path1", "/path2"}
                                for array_child in pair_child.children:
                                    if array_child.type in ("string_literal", "character_literal"):
                                        method_path = array_child.text.decode("utf-8").strip("'").strip('"')
                                        break  # Use first path
                            elif pair_child.type == "identifier" and name == "method":
                                # Handle method=RequestMethod.GET or method={RequestMethod.GET, RequestMethod.POST}
                                # The value is a qualified name like RequestMethod.GET
                                pass  # Would need more complex parsing
                            elif pair_child.type == "field_access" and name == "method":
                                # Handle RequestMethod.GET
                                method_field = pair_child.text.decode("utf-8")
                                if "RequestMethod." in method_field:
                                    method_enum = method_field.split(".")[-1]
                                    http_methods.append(method_enum.upper())
                            elif pair_child.type == "array_initializer" and name == "method":
                                # Handle method={RequestMethod.GET, RequestMethod.POST}
                                for array_child in pair_child.children:
                                    if array_child.type == "field_access":
                                        method_field = array_child.text.decode("utf-8")
                                        if "RequestMethod." in method_field:
                                            method_enum = method_field.split(".")[-1]
                                            http_methods.append(method_enum.upper())
                    elif arg_child.type in ("string_literal", "character_literal"):
                        # Bare string value
                        method_path = arg_child.text.decode("utf-8").strip("'").strip('"')
        
        # If no HTTP method specified for RequestMapping, default to GET
        if not http_methods:
            http_methods = ["GET"]
        
        return method_path, http_methods

    def _process_jpa_query_annotation(self, node, current_class, method_name, dependencies):
        """Process JPA @Query annotation on method."""
        query_text = None
        native_query = False
        
        # Extract query from @Query annotation
        for child in node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        name = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("string_literal", "character_literal") and name == "value":
                                query_text = pair_child.text.decode("utf-8").strip('"').strip("'").strip("'").strip('"')
                                query_text = query_text
                            elif pair_child.type in ("string_literal", "character_literal") and name == "nativeQuery":
                                native_query = pair_child.text.decode("utf-8").strip("'").strip('"').lower() == "true"
        
        if query_text:
            # Create ORM_QUERY edge for JPA query
            dependencies.append({
                "edge_type": "ORM_QUERY",
                "source_symbol": f"{current_class}.{method_name}" if current_class else method_name,
                "target_symbol": "query",
                "target_qualified": f"{current_class}.{method_name}" if current_class else method_name,
                "target_ref": "query",
                "receiver": None,
                "source_line": node.start_point[0] + 1,
                "source_column": node.start_point[1],
                "line_start": node.start_point[0] + 1,
                "line_end": node.end_point[0] + 1,
                "status": "STATIC_VERIFIED",
                "basis": "AST_JPA_QUERY",
                "source_context": f"@Query annotation on {method_name}: {query_text[:100]}",
            })
            
            if native_query:
                # Also mark as raw SQL
                dependencies.append({
                    "edge_type": "RAW_SQL_EXECUTION",
                    "source_symbol": f"{current_class}.{method_name}" if current_class else method_name,
                    "target_symbol": "native_query",
                    "target_qualified": "native_query",
                    "target_ref": "native_query",
                    "receiver": None,
                    "source_line": node.start_point[0] + 1,
                    "source_column": node.start_point[1],
                    "line_start": node.start_point[0] + 1,
                    "line_end": node.end_point[0] + 1,
                    "status": "STATIC_VERIFIED",
                    "basis": "AST_RAW_SQL_EXECUTION",
                    "source_context": f"@Query(nativeQuery=true) on {method_name}: {query_text[:100]}",
                })

    def _check_jpa_repository_annotation(self, node, current_class, method_name, dependencies):
        """Check for JPA repository interface annotations on method."""
        # This method could be extended to detect repository-specific annotations
        # like @Modifying, @Transactional, @Lock, @QueryHints, etc.
        pass

    def _process_jaxrs_annotation(self, node, current_class, current_function, dependencies):
        """Process JAX-RS annotations for HANDLES edges."""
        if node.type not in ("annotation", "marker_annotation"):
            return
        
        annotation_name = self._get_annotation_name(node)
        if not annotation_name:
            return
        
        # JAX-RS class-level @Path
        if annotation_name == "Path":
            path = self._extract_jaxrs_path(node)
            if path and current_class:
                # Store class-level path for JAX-RS
                if not hasattr(self, '_jaxrs_class_paths'):
                    self._jaxrs_class_paths = {}
                self._jaxrs_class_paths[current_class] = path
            return
        
        # JAX-RS HTTP method annotations
        jaxrs_http_methods = {
            "GET": "GET", "POST": "POST", "PUT": "PUT",
            "DELETE": "DELETE", "PATCH": "PATCH", "HEAD": "HEAD", "OPTIONS": "OPTIONS"
        }
        
        if annotation_name not in jaxrs_http_methods:
            return
        
        # Find the method this annotation belongs to
        parent = node.parent
        while parent and parent.type != "method_declaration":
            parent = parent.parent
        
        if not parent:
            return
        
        method_name = None
        for child in parent.children:
            if child.type == "identifier":
                method_name = child.text.decode("utf-8")
                break
        
        if not method_name:
            return
        
        # Get class-level path
        class_path = ""
        if hasattr(self, '_jaxrs_class_paths') and current_class:
            class_path = self._jaxrs_class_paths.get(current_class, "")
        
        # Extract method-level path from @Path on method (if any)
        # For now, use empty method path - could be enhanced to check for @Path on method
        method_path = ""
        
        full_path = self._combine_paths(class_path, method_path)
        http_method = jaxrs_http_methods[annotation_name]
        
        source_symbol = f"{http_method} {full_path}"
        handler_qualified = f"{current_class}.{method_name}" if current_class else method_name
        
        dependencies.append({
            "edge_type": "HANDLES",
            "source_symbol": source_symbol,
            "target_symbol": method_name,
            "target_qualified": f"{current_class}.{method_name}" if current_class else method_name,
            "target_ref": method_name,
            "receiver": None,
            "source_line": node.start_point[0] + 1,
            "source_column": node.start_point[1],
            "line_start": node.start_point[0] + 1,
            "line_end": node.end_point[0] + 1,
            "status": "STATIC_VERIFIED",
            "basis": "AST_JAXRS_ROUTE",
            "source_context": f"@{annotation_name} annotation on {method_name}",
        })

    def _extract_jaxrs_path(self, annotation_node) -> str:
        """Extract path from JAX-RS @Path annotation."""
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "string_literal":
                        return arg_child.text.decode("utf-8").strip("'").strip('"')
        return ""

    def _combine_paths(self, class_path: str, method_path: str) -> str:
        """Combine class-level and method-level paths."""
        if not class_path:
            class_path = ""
        if not method_path:
            method_path = ""
        
        class_path = class_path.strip("/")
        method_path = method_path.strip("/")
        
        if class_path and method_path:
            return f"/{class_path}/{method_path}"
        elif class_path:
            return f"/{class_path}"
        elif method_path:
            return f"/{method_path}"
        return "/"

    def _process_constructs(self, node, current_class, current_function, dependencies, local_class_names):
        """Process constructor instantiation for CONSTRUCTS edges."""
        # Find the class being constructed
        type_node = node.child_by_field_name("type")
        if not type_node:
            return
        
        class_name = type_node.text.decode("utf-8")
        if class_name in _JVM_STDLIB_CLASSES:
            return
        
        source_symbol = "unknown"  # Simplified
        
        line_no = node.start_point[0] + 1
        
        dependencies.append({
            "edge_type": "CONSTRUCTS",
            "source_symbol": "unknown",
            "target_symbol": class_name,
            "target_qualified": class_name if class_name in local_class_names else None,
            "target_ref": class_name,
            "receiver": None,
            "source_line": node.start_point[0] + 1,
            "source_column": 0,
            "status": "STATIC_VERIFIED" if class_name in local_class_names else "STATIC_INFERRED",
            "basis": "AST_NEW_EXPRESSION",
            "source_context": f"new {class_name}()",
        })