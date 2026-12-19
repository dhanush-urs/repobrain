from app.graph.symbol_graph_builder import EdgeType, SymbolGraphBuilder


def test_mixed_language_graph(tmp_path):
    sources = {
        'main.go': 'package main\nimport "fmt"\nfunc Hello() string {\n}\n',
        'main.ts': 'import { x } from "lib"\nfunction hello() {}\nclass Child extends Parent {}\n',
        'main.py': 'def hello():\n    pass\n',
    }
    for name, content in sources.items():
        (tmp_path / name).write_text(content)
    graph = SymbolGraphBuilder('test', tmp_path).build_from_files(list(tmp_path.iterdir()))
    assert {'Hello', 'Child', 'hello'} <= {node.name for node in graph.nodes.values()}
    assert {node.file_path for node in graph.nodes.values()} == set(sources)
    assert {edge.target_id for edge in graph.edges if edge.edge_type == EdgeType.IMPORTS} >= {
        'test:package:fmt', 'test:module:lib'
    }
