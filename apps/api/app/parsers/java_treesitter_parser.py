"""
Tree-sitter based Java parser with Spring MVC / JAX-RS HANDLES detection.
Supports .java files.
"""
from pathlib import Path
from typing import Any, Optional, List
from datetime import datetime

from tree_sitter import Language, Parser, Node
import tree_sitter_java as tsjava

from app.parsers.treesitter_base import TreeSitterParser, get_node_text, get_line_number, get_column, get_snippet
from app.schemas.orm_database import (
    OrmFramework, OrmRelationshipType, DatabaseEngine,
    OrmModelEvidence, RepositoryEvidence, DatabaseClientEvidence,
    OrmQueryEvidence, RawSqlEvidence, DatabaseEngineEvidence,
    OrmColumnEvidence, OrmRelationshipEvidence, OrmEvidence
)
from app.schemas.repository_brain import EvidenceStatus, EvidenceRef


# Initialize Tree-sitter language
JAVA_LANGUAGE = Language(tsjava.language())


class JavaTreeSitterParser(TreeSitterParser):
    """Tree-sitter based Java parser with Spring MVC / JAX-RS route detection."""
    
    language = "Java"
    LANGUAGE_NAME = "java"
    SUPPORTED_EXTENSIONS = {".java"}

    def __init__(self):
        self.language = "Java"
        self.TS_LANGUAGE = JAVA_LANGUAGE

    def supports(self, file_path: Path) -> bool:
        return file_path.suffix.lower() == ".java"

    def _get_parser(self) -> Parser:
        return Parser(self.TS_LANGUAGE)

    def _extract_symbols(self, root_node, source: str, source_lines: list[str], source_bytes: bytes) -> list[dict]:
        """Extract symbols from the AST - implemented in parse() method."""
        return []

    def _extract_dependencies(self, root_node, source: str, source_lines: list[str], source_bytes: bytes) -> list[dict]:
        """Extract dependencies from the AST - implemented in parse() method."""
        return []

    def parse(self, file_path: Path, rel_path: str = None) -> dict:
        """Parse a Java file and extract symbols and dependencies using Tree-sitter."""
        try:
            source = file_path.read_text(encoding="utf-8", errors="ignore")
            source_bytes = source.encode("utf-8")
        except Exception as exc:
            return {
                "symbols": [],
                "dependencies": [],
                "error": f"Failed to read file: {exc}",
            }

        parser = self._get_parser()
        tree = parser.parse(source_bytes)

        source_lines = source.splitlines()
        source_bytes_arr = source_bytes

        symbols = []
        dependencies = []
        import_targets = []

        # Track context for symbol resolution
        imported_simple_names: set[str] = set()
        import_aliases: dict[str, str] = {}  # alias -> full import
        local_class_names: set[str] = set()
        local_method_names: set[str] = set()
        local_field_names: set[str] = set()
        current_class: str | None = None
        class_stack: list[str | None] = []
        method_infos: list[tuple[str, int, int, str]] = []  # (name, start_line, end_line, signature)
        class_line_ranges: dict[str, tuple[int, int]] = {}  # class_name -> (start_line, end_line)
        spring_controller_classes: set[str] = set()
        spring_request_mappings: dict[str, str] = {}  # class_name -> class_level_path

        # First pass: find all classes and their line ranges
        class_nodes = self._find_nodes_by_type(tree.root_node, "class_declaration")
        for class_node in class_nodes:
            class_name = self._get_class_name(class_node)
            if class_name:
                start_line = class_node.start_point[0] + 1
                # Estimate end line by finding matching brace
                end_line = self._estimate_block_end(class_node, source.splitlines())
                class_line_ranges[class_name] = (start_line, end_line)
                local_class_names.add(class_name)
                
                # Check for Spring annotations
                self._check_spring_annotations(class_node, class_name, spring_controller_classes, spring_request_mappings)

        # Find all methods with their line numbers
        method_nodes = self._find_nodes_by_type(tree.root_node, "method_declaration")
        for method_node in method_nodes:
            method_info = self._extract_method_info(method_node, source_bytes, source.splitlines(), class_line_ranges)
            if method_info:
                method_infos.append(method_info)

        # Second pass: walk the tree to extract symbols and dependencies
        current_class: str | None = None
        current_function: str | None = None
        class_stack: list[str | None] = []
        function_stack: list[str | None] = []
        export_names: set[str] = set()
        class_fields: dict[str, set[str]] = {}
        local_symbols: dict[str, str] = {}  # simple_name -> qualified_name
        imported_names: set[str] = set()
        import_aliases: dict[str, str] = {}
        local_function_names: set[str] = set()
        local_class_names: set[str] = set()
        local_field_names: dict[str, set[str]] = {}
        local_symbols: dict[str, str] = {}
        export_names: set[str] = set()
        class_fields: dict[str, set[str]] = {}
        
        symbols = []
        dependencies = []
        import_targets = []

        def walk(node):
            nonlocal current_class, current_function, dependencies, symbols, import_targets
            
            # Track class/interface context
            if node.type in ("class_declaration", "interface_declaration"):
                type_name = self._get_class_name(node)
                if type_name:
                    class_stack.append(current_class)
                    current_class = type_name
                    local_class_names.add(type_name)
                    
                    symbol_type = "interface" if node.type == "interface_declaration" else "class"
                    
                    # Add class/interface symbol
                    symbols.append({
                        "name": type_name,
                        "qualified_name": type_name,
                        "symbol_type": symbol_type,
                        "signature": f"{symbol_type} {type_name}",
                        "start_line": node.start_point[0] + 1,
                        "end_line": node.end_point[0] + 1,
                    })

                    def _type_ident_name(tn):
                        if tn.type == "type_identifier":
                            return tn.text.decode("utf-8")
                        if tn.type == "generic_type":
                            for gc in tn.children:
                                if gc.type == "type_identifier":
                                    return gc.text.decode("utf-8")
                        if tn.type == "scoped_type_identifier":
                            return tn.text.decode("utf-8").split(".")[-1]
                        return None

                    for child in node.children:
                        if child.type == "superclass":
                            for sc in child.children:
                                base_name = _type_ident_name(sc)
                                if base_name and base_name != "Object":
                                    dependencies.append({
                                        "edge_type": "INHERITS",
                                        "source_symbol": type_name,
                                        "target_ref": base_name,
                                        "status": "STATIC_VERIFIED" if base_name in local_class_names or base_name in imported_names else "STATIC_INFERRED",
                                        "basis": "AST_INHERITANCE",
                                        "source_line": node.start_point[0] + 1,
                                        "line_start": node.start_point[0] + 1,
                                        "graph_layer": "runtime",
                                    })
                        elif child.type in ("super_interfaces", "extends_interfaces"):
                            edge_t = "IMPLEMENTS" if child.type == "super_interfaces" else "INHERITS"
                            for sc in child.children:
                                if sc.type == "type_list":
                                    for ti in sc.children:
                                        t_name = _type_ident_name(ti)
                                        if t_name:
                                            dependencies.append({
                                                "edge_type": edge_t,
                                                "source_symbol": type_name,
                                                "target_ref": t_name,
                                                "status": "STATIC_VERIFIED" if t_name in local_class_names or t_name in imported_names else "STATIC_INFERRED",
                                                "basis": "AST_IMPLEMENTS" if edge_t == "IMPLEMENTS" else "AST_INHERITANCE",
                                                "source_line": node.start_point[0] + 1,
                                                "line_start": node.start_point[0] + 1,
                                                "graph_layer": "runtime",
                                            })
            
            # Track method context
            if node.type == "method_declaration":
                method_name = self._get_method_name(node)
                if method_name:
                    function_stack.append(current_function)
                    if current_class:
                        current_function = f"{current_class}.{method_name}"
                    else:
                        current_function = method_name
                    local_function_names.add(method_name)
                    
                    # Add method symbol
                    symbols.append({
                        "name": method_name,
                        "qualified_name": f"{current_class}.{method_name}" if current_class else method_name,
                        "symbol_type": "method",
                        "signature": f"method {method_name}(...)",
                        "start_line": node.start_point[0] + 1,
                        "end_line": node.end_point[0] + 1,
                    })
            
            # Import statements
            if node.type == "import_declaration":
                import_target = None
                for child in node.children:
                    if child.type == "scoped_identifier":
                        import_target = child.text.decode("utf-8")
                        import_targets.append(import_target)
                        dependencies.append({
                            "edge_type": "import",
                            "source_ref": None,
                            "target_ref": import_target,
                            "graph_layer": "compile",
                        })
                        # Track simple class name
                        simple = import_target.split(".")[-1]
                        if simple and simple != "*" and simple[0:1].isupper():
                            imported_names.add(simple)
                            import_aliases[simple] = import_target

        # Also check for JPA query annotations on method (like @Query)

            # Process annotations for Spring MVC, JAX-RS, JPA Query
            if node.type in ("annotation", "marker_annotation"):
                annotation_name = self._get_annotation_name(node)
                if annotation_name == "Query":
                    # Find the method this annotation belongs to
                    parent = node.parent
                    query_method_name = None
                    while parent and parent.type not in ("method_declaration", "interface_declaration", "class_declaration"):
                        parent = parent.parent
                    if parent:
                        for child in parent.children:
                            if child.type == "identifier":
                                query_method_name = child.text.decode("utf-8")
                                break
                    if query_method_name:
                        self._process_jpa_query_annotation(node, current_class, query_method_name, dependencies)
                # Spring MVC route annotations - HANDLES edges
                self._process_spring_annotation(node, current_class, current_function,
                                                dependencies, spring_request_mappings)
                # JAX-RS annotations
                self._process_jaxrs_annotation(node, current_class, current_function, dependencies)

            # CONSTRUCTS: new ClassName()
            if node.type == "object_creation_expression":
                self._process_constructs(node, current_class, current_function, dependencies,
                                         local_class_names)

            # CALLS: method calls
            if node.type == "method_invocation":
                self._process_method_invocation(node, current_class, current_function, dependencies)

            # READS/ACCESSES: field access
            if node.type == "field_access":
                self._process_field_access(node, current_class, current_function, dependencies,
                                           local_class_names, local_field_names, class_fields)

            # JPA field-level annotations (@Column, @Id, @JoinColumn, etc.)
            if node.type == "field_declaration":
                self._process_jpa_field_annotations(node, current_class, dependencies)

            # WRITES: field assignment
            if node.type == "assignment_expression":
                self._process_assignment(node, current_class, current_function, dependencies,
                                         local_class_names, local_field_names)

            # THROWS: throws clause
            if node.type == "throws":
                self._process_throws(node, current_class, current_function, dependencies, imported_names, import_aliases, local_class_names)

            # THROWS: throw statement
            if node.type == "throw_statement":
                self._process_throw_statement(node, current_class, current_function, dependencies, imported_names, import_aliases, local_class_names)

            # CATCHES: catch clause
            if node.type == "catch_clause":
                self._process_catch_clause(node, current_class, current_function, dependencies, imported_names, import_aliases, local_class_names)

            # RETURNS: return statement
            if node.type == "return_statement":
                self._process_return_statement(node, current_class, current_function, dependencies, imported_names, import_aliases, local_class_names, local_symbols)

            for child in node.children:
                walk(child)

            # Pop class context
            if node.type == "class_declaration":
                if class_stack:
                    current_class = class_stack.pop()
            
            # Pop method context
            if node.type == "method_declaration":
                if function_stack:
                    current_function = function_stack.pop()

        walk(tree.root_node)

        # Deduplicate import targets
        unique_targets = list(dict.fromkeys(import_targets))

        # Build ORM evidence from collected JPA entities
        orm_evidence = self._build_orm_evidence(source, rel_path)
        
        return {
            "symbols": symbols,
            "dependencies": dependencies,
            "imports_list": "\n".join(import_targets[:200]),
            "orm_evidence": orm_evidence.model_dump() if orm_evidence else None,
            "error": None,
        }


    def _build_orm_evidence(self, source: str, file_path: str) -> Optional[OrmEvidence]:
        """Build ORM evidence from collected JPA entities and repository interfaces."""
        models = []
        repositories = []
        database_clients = []
        queries = []
        raw_sql = []
        database_engines = []
        relationships = []
        
        # Process JPA entities
        if hasattr(self, '_jpa_entities') and self._jpa_entities:
            for class_name, entity_data in self._jpa_entities.items():
                model = self._build_orm_model_evidence(class_name, entity_data, source, file_path)
                if model:
                    models.append(model)
        
        # Detect repository interfaces
        repos = self._detect_repositories(source, file_path)
        repositories.extend(repos)
        
        # Detect database clients
        clients = self._detect_database_clients(source, file_path)
        database_clients.extend(clients)
        
        # Detect queries
        query_list = self._detect_queries(source, file_path)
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

    def _build_orm_model_evidence(self, class_name: str, entity_data: dict, source: str, file_path: str) -> Optional[OrmModelEvidence]:
        """Build OrmModelEvidence from collected entity data."""
        columns = []
        # Process regular columns
        for col_data in entity_data.get('columns', []):
            col = OrmColumnEvidence(
                name=col_data.get('name', ''),
                column_name=col_data.get('name'),
                data_type=col_data.get('type'),
                is_primary_key=col_data.get('is_primary_key', False),
                is_nullable=col_data.get('nullable', True),
                is_unique=col_data.get('unique', False),
                is_generated=col_data.get('generated', False),
                generated_strategy=col_data.get('generated_strategy'),
                length=col_data.get('length'),
                provenance=EvidenceStatus.VERIFIED,
                evidence=[EvidenceRef(source_type='ast_jpa_annotation', location=f'{file_path}:{col_data.get("line", 0)}')],
            )
            columns.append(col)
        
        # Also add primary key fields as columns if they're not already in columns
        existing_column_names = {c.get('name') for c in entity_data.get('columns', [])}
        for pk in entity_data.get('primary_keys', []):
            if pk not in existing_column_names:
                pk_col = OrmColumnEvidence(
                    name=pk,
                    column_name=pk,
                    data_type=None,
                    is_primary_key=True,
                    is_nullable=False,
                    is_unique=True,
                    is_generated=bool(entity_data.get('generated_value')),
                    generated_strategy=entity_data.get('generated_value', {}).get('strategy') if entity_data.get('generated_value') else None,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type='ast_jpa_annotation', location=f'{file_path}:0')],
                )
                columns.append(pk_col)
        
        rels = []
        for rel_data in entity_data.get('relationships', []):
            rel = OrmRelationshipEvidence(
                source_entity=class_name,
                target_entity=rel_data.get('target_entity', ''),
                relationship_type=OrmRelationshipType(rel_data.get('type', 'MANY_TO_ONE').replace('OneToMany', 'ONE_TO_MANY').replace('ManyToOne', 'MANY_TO_ONE').replace('ManyToMany', 'MANY_TO_MANY').replace('OneToOne', 'ONE_TO_ONE')),
                source_field=rel_data.get('source_field', ''),
                target_field=rel_data.get('target_field', ''),
                join_column=rel_data.get('join_column'),
                join_table=rel_data.get('join_table'),
                mapped_by=rel_data.get('mapped_by'),
                cascade=rel_data.get('cascade', []),
                fetch_type=rel_data.get('fetch_type'),
                orphan_removal=rel_data.get('orphan_removal', False),
                provenance=EvidenceStatus.VERIFIED,
                evidence=[EvidenceRef(source_type='ast_jpa_annotation', location=f'{file_path}:{rel_data.get("line", 0)}')],
            )
            rels.append(rel)
        
        # Determine table name
        table_name = entity_data.get('table_name') or class_name
        
        # Determine provenance - VERIFIED if @Entity present, INFERRED otherwise
        provenance = EvidenceStatus.VERIFIED if 'Entity' in entity_data.get('annotations', []) else EvidenceStatus.INFERRED
        
        return OrmModelEvidence(
            symbol_id=f'{file_path}::{class_name}',
            name=class_name,
            orm_framework=OrmFramework.JPA,
            table_name=table_name,
            columns=columns,
            relationships=rels,
            primary_keys=entity_data.get('primary_keys', []),
            indexes=entity_data.get('indexes', []),
            provenance=provenance,
            evidence=[EvidenceRef(source_type='ast_jpa_annotation', location=f'{file_path}:{entity_data.get("line", 0)}')],
            language='java',
            file_path=file_path,
        )

    def _detect_repositories(self, source: str, file_path: str) -> List[RepositoryEvidence]:
        """Detect Spring Data JPA repository interfaces."""
        repositories = []
        lines = source.split('\n')
        
        # Look for interface declarations extending JpaRepository, CrudRepository, etc.
        import re
        repo_pattern = re.compile(r'interface\s+(\w+)\s+extends\s+(JpaRepository|CrudRepository|PagingAndSortingRepository|Repository)\s*<')
        
        for i, line in enumerate(lines):
            match = repo_pattern.search(line)
            if match:
                repo_name = match.group(1)
                repo_type = match.group(2)
                
                # Extract entity type from generics: JpaRepository<Entity, ID>
                entity_match = re.search(r'<\s*(\w+)', line)
                entity_name = entity_match.group(1) if entity_match else 'Unknown'
                
                repositories.append(RepositoryEvidence(
                    symbol_id=f'{file_path}::{repo_name}',
                    name=repo_name,
                    orm_framework=OrmFramework.JPA,
                    repository_type=repo_type,
                    entity_name=entity_name,
                    base_interfaces=[repo_type],
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type='ast_interface_declaration', location=f'{file_path}:{i+1}')],
                    language='java',
                    file_path=file_path,
                    line=i+1,
                ))
        
        return repositories

    def _detect_database_clients(self, source: str, file_path: str) -> List[DatabaseClientEvidence]:
        """Detect database clients like EntityManager, DataSource, SessionFactory."""
        clients = []
        lines = source.split('\n')
        
        # Look for @PersistenceContext, @Autowired DataSource, etc.
        import re
        
        # EntityManager
        em_pattern = re.compile(r'@PersistenceContext|@Autowired.*EntityManager|EntityManager')
        for i, line in enumerate(lines):
            if em_pattern.search(line) and 'class' not in line and 'interface' not in line:
                clients.append(DatabaseClientEvidence(
                    symbol_id=f'{file_path}::EntityManager_{i}',
                    name='EntityManager',
                    client_type='EntityManager',
                    database_engine=DatabaseEngine.UNKNOWN,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type='ast_annotation', location=f'{file_path}:{i+1}')],
                    language='java',
                    file_path=file_path,
                    line=i+1,
                ))
                break  # One per file is enough
        
        # DataSource
        ds_pattern = re.compile(r'@Autowired.*DataSource|DataSource|@Bean.*DataSource')
        for i, line in enumerate(lines):
            if ds_pattern.search(line) and 'class' not in line and 'interface' not in line:
                clients.append(DatabaseClientEvidence(
                    symbol_id=f'{file_path}::DataSource_{i}',
                    name='DataSource',
                    client_type='DataSource',
                    database_engine=DatabaseEngine.UNKNOWN,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type='ast_annotation', location=f'{file_path}:{i+1}')],
                    language='java',
                    file_path=file_path,
                    line=i+1,
                ))
                break
        
        return clients

    def _detect_queries(self, source: str, file_path: str) -> List[OrmQueryEvidence]:
        """Detect ORM queries like @Query, findBy methods."""
        queries = []
        lines = source.split('\n')
        
        import re
        # @Query annotation - handles both @Query("...") and @Query(value="...")
        query_pattern = re.compile(r'@Query\s*\((?:\s*value\s*=\s*)?["\']([^"\']+)["\']')
        
        for i, line in enumerate(lines):
            match = query_pattern.search(line)
            if match:
                query_text = match.group(1)
                queries.append(OrmQueryEvidence(
                    symbol_id=f'{file_path}::Query_{i}',
                    operation_type='query',
                    method_name='annotated_query',
                    query_text=query_text,
                    provenance=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(source_type='ast_jpa_query', location=f'{file_path}:{i+1}')],
                    language='java',
                    file_path=file_path,
                    line=i+1,
                ))
        
        return queries

    def _process_jpa_field_annotations(self, node, current_class, dependencies):
        """Process JPA annotations on field declarations."""
        if not current_class:
            return
        
        # Only process field annotations if class has JPA entity annotations
        if not hasattr(self, '_jpa_entities') or current_class not in self._jpa_entities:
            return
        
        # Verify class has actual JPA entity annotations (not just empty list)
        if not self._jpa_entities[current_class].get('annotations'):
            return
        
        # First, find the field name from variable_declarator
        field_name = None
        for child in node.children:
            if child.type == "variable_declarator":
                for gc in child.children:
                    if gc.type == "identifier":
                        field_name = gc.text.decode("utf-8")
                        break
        
        if not field_name:
            return
        
        # Process annotations - check both direct children and modifiers
        def process_annotations(annotation_node):
            annotation_name = self._get_annotation_name(annotation_node)
            if not annotation_name:
                return
            
            # Process field-level JPA annotations
            if annotation_name == "Column":
                column_info = self._extract_column_info(annotation_node)
                if column_info:
                    column_info["name"] = field_name
                    self._jpa_entities[current_class]["columns"].append(column_info)
            elif annotation_name == "Id":
                self._jpa_entities[current_class]["primary_keys"].append(field_name)
            elif annotation_name == "GeneratedValue":
                gen_info = self._extract_generated_value(annotation_node)
                if gen_info:
                    self._jpa_entities[current_class]["generated_value"] = gen_info
            elif annotation_name in ("OneToOne", "OneToMany", "ManyToOne", "ManyToMany"):
                # Extract field type from variable_declarator or generic_type
                field_type = None
                for vc in node.children:
                    if vc.type == "generic_type":
                        # Extract from type_arguments for generic types like List<Post>
                        for tc in vc.children:
                            if tc.type == "type_arguments":
                                field_type = tc.text.decode("utf-8").strip("<>")
                                break
                        if field_type:
                            break
                    elif vc.type == "variable_declarator":
                        # Find type_identifier or generic_type in variable_declarator
                        for tc in vc.children:
                            if tc.type in ("type_identifier", "generic_type"):
                                field_type = tc.text.decode("utf-8")
                                # Handle generic types like List<Post> -> extract Post
                                if "<" in field_type and ">" in field_type:
                                    start = field_type.find("<")
                                    end = field_type.rfind(">")
                                    if start >= 0 and end > start:
                                        field_type = field_type[start+1:end]
                                break
                        break
                
                rel_info = self._extract_relationship_info(annotation_node, annotation_name, field_type)
                if rel_info:
                    rel_info["source_field"] = field_name
                    self._jpa_entities[current_class]["relationships"].append(rel_info)
            elif annotation_name == "JoinColumn":
                # Could extract join column info
                pass
        
        # Check direct children
        for child in node.children:
            if child.type in ("annotation", "marker_annotation"):
                process_annotations(child)
        
        # Also check modifiers for annotations
        for child in node.children:
            if child.type == "modifiers":
                for gc in child.children:
                    if gc.type in ("annotation", "marker_annotation"):
                        process_annotations(gc)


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
        while parent and parent.type not in ("method_declaration", "interface_declaration", "class_declaration"):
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
        # method_declaration structure: modifiers, type_identifier, identifier, formal_parameters, block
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
                        # Also check for JPA entity annotations
                        self._check_jpa_entity_annotations(modifier_child, class_name)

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
                # Extract field type from variable_declarator or generic_type
                field_type = None
                for vc in node.children:
                    if vc.type == "generic_type":
                        # Extract from type_arguments for generic types like List<Post>
                        for tc in vc.children:
                            if tc.type == "type_arguments":
                                field_type = tc.text.decode("utf-8").strip("<>")
                                break
                        if field_type:
                            break
                    elif vc.type == "variable_declarator":
                        # Find type_identifier or generic_type in variable_declarator
                        for tc in vc.children:
                            if tc.type in ("type_identifier", "generic_type"):
                                field_type = tc.text.decode("utf-8")
                                # Handle generic types like List<Post> -> extract Post
                                if "<" in field_type and ">" in field_type:
                                    start = field_type.find("<")
                                    end = field_type.rfind(">")
                                    if start >= 0 and end > start:
                                        field_type = field_type[start+1:end]
                                break
                        break
                
                rel_info = self._extract_relationship_info(annotation_node, annotation_name, field_type)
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
                                            val = array_child.text.decode("utf-8").strip("'").strip('"').strip("'").strip('"')
                                            if val:
                                                paths.append(val)
                            if name == "value" and value:
                                paths.append(value)
                        elif arg_child.type in ("string_literal", "character_literal"):
                            # Bare string value: @RequestMapping("/users")
                            paths.append(arg_child.text.decode("utf-8").strip("'").strip('"').strip("'").strip('"'))
        
            return paths

    def _extract_table_name(self, annotation_node) -> str | None:
        """Extract table name from @Table annotation."""
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        name = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("string_literal", "character_literal") and name == "name":
                                return pair_child.text.decode("utf-8").strip("'").strip('"').strip("'").strip('"')
                    elif arg_child.type in ("string_literal", "character_literal"):
                        return arg_child.text.decode("utf-8").strip("'").strip('"').strip("'").strip('"')
        return None
    
    def _extract_column_info(self, annotation_node) -> dict | None:
        """Extract column info from @Column annotation."""
        column_info = {
            "name": None,
            "nullable": True,
            "unique": False,
            "length": None,
            "insertable": True,
            "updatable": True
        }
        has_info = False
        
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        name = None
                        value = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("string_literal", "character_literal"):
                                value = pair_child.text.decode("utf-8").strip("'").strip('"')
                            elif pair_child.type in ("true", "false") and name in ("nullable", "unique", "insertable", "updatable"):
                                # Handle boolean values like true/false
                                value = pair_child.text.decode("utf-8").lower() == "true"
                            elif pair_child.type in ("decimal_integer_literal", "integer_literal", "hex_integer_literal", "binary_integer_literal") and name == "length":
                                # Handle integer values for length
                                value = int(pair_child.text.decode("utf-8"))
                            if name:
                                column_info[name] = value
                                has_info = True
                    elif child.type in ("string_literal", "character_literal"):
                        # Bare string: @Column("column_name")
                        column_info["name"] = child.text.decode("utf-8").strip("'").strip('"')
                        has_info = True
        
        # Ensure boolean fields have proper defaults
        if column_info["nullable"] is None:
            column_info["nullable"] = True
        if column_info["unique"] is None:
            column_info["unique"] = False
        
        return column_info if has_info else None
    
    def _extract_relationship_info(self, annotation_node, relationship_type, field_type=None) -> dict | None:
        """Extract relationship info from @OneToMany, @ManyToOne, etc."""
        rel_info = {"type": relationship_type, "mapped_by": None, "target_entity": field_type, "fetch": None, "cascade": [], "join_column": None, "join_table": None}
        has_info = False
        
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        name = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("string_literal", "character_literal") and name:
                                value = pair_child.text.decode("utf-8").strip("'").strip('"').strip("'").strip('"')
                                if name == "mappedBy":
                                    rel_info["mapped_by"] = value
                                    has_info = True
                                elif name == "fetch":
                                    rel_info["fetch"] = value
                                    has_info = True
                                elif name == "cascade":
                                    # Handle cascade array
                                    pass  # Would need more complex parsing
                                elif name == "targetEntity":
                                    rel_info["target_entity"] = value
                                    has_info = True
                                elif name == "joinColumn":
                                    # Would need to parse join column
                                    pass
                    elif arg_child.type in ("string_literal", "character_literal"):
                        # Bare string value
                        pass
        
        return rel_info if has_info else None
    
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
        while parent and parent.type not in ("method_declaration", "interface_declaration", "class_declaration"):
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
        
        # Also check for JPA query annotations on method (like @Query)
        if annotation_name == "Query":
            self._process_jpa_query_annotation(node, current_class, method_name, dependencies)
        
        # Also check for JPA repository annotations on method
        self._check_jpa_repository_annotation(node, current_class, method_name, dependencies)
    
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
        while parent and parent.type not in ("method_declaration", "interface_declaration", "class_declaration"):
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
            "basis": "AST_NEW_RESOLUTION",
            "source_context": "",
        })

    def _process_method_invocation(self, node, current_class, current_function, dependencies):
        """Process method invocations for CALLS edges."""
        object_node = node.child_by_field_name("object")
        method_node = node.child_by_field_name("name")
        
        if not object_node or not method_node:
            return
        
        receiver = node.child_by_field_name("object").text.decode("utf-8") if node.child_by_field_name("object") else ""
        method = node.child_by_field_name("name").text.decode("utf-8") if node.child_by_field_name("name") else ""
        
        if not receiver or not method:
            return
        
        dependencies.append({
            "edge_type": "CALLS",
            "source_symbol": "unknown",
            "target_symbol": method,
            "target_qualified": None,
            "target_ref": method,
            "receiver": receiver,
            "source_line": node.start_point[0] + 1,
            "source_column": 0,
            "status": "STATIC_INFERRED",
            "basis": "AST_CALL_RESOLUTION",
            "source_context": "",
        })

    def _process_field_access(self, node, current_class, current_function, dependencies,
                           local_class_names, local_field_names, class_fields):
        """Process field access for READS/ACCESSES edges."""
        obj_node = node.child_by_field_name("object")
        field_node = node.child_by_field_name("field")
        
        if not obj_node or not field_node:
            return
        
        receiver = obj_node.text.decode("utf-8")
        field = field_node.text.decode("utf-8")
        
        # Skip if it's a method call (already handled)
        # Check if followed by (
        parent = node.parent
        if parent and parent.type == "method_invocation" and parent.child_by_field_name("object") == node:
            return
        
        # Check if this is a class field access
        is_class_field = False
        target_qualified = None
        status = "STATIC_INFERRED"
        
        if receiver in local_class_names:
            # ClassName.field
            is_class_field = True
            target_qualified = f"{receiver}.{field}"
            status = "STATIC_VERIFIED"
        elif receiver == "this" and current_class:
            # this.field inside a class method
            is_class_field = True
            target_qualified = f"{current_class}.{field}"
            status = "STATIC_VERIFIED" if f"{current_class}.{field}" in local_field_names.get(current_class, set()) else "STATIC_INFERRED"
        elif receiver in local_field_names and field in local_field_names.get(receiver, set()):
            # receiver.field where receiver is a tracked object
            is_class_field = True
            status = "STATIC_VERIFIED"
        
        if is_class_field:
            target_symbol = field
            target_ref = field
            
            source_symbol = current_function or current_class
            if not source_symbol:
                return
            
            line_no = node.start_point[0] + 1
            
            dependencies.append({
                "edge_type": "READS",
                "source_symbol": source_symbol,
                "target_symbol": target_symbol,
                "target_qualified": target_qualified,
                "target_ref": target_ref,
                "receiver": receiver,
                "source_line": line_no,
                "source_column": node.start_point[1],
                "status": status,
                "basis": "AST_READ_RESOLUTION",
                "source_context": "",
            })
            
            dependencies.append({
                "edge_type": "ACCESSES",
                "source_symbol": source_symbol,
                "target_symbol": target_symbol,
                "target_qualified": target_qualified,
                "target_ref": target_ref,
                "receiver": receiver,
                "source_line": line_no,
                "source_column": node.start_point[1],
                "status": status,
                "basis": "AST_ACCESS_RESOLUTION",
                "source_context": "",
            })

    def _process_assignment(self, node, current_class, current_function, dependencies,
                           local_class_names, local_field_names):
        """Process assignment expressions for WRITES edges."""
        left = node.child_by_field_name("left")
        if not left or left.type != "field_access":
            return
        
        obj_node = left.child_by_field_name("object")
        field_node = left.child_by_field_name("field")
        
        if not obj_node or not field_node:
            return
        
        receiver = obj_node.text.decode("utf-8")
        field = field_node.text.decode("utf-8")
        
        is_class_field = False
        target_qualified = None
        status = "STATIC_INFERRED"
        
        # Check if this is a class field write
        if receiver in local_class_names:
            # ClassName.field
            is_class_field = True
            target_qualified = f"{receiver}.{field}"
            status = "STATIC_VERIFIED"
        elif receiver == "this" and current_class:
            # this.field inside a class method
            is_class_field = True
            target_qualified = f"{current_class}.{field}"
            status = "STATIC_VERIFIED" if field in local_field_names.get(current_class, set()) else "STATIC_INFERRED"
        elif receiver in local_field_names and field in local_field_names.get(receiver, set()):
            # receiver.field where receiver is a tracked object
            is_class_field = True
            status = "STATIC_VERIFIED"
        
        if is_class_field:
            target_symbol = field
            target_ref = field
            
            source_symbol = current_function or current_class
            if not source_symbol:
                return
            
            line_no = node.start_point[0] + 1
            
            dependencies.append({
                "edge_type": "WRITES",
                "source_symbol": source_symbol,
                "target_symbol": target_symbol,
                "target_qualified": target_qualified,
                "target_ref": target_ref,
                "receiver": receiver,
                "source_line": node.start_point[0] + 1,
                "source_column": node.start_point[1],
                "status": status,
                "basis": "AST_WRITE_RESOLUTION",
                "source_context": "",
            })

    def _process_throws(self, node, current_class, current_function, dependencies, imported_names, import_aliases, local_class_names):
        """Process throws clause in method signature."""
        throws_text = node.text.decode("utf-8")
        exceptions = [e.strip() for e in throws_text.replace("throws", "").split(",")]
        
        line_no = node.start_point[0] + 1
        
        source_symbol = current_function or current_class
        if not source_symbol:
            return
        
        for exc_name in exceptions:
            if not exc_name:
                continue
            
            target_qualified = None
            if exc_name in import_aliases:
                status = "STATIC_VERIFIED"
                target_qualified = import_aliases[exc_name]
            elif exc_name in imported_names:
                status = "STATIC_VERIFIED"
                target_qualified = exc_name
            elif exc_name in local_class_names:
                status = "STATIC_VERIFIED"
                target_qualified = exc_name
            elif exc_name in _JVM_STDLIB_CLASSES:
                status = "STATIC_VERIFIED"
                target_qualified = f"java.lang.{exc_name}"
            else:
                status = "STATIC_INFERRED"
            
            dependencies.append({
                "edge_type": "THROWS",
                "source_symbol": source_symbol,
                "target_symbol": exc_name,
                "target_qualified": target_qualified,
                "target_ref": exc_name,
                "receiver": None,
                "source_line": line_no,
                "source_column": 0,
                "status": status,
                "basis": "AST_THROWS_CLAUSE",
                "source_context": "",
            })

    def _process_throw_statement(self, node, current_class, current_function, dependencies, imported_names, import_aliases, local_class_names):
        """Process throw statement."""
        # throw_statement children: [0] throw, [1] expression, [2] ;
        if len(node.children) < 2:
            return
        
        argument = node.children[1]
        if argument.type == "object_creation_expression":
            constructor = argument.child_by_field_name("type")
            if constructor:
                exc_name = constructor.text.decode("utf-8")
            else:
                exc_name = "Error"
        elif argument.type == "identifier":
            exc_name = argument.text.decode("utf-8")
        else:
            exc_name = "Error"
        
        line_no = node.start_point[0] + 1
        
        source_symbol = current_function or current_class
        if not source_symbol:
            return
        
        target_qualified = None
        if exc_name in import_aliases:
            status = "STATIC_VERIFIED"
            target_qualified = import_aliases[exc_name]
        elif exc_name in imported_names:
            status = "STATIC_VERIFIED"
            target_qualified = exc_name
        elif exc_name in local_class_names:
            status = "STATIC_VERIFIED"
            target_qualified = exc_name
        else:
            status = "STATIC_INFERRED"
        
        dependencies.append({
            "edge_type": "THROWS",
            "source_symbol": source_symbol,
            "target_symbol": exc_name,
            "target_qualified": target_qualified,
            "target_ref": exc_name,
            "receiver": None,
            "source_line": line_no,
            "source_column": node.start_point[1],
            "status": status,
            "basis": "AST_THROW_STMT",
            "source_context": "",
        })

    def _process_catch_clause(self, node, current_class, current_function, dependencies, imported_names, import_aliases, local_class_names):
        """Process catch clause."""
        # Find the catch_formal_parameter child
        parameter = None
        for child in node.children:
            if child.type == "catch_formal_parameter":
                parameter = child
                break
        if not parameter:
            return
        
        # Extract exception type from catch_formal_parameter's catch_type child
        exc_name = "Exception"
        for child in parameter.children:
            if child.type == "catch_type":
                exc_name = child.text.decode("utf-8")
                break
        if not exc_name or exc_name == "Exception":
            # Try to get from the full text
            full_text = parameter.text.decode("utf-8")
            # Pattern: ExceptionType variableName
            parts = full_text.strip().split()
            if parts:
                exc_name = parts[0]
        
        line_no = node.start_point[0] + 1
        
        source_symbol = current_function or current_class
        if not source_symbol:
            return
        
        target_qualified = None
        if exc_name in import_aliases:
            status = "STATIC_VERIFIED"
            target_qualified = import_aliases[exc_name]
        elif exc_name in imported_names:
            status = "STATIC_VERIFIED"
            target_qualified = exc_name
        elif exc_name in local_class_names:
            status = "STATIC_VERIFIED"
            target_qualified = exc_name
        elif exc_name in _JVM_STDLIB_CLASSES:
            status = "STATIC_VERIFIED"
            target_qualified = f"java.lang.{exc_name}"
        else:
            status = "STATIC_INFERRED"
        
        dependencies.append({
            "edge_type": "CATCHES",
            "source_symbol": source_symbol,
            "target_symbol": exc_name,
            "target_qualified": target_qualified,
            "target_ref": exc_name,
            "receiver": None,
            "source_line": line_no,
            "source_column": 0,
            "status": status,
            "basis": "AST_CATCH_CLAUSE",
            "source_context": "",
        })

    def _process_return_statement(self, node, current_class, current_function, dependencies, imported_names, import_aliases, local_class_names, local_symbols):
        """Process return statement."""
        # return_statement children: return, expression?, ;
        # The expression is a direct child, not a named field
        argument = None
        for child in node.children:
            if child.type not in ("return", ";", ","):
                argument = child
                break
        if not argument:
            return
        
        if argument.type == "method_invocation":
            callee = argument.child_by_field_name("name")
            if callee:
                ret_name = callee.text.decode("utf-8")
            else:
                ret_name = "value"
        elif argument.type == "identifier":
            ret_name = argument.text.decode("utf-8")
        elif argument.type == "field_access":
            prop_node = argument.child_by_field_name("field")
            if prop_node:
                ret_name = prop_node.text.decode("utf-8")
            else:
                ret_name = "value"
        else:
            ret_name = "value"
        
        if ret_name in ("true", "false", "null", "this", "new", "return"):
            return
        
        line_no = node.start_point[0] + 1
        
        source_symbol = current_function or current_class
        if not source_symbol:
            return
        
        target_qualified = None
        if ret_name in import_aliases:
            status = "STATIC_VERIFIED"
            target_qualified = import_aliases[ret_name]
        elif ret_name in imported_names:
            status = "STATIC_VERIFIED"
            target_qualified = ret_name
        elif ret_name in local_class_names:
            status = "STATIC_VERIFIED"
            target_qualified = ret_name
        elif ret_name in _JVM_STDLIB_CLASSES:
            status = "STATIC_VERIFIED"
            target_qualified = f"java.lang.{ret_name}"
        else:
            status = "STATIC_INFERRED"
        
        dependencies.append({
            "edge_type": "RETURNS",
            "source_symbol": source_symbol,
            "target_symbol": ret_name,
            "target_qualified": target_qualified,
            "target_ref": ret_name,
            "receiver": None,
            "source_line": node.start_point[0] + 1,
            "source_column": node.start_point[1],
            "status": status,
            "basis": "AST_RETURN_STMT",
            "source_context": "",
        })


