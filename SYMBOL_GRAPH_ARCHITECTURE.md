# Symbol Graph Architecture

## Overview

The Symbol Graph transforms repositories from collections of vector chunks into executable knowledge graphs. Every symbol becomes a node with typed edges representing relationships, enabling deterministic, evidence-based intelligence.

## Core Principles

1. **Graph-First**: Every repository is a graph, not text chunks
2. **Deterministic**: Same input → same graph, no randomness
3. **Evidence-Based**: Every answer must be traceable to graph nodes
4. **Persistent**: Graphs built once, queried many times
5. **Fast**: Sub-second graph traversal for common queries

## Symbol Node Schema

```python
class SymbolNode:
    id: str                    # Unique identifier: "repo_id:symbol_type:qualified_name"
    name: str                  # Symbol name: "createUser"
    qualified_name: str         # Fully qualified: "auth.UserService.createUser"
    type: SymbolType           # Symbol type enum
    language: str              # Programming language
    file_path: str             # File path: "auth/service.go"
    line_start: int            # Start line number
    line_end: int              # End line number
    signature: str             # Function/class signature
    documentation: str          # Docstring/comments
    visibility: Visibility      # PUBLIC, PRIVATE, PROTECTED, INTERNAL
    annotations: List[str]     # Decorators/annotations
    framework: str             # Framework if applicable
    metadata: Dict            # Additional metadata
```

## Symbol Types

```python
class SymbolType(Enum):
    FUNCTION = "function"
    METHOD = "method"
    CLASS = "class"
    INTERFACE = "interface"
    STRUCT = "struct"
    TRAIT = "trait"
    MODULE = "module"
    PACKAGE = "package"
    VARIABLE = "variable"
    CONSTANT = "constant"
    ROUTE = "route"
    DATABASE_MODEL = "database_model"
    MIDDLEWARE = "middleware"
    CONTROLLER = "controller"
    SERVICE = "service"
    REPOSITORY = "repository"
```

## Edge Types

```python
class EdgeType(Enum):
    # Call relationships
    CALLS = "calls"              # Function A calls Function B
    CALLED_BY = "called_by"      # Function B is called by Function A
    
    # Implementation relationships
    IMPLEMENTS = "implements"    # Class A implements Interface B
    EXTENDS = "extends"          # Class A extends Class B
    OVERRIDES = "overrides"      # Method A overrides Method B
    
    # Usage relationships
    USES = "uses"                # Module A uses Module B
    IMPORTS = "imports"          # File A imports Symbol B
    EXPORTS = "exports"          # Module A exports Symbol B
    
    # Dependency relationships
    DEPENDS_ON = "depends_on"    # Symbol A depends on Symbol B
    DECLARES = "declares"        # Class A declares Field B
    OWNS = "owns"                # Class A owns Method B
    
    # Data relationships
    WRITES = "writes"            # Function A writes to Variable B
    READS = "reads"              # Function A reads from Variable B
```

## Graph Storage Schema

### Nodes Table

```sql
CREATE TABLE symbol_nodes (
    id VARCHAR(255) PRIMARY KEY,
    repository_id VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    qualified_name VARCHAR(500) NOT NULL,
    type VARCHAR(50) NOT NULL,
    language VARCHAR(50) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    line_start INT NOT NULL,
    line_end INT NOT NULL,
    signature TEXT,
    documentation TEXT,
    visibility VARCHAR(20),
    annotations JSONB,
    framework VARCHAR(100),
    metadata JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    INDEX idx_repository_id (repository_id),
    INDEX idx_type (type),
    INDEX idx_qualified_name (qualified_name),
    INDEX idx_file_path (file_path),
    INDEX idx_language (language)
);
```

### Edges Table

```sql
CREATE TABLE symbol_edges (
    id SERIAL PRIMARY KEY,
    repository_id VARCHAR(255) NOT NULL,
    source_id VARCHAR(255) NOT NULL,
    target_id VARCHAR(255) NOT NULL,
    edge_type VARCHAR(50) NOT NULL,
    metadata JSONB,
    confidence FLOAT DEFAULT 1.0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    FOREIGN KEY (source_id) REFERENCES symbol_nodes(id) ON DELETE CASCADE,
    FOREIGN KEY (target_id) REFERENCES symbol_nodes(id) ON DELETE CASCADE,
    
    INDEX idx_repository_id (repository_id),
    INDEX idx_source_id (source_id),
    INDEX idx_target_id (target_id),
    INDEX idx_edge_type (edge_type),
    INDEX idx_source_target (source_id, target_id)
);
```

## Graph Building Pipeline

### Phase 1: Symbol Extraction

**Language-specific parsers extract symbols:**
- Python: Functions, classes, methods, imports
- Go: Functions, structs, interfaces, methods
- JavaScript/TypeScript: Functions, classes, methods, imports
- Java: Classes, interfaces, methods, fields
- Rust: Functions, structs, traits, impls

**Output**: List of SymbolNode objects

### Phase 2: Relationship Extraction

**Static analysis extracts relationships:**
- Call graph: Function calls
- Inheritance: Class extends/implements
- Dependencies: Import statements
- Data flow: Variable reads/writes
- API routes: Controller → Service → Repository

**Output**: List of Edge objects

### Phase 3: Graph Construction

**Build graph in memory:**
```python
class SymbolGraph:
    def __init__(self, repository_id: str):
        self.repository_id = repository_id
        self.nodes: Dict[str, SymbolNode] = {}
        self.edges: List[Edge] = []
    
    def add_node(self, node: SymbolNode):
        self.nodes[node.id] = node
    
    def add_edge(self, edge: Edge):
        self.edges.append(edge)
    
    def get_neighbors(self, node_id: str, edge_type: EdgeType = None):
        """Get all nodes connected to a node."""
        neighbors = []
        for edge in self.edges:
            if edge.source_id == node_id:
                if edge_type is None or edge.edge_type == edge_type:
                    neighbors.append((edge.target_id, edge.edge_type))
        return neighbors
    
    def find_path(self, source_id: str, target_id: str, max_depth: int = 10):
        """Find shortest path between two nodes using BFS."""
        from collections import deque
        
        queue = deque([(source_id, [])])
        visited = {source_id}
        
        while queue:
            current_id, path = queue.popleft()
            
            if current_id == target_id:
                return path + [current_id]
            
            if len(path) >= max_depth:
                continue
            
            for neighbor_id, edge_type in self.get_neighbors(current_id):
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, path + [current_id]))
        
        return None
```

### Phase 4: Persistence

**Store graph in database:**
```python
class SymbolGraphStorage:
    def save_graph(self, graph: SymbolGraph):
        """Save graph to database."""
        # Save nodes
        for node in graph.nodes.values():
            self.save_node(node)
        
        # Save edges
        for edge in graph.edges:
            self.save_edge(edge)
    
    def load_graph(self, repository_id: str) -> SymbolGraph:
        """Load graph from database."""
        graph = SymbolGraph(repository_id)
        
        # Load nodes
        nodes = self.db.query(SymbolNode).filter_by(repository_id=repository_id).all()
        for node in nodes:
            graph.add_node(node)
        
        # Load edges
        edges = self.db.query(Edge).filter_by(repository_id=repository_id).all()
        for edge in edges:
            graph.add_edge(edge)
        
        return graph
```

## Graph Query API

### Symbol Intelligence Queries

```python
class SymbolIntelligence:
    def __init__(self, graph: SymbolGraph):
        self.graph = graph
    
    def find_definition(self, symbol_name: str) -> Optional[SymbolNode]:
        """Find where a symbol is defined."""
        for node in self.graph.nodes.values():
            if node.name == symbol_name or node.qualified_name == symbol_name:
                return node
        return None
    
    def find_callers(self, symbol_name: str) -> List[SymbolNode]:
        """Find all symbols that call this symbol."""
        callers = []
        for edge in self.graph.edges:
            if edge.edge_type == EdgeType.CALLS:
                target_node = self.graph.nodes.get(edge.target_id)
                if target_node and (target_node.name == symbol_name or target_node.qualified_name == symbol_name):
                    source_node = self.graph.nodes.get(edge.source_id)
                    if source_node:
                        callers.append(source_node)
        return callers
    
    def find_dependencies(self, symbol_name: str) -> List[SymbolNode]:
        """Find all symbols this symbol depends on."""
        dependencies = []
        for edge in self.graph.edges:
            if edge.edge_type == EdgeType.IMPORTS or edge.edge_type == EdgeType.USES:
                if edge.source_id.endswith(symbol_name):
                    target_node = self.graph.nodes.get(edge.target_id)
                    if target_node:
                        dependencies.append(target_node)
        return dependencies
    
    def find_implementations(self, interface_name: str) -> List[SymbolNode]:
        """Find all classes that implement an interface."""
        implementations = []
        for edge in self.graph.edges:
            if edge.edge_type == EdgeType.IMPLEMENTS:
                target_node = self.graph.nodes.get(edge.target_id)
                if target_node and (target_node.name == interface_name or target_node.qualified_name == interface_name):
                    source_node = self.graph.nodes.get(edge.source_id)
                    if source_node:
                        implementations.append(source_node)
        return implementations
    
    def trace_execution_path(self, start_symbol: str, end_symbol: str) -> List[SymbolNode]:
        """Trace execution path between two symbols."""
        path_ids = self.graph.find_path(start_symbol, end_symbol)
        if path_ids:
            return [self.graph.nodes.get(id) for id in path_ids if id in self.graph.nodes]
        return []
```

