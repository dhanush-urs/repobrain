def _find_nodes_by_type(self, node, node_type: str) -> list:
        """Find all nodes of a given type in the subtree."""
        result = []
        if node.type == node_type:
            result.append(node)
        for child in node.children:
            result.extend(self._find_nodes_by_type(child, node_type))
        return result

    def _get_class_name(self, node) -> str | None:
        """Extract class name from class_declaration node."""
        for child in node.children:
            if child.type == "identifier":
                return child.text.decode("utf-8")
        return None

    def _get_method_name(self, node) -> str | None:
        """Extract method name from method_declaration node."""
        for child in node.children:
            if child.type == "identifier":
                return child.text.decode("utf-8")
        return None

    def _estimate_block_end(self, node, source_lines) -> int:
        """Estimate the end line of a class/block by finding matching brace."""
        return node.end_point[0] + 1

    def _check_spring_annotations(self, node, class_name, spring_controller_classes, spring_request_mappings):
        """Check for Spring annotations on class."""
        # Only look at annotations in the class modifiers, not in method bodies
        for child in node.children:
            if child.type == "modifiers":
                for modifier_child in child.children:
                    if modifier_child.type in ("annotation", "marker_annotation"):
                        self._process_spring_class_annotation(modifier_child, class_name, spring_controller_classes, spring_request_mappings)

    def _process_spring_class_annotation(self, annotation_node, class_name, spring_controller_classes, spring_request_mappings):
        """Process Spring annotation on class using AST."""
        # Check for marker annotations (@RestController, @Controller)
        if annotation_node.type == "marker_annotation":
            annotation_name = self._get_annotation_name(annotation_node)
            if annotation_name in ("RestController", "Controller"):
                spring_controller_classes.add(class_name)
            return

        # Check for regular annotations (@RequestMapping, etc.)
        if annotation_node.type == "annotation":
            annotation_name = self._get_annotation_name(annotation_node)
            if annotation_name in ("RestController", "Controller"):
                spring_controller_classes.add(class_name)
            elif annotation_name == "RequestMapping":
                # Extract path from annotation arguments using AST
                paths = self._extract_request_mapping_paths(annotation_node)
                if paths:
                    # Use first path for class-level mapping
                    spring_request_mappings[class_name] = paths[0]

            # Also check for JPA entity annotations
            self._check_jpa_entity_annotations(annotation_node, class_name)

    def _check_jpa_entity_annotations(self, annotation_node, class_name):
        """Check for JPA entity annotations on class."""
        annotation_name = self._get_annotation_name(annotation_node)
        if not annotation_name:
            return

        # Track JPA entity annotations for ORM model detection
        jpa_entity_annotations = {
            "Entity", "Table", "Id", "GeneratedValue", "Column",
            "OneToOne", "OneToMany", "ManyToOne", "ManyToMany", "OneToOne",
            "JoinColumn", "JoinTable", "Embedded", "Embeddable", "MappedSuperclass",
            "Id", "GeneratedValue", "Column", "Transient", "Lob", "Temporal",
            "Enumerated", "Version", "Basic", "ElementCollection", "CollectionTable",
            "MapKey", "OrderBy", "OrderColumn", "MapKey", "MapKeyColumn",
            "MapKeyJoinColumn", "MapKeyClass", "MapKeyEnumerated", "MapKeyTemporal",
            "AttributeOverride", "AttributeOverrides", "AssociationOverride",
            "AssociationOverrides", "DiscriminatorColumn", "DiscriminatorValue",
            "Inheritance", "SecondaryTable", "SecondaryTables", "SequenceGenerator",
            "TableGenerator", "NamedQuery", "NamedQueries", "NamedNativeQuery",
            "NamedNativeQueries", "SqlResultSetMapping", "SqlResultSetMappings",
            "EntityListeners", "ExcludeDefaultListeners", "ExcludeSuperclassListeners"
        }

        if annotation_name in jpa_entity_annotations:
            if not hasattr(self, '_jpa_entities'):
                self._jpa_entities = {}
            if class_name not in self._jpa_entities:
                self._jpa_entities[class_name] = {
                    "annotations": [],
                    "table_name": None,
                    "columns": [],
                    "relationships": [],
                    "primary_keys": [],
                    "indexes": []
                }
            self._jpa_entities[class_name]["annotations"].append(annotation_name)

            # Extract table name from @Table
            if annotation_name == "Table":
                table_name = self._extract_table_name(annotation_node)
                if table_name:
                    self._jpa_entities[class_name]["table_name"] = table_name

            # Extract column info from @Column
            elif annotation_name == "Column":
                column_info = self._extract_column_info(annotation_node)
                if column_info:
                    self._jpa_entities[class_name]["columns"].append(column_info)

            # Extract relationship info
            elif annotation_name in ("OneToOne", "OneToMany", "ManyToOne", "ManyToMany"):
                rel_info = self._extract_relationship_info(annotation_node, annotation_name)
                if rel_info:
                    self._jpa_entities[class_name]["relationships"].append(rel_info)

            # Extract primary key info
            elif annotation_name == "Id":
                self._jpa_entities[class_name]["primary_keys"].append("id")
            elif annotation_name == "GeneratedValue":
                gen_info = self._extract_generated_value(annotation_node)
                if gen_info:
                    self._jpa_entities[class_name]["generated_value"] = gen_info

            # Extract @Table info
            elif annotation_name == "Table":
                table_name = self._extract_table_name(annotation_node)
                if table_name:
                    self._jpa_entities[class_name]["table_name"] = table_name

    def _get_annotation_name(self, annotation_node) -> str | None:
        """Extract annotation name from annotation node."""
        for child in annotation_node.children:
            if child.type == "identifier":
                return child.text.decode("utf-8")
        return None

    def _extract_request_mapping_paths(self, annotation_node) -> list[str]:
        """Extract paths from @RequestMapping annotation using AST."""
        paths = []

        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        # Handle value="..." or method=...
                        name = None
                        value = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("string_literal", "character_literal"):
                                value = pair_child.text.decode("utf-8").strip('"').strip("'").strip("'").strip('"')
                            elif pair_child.type == "array_initializer":
                                # Handle array of strings: value={"/users", "/accounts"}
                                for array_child in pair_child.children:
                                    if array_child.type in ("string_literal", "character_literal"):
                                        val = array_child.text.decode("utf-8").strip('"').strip("'").strip("'").strip('"')
                                        if val:
                                            paths.append(val)
                        if name == "value" and value:
                            paths.append(value)
                    elif arg_child.type in ("string_literal", "character_literal"):
                        # Bare string value: @RequestMapping("/users")
                        paths.append(arg_child.text.decode("utf-8").strip('"').strip("'").strip("'").strip('"'))

        return paths

    def _extract_table_name(self, annotation_node) -> str | None:
        """Extract table name from @Table annotation."""
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        # Handle value="..." or method=...
                        name = None
                        value = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("string_literal", "character_literal"):
                                value = pair_child.text.decode("utf-8").strip('"').strip("'").strip("'").strip('"')
                            elif pair_child.type == "array_initializer":
                                # Handle array of strings: value={"/users", "/accounts"}
                                for array_child in pair_child.children:
                                    if array_child.type in ("string_literal", "character_literal"):
                                        val = array_child.text.decode("utf-8").strip('"').strip("'").strip("'").strip('"')
                                        if val:
                                            paths.append(val)
                        if name == "value" and value:
                            paths.append(value)
                    elif arg_child.type in ("string_literal", "character_literal"):
                        # Bare string value: @Table("users")
                        return arg_child.text.decode("utf-8").strip('"').strip("'").strip("'").strip('"')
        return None