# JVM stdlib class names - never local files
_JVM_STDLIB_CLASSES = frozenset({
    "String", "Integer", "Long", "Double", "Float", "Boolean", "Byte", "Short",
    "Character", "Object", "Class", "Thread", "Runnable", "Exception",
    "RuntimeException", "Error", "StringBuilder", "StringBuffer",
    "ArrayList", "LinkedList", "HashMap", "HashSet", "TreeMap", "TreeSet",
    "LinkedHashMap", "LinkedHashSet", "Arrays", "Collections", "Math",
    "System", "Runtime", "Process", "ProcessBuilder",
    "File", "Path", "Paths", "Files", "InputStream", "OutputStream",
    "Reader", "Writer", "BufferedReader", "BufferedWriter", "FileReader",
    "FileWriter", "PrintWriter", "Scanner", "Random", "Date", "Calendar",
    "LocalDate", "LocalTime", "LocalDateTime", "BigDecimal", "BigInteger",
    "Optional", "Stream", "List", "Map", "Set", "Iterator",
    # Swing/AWT
    "JFrame", "JPanel", "JButton", "JLabel", "JTextField", "JPasswordField",
    "JTextArea", "JScrollPane", "JTable", "JList", "JComboBox", "JCheckBox",
    "JRadioButton", "JMenuBar", "JMenu", "JMenuItem", "JToolBar", "JDialog",
    "JOptionPane", "JFileChooser", "JColorChooser", "JTabbedPane", "JSplitPane",
    "JProgressBar", "JSlider", "JSpinner", "JTree", "JPopupMenu",
    "BorderLayout", "FlowLayout", "GridLayout", "GridBagLayout", "BoxLayout",
    "Color", "Font", "Dimension", "Point", "Rectangle", "ImageIcon",
    "ActionEvent", "MouseEvent", "KeyEvent", "WindowEvent", "ItemEvent",
    "ActionListener", "MouseListener", "KeyListener", "WindowListener",
    "ItemListener", "FocusListener", "ChangeListener",
    # JDBC
    "Connection", "Statement", "PreparedStatement", "ResultSet", "DriverManager",
    # Common exceptions
    "Exception", "IllegalArgumentException", "NullPointerException",
    "IllegalStateException", "UnsupportedOperationException",
    "IndexOutOfBoundsException",
    # Spring (third-party, not local)
    "RestController", "Service", "Repository", "Component", "Autowired",
    "SpringApplication", "SpringBootApplication",
})


# For backward compatibility, export the tree-sitter parser as the default
JavaParser = JavaTreeSitterParser