## Performance Optimization

### Indexing Strategy

1. **Node Index**: Fast lookup by qualified_name
2. **Edge Index**: Fast traversal by source/target
3. **Type Index**: Filter by symbol type
4. **Repository Index**: Fast repository-level queries

### Caching Strategy

```python
class GraphCache:
    def __init__(self):
        self.cache = {}
        self.ttl = 3600  # 1 hour
    
    def get_graph(self, repository_id: str):
        if repository_id in self.cache:
            cached_time, graph = self.cache[repository_id]
            if time.time() - cached_time < self.ttl:
                return graph
        return None
    
    def set_graph(self, repository_id: str, graph: SymbolGraph):
        self.cache[repository_id] = (time.time(), graph)
```

### Query Optimization

1. **Pre-compute common paths**: Cache frequently used execution paths
2. **Batch queries**: Fetch all related nodes in single query
3. **Lazy loading**: Load graph sections on demand
4. **Materialized views**: Pre-compute complex graph queries

## Integration with Existing System

### During Indexing

```python
class IndexingPipeline:
    def index_repository(self, repository: Repository):
        # 1. Parse files with existing parsers
        files = self.parse_files(repository)
        
        # 2. Build Symbol Graph
        graph_builder = SymbolGraphBuilder(repository.id)
        symbol_graph = graph_builder.build(files)
        
        # 3. Persist Symbol Graph
        storage = SymbolGraphStorage(self.db)
        storage.save_graph(symbol_graph)
        
        # 4. Generate Repository Brain summaries
        brain_generator = RepositoryBrainGenerator(symbol_graph)
        summaries = brain_generator.generate_all()
        
        # 5. Extract workflows
        workflow_extractor = WorkflowExtractor(symbol_graph)
        workflows = workflow_extractor.extract_all()
        
        # 6. Store all intelligence
        self.store_intelligence(repository, symbol_graph, summaries, workflows)
```

### During Query

```python
class QueryEngine:
    def answer_question(self, repository_id: str, question: str):
        # 1. Route question
        intent = self.query_router.classify(question)
        
        # 2. Load intelligence
        graph = self.graph_storage.load_graph(repository_id)
        brain = self.brain_storage.load(repository_id)
        
        # 3. Route to appropriate intelligence source
        if intent == Intent.SYMBOL:
            answer = self.symbol_intelligence.answer(graph, question)
        elif intent == Intent.WORKFLOW:
            answer = self.workflow_intelligence.answer(graph, question)
        elif intent == Intent.ARCHITECTURE:
            answer = self.brain_intelligence.answer(brain, question)
        else:
            answer = self.hybrid_rag.answer(graph, brain, question)
        
        # 4. Add evidence
        evidence = self.evidence_engine.extract(answer, graph, brain)
        
        # 5. Calculate confidence
        confidence = self.confidence_calculator.calculate(evidence)
        
        # 6. Generate follow-ups
        followups = self.followup_generator.generate(question, answer, graph)
        
        return {
            "answer": answer,
            "evidence": evidence,
            "confidence": confidence,
            "follow_ups": followups
        }
```

## Success Metrics

- **Graph Coverage**: >95% of code symbols captured
- **Relationship Accuracy**: >90% of relationships correctly identified
- **Query Performance**: <500ms for common symbol queries
- **Answer Accuracy**: >95% of symbol questions answered correctly
- **Evidence Coverage**: 100% of answers have traceable evidence
