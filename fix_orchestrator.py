import re

with open("apps/api/app/intelligence/repository_intelligence_orchestrator.py", "r") as f:
    content = f.read()

new_build_symbol_graph = """    def _build_symbol_graph(
        self,
        repository_id: str,
        repository_path: Path
    ) -> Tuple[Optional[SymbolGraph], List[str]]:
        \"\"\"Build symbol graph from existing AST nodes in DB.\"\"\"
        errors = []
        try:
            from app.db.models.file import File
            from app.db.models.symbol import Symbol
            from app.db.models.symbol_edge import SymbolEdge
            from app.graph.symbol_graph import SymbolNode, Edge, SymbolType, Visibility, EdgeType
            
            symbol_graph = SymbolGraph(repository_id)
            
            # 1. Fetch all symbols from DB
            db_symbols = self.db_session.query(Symbol, File.path, File.language).join(
                File, Symbol.file_id == File.id
            ).filter(Symbol.repository_id == repository_id).all()
            
            # Map symbol.id to node_id
            sym_id_to_node_id = {}
            for sym, fpath, lang in db_symbols:
                stype = sym.symbol_type.upper() if sym.symbol_type else "VARIABLE"
                try:
                    mapped_type = SymbolType[stype]
                except KeyError:
                    mapped_type = SymbolType.VARIABLE
                    
                node_id = f"{repository_id}:{mapped_type.value}:{sym.qualified_name or sym.name}"
                sym_id_to_node_id[sym.id] = node_id
                
                node = SymbolNode(
                    id=node_id,
                    repository_id=repository_id,
                    name=sym.name,
                    qualified_name=sym.qualified_name,
                    type=mapped_type,
                    language=lang,
                    file_path=str(fpath),
                    line_start=sym.start_line,
                    line_end=sym.end_line,
                    signature=sym.signature,
                )
                symbol_graph.add_node(node)
                
            # 2. Fetch all resolved dependency edges from DB
            db_edges = self.db_session.query(SymbolEdge).filter(
                SymbolEdge.repository_id == repository_id,
            ).all()
            
            for dep in db_edges:
                if dep.source_symbol_id not in sym_id_to_node_id or dep.target_symbol_id not in sym_id_to_node_id:
                    continue
                    
                source_id = sym_id_to_node_id[dep.source_symbol_id]
                target_id = sym_id_to_node_id[dep.target_symbol_id]
                
                edge_type_str = dep.edge_type.upper()
                try:
                    etype = EdgeType[edge_type_str]
                except KeyError:
                    etype = EdgeType.USES
                    
                edge = Edge(
                    repository_id=repository_id,
                    source_id=source_id,
                    target_id=target_id,
                    edge_type=etype,
                )
                symbol_graph.add_edge(edge)
                
            logger.info(f"Built symbol graph from DB with {len(symbol_graph.nodes)} nodes and {len(symbol_graph.edges)} edges")
            return symbol_graph, []
            
        except Exception as e:
            import traceback
            error_msg = f"Failed to build symbol graph: {e}\\n{traceback.format_exc()}"
            logger.error(error_msg)
            errors.append(error_msg)
            return None, errors
"""

# Replace the original method
start_idx = content.find("    def _build_symbol_graph(")
end_idx = content.find("    def _detect_primary_language(", start_idx)

if start_idx != -1 and end_idx != -1:
    new_content = content[:start_idx] + new_build_symbol_graph + content[end_idx:]
    with open("apps/api/app/intelligence/repository_intelligence_orchestrator.py", "w") as f:
        f.write(new_content)
    print("Replaced _build_symbol_graph!")
else:
    print("Could not find method bounds.")
