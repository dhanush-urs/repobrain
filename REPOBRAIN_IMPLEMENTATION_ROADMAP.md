# RepoBrain — Feature Implementation Roadmap

## Executive Summary

This document provides a prioritized roadmap for addressing the gaps identified in the Current State Analysis. Features are organized by implementation complexity and impact.

---

## Priority Matrix

| Priority | Feature | Impact | Effort | Status |
|----------|---------|--------|--------|--------|
| **P0** | Framework Detection Fix | High | Low | ⚠️ Inaccurate |
| **P0** | Circular Dependency Detection | High | Low | ❌ Missing |
| **P1** | Architecture Quality Scoring | High | Medium | ❌ Missing |
| **P1** | Risk Dashboard Enhancement | High | Medium | ⚠️ Basic |
| **P1** | Flow Analysis Upgrade | High | Medium | ⚠️ Partial |
| **P2** | Agent Autonomy | Medium | Medium | ⚠️ Partial |
| **P2** | Smart Stack Improvement | Medium | Low | ⚠️ Noisy |
| **P3** | Function-Level Call Graph | High | High | ❌ Missing |
| **P3** | API Flow Detection | High | High | ❌ Missing |
| **P3** | Auto-Documentation | Medium | Medium | ⚠️ Partial |

---

## Phase 1: Quick Wins (Weeks 1-2)

### P0-1: Framework Detection Accuracy Fix

**Current Problem**: False positives, weak confidence scoring

**Implementation Plan**:

#### Step 1: Create Framework Signature Database
```python
# apps/api/app/services/framework_signatures.py (NEW)
from typing import TypedDict, List
from dataclasses import dataclass

@dataclass
class FrameworkSignature:
    name: str
    category: str  # frontend, backend, testing, etc.
    required_files: List[str]
    required_dependencies: List[str]
    optional_dependencies: List[str]
    code_patterns: List[str]
    anti_patterns: List[str]  # Rules that disqualify
    min_confidence: float = 0.7

FRAMEWORK_SIGNATURES = {
    "react": FrameworkSignature(
        name="React",
        category="frontend",
        required_files=["package.json"],
        required_dependencies=["react"],
        optional_dependencies=["react-dom", "react-router", "next"],
        code_patterns=[
            r"import\s+React\s+from\s+['\"]react['\"]",
            r"import\s+\{?\s*useState\s*\}?\s+from\s+['\"]react['\"]",
            r"class\s+\w+\s+extends\s+(React\.)?Component",
            r"<[A-Z]\w*\s*/?>",  # JSX tags
        ],
        anti_patterns=[
            r"import\s+\{?\s*Vue\s*\}?\s+from\s+['\"]vue['\"]",  # Not Vue
        ],
        min_confidence=0.75
    ),
    "vue": FrameworkSignature(
        name="Vue.js",
        category="frontend",
        required_files=["package.json"],
        required_dependencies=["vue"],
        optional_dependencies=["vuex", "vue-router", "nuxt"],
        code_patterns=[
            r"import\s+\{?\s*Vue\s*\}?\s+from\s+['\"]vue['\"]",
            r"export\s+default\s+\{",
            r"data\s*\(\s*\)\s*\{",
            r"methods\s*:",
            r"@click\s*=",  # Vue directives
            r"v-if\s*=",
        ],
        anti_patterns=[],
        min_confidence=0.75
    ),
    "fastapi": FrameworkSignature(
        name="FastAPI",
        category="backend",
        required_files=[],
        required_dependencies=["fastapi"],
        optional_dependencies=["uvicorn", "pydantic", "sqlalchemy"],
        code_patterns=[
            r"from\s+fastapi\s+import\s+FastAPI",
            r"@app\.get\s*\(",
            r"@app\.post\s*\(",
            r"async\s+def\s+\w+\s*\(\s*[^)]*:\s*Request",
        ],
        anti_patterns=[],
        min_confidence=0.8
    ),
    "django": FrameworkSignature(
        name="Django",
        category="backend",
        required_files=["manage.py"],
        required_dependencies=["django"],
        optional_dependencies=["djangorestframework", "celery"],
        code_patterns=[
            r"from\s+django\.http\s+import\s+HttpResponse",
            r"class\s+\w+\(views\.",
            r"from\s+django\.db\s+import\s+models",
            r"INSTALLED_APPS\s*=",
        ],
        anti_patterns=[],
        min_confidence=0.8
    ),
    # Add 20+ more frameworks...
}
```

#### Step 2: Update Archetype Service
```python
# apps/api/app/services/archetype_service.py (ENHANCEMENT)

class ArchetypeService:
    def __init__(self, db: Session):
        self.db = db
        from app.services.framework_signatures import FRAMEWORK_SIGNATURES
        self.signatures = FRAMEWORK_SIGNATURES
    
    def detect_frameworks(self, repository_id: str) -> dict:
        """Enhanced framework detection with confidence scoring."""
        signals = self._extract_signals(repository_id)
        
        detected = []
        for fw_name, signature in self.signatures.items():
            score = self._score_framework(signals, signature)
            
            if score >= signature.min_confidence:
                confidence = self._calculate_confidence(score, signature)
                detected.append({
                    "name": signature.name,
                    "category": signature.category,
                    "confidence": confidence,
                    "score": round(score, 2),
                    "evidence": self._gather_evidence(signals, signature)
                })
        
        # Sort by confidence
        detected.sort(key=lambda x: x["confidence"], reverse=True)
        
        return {
            "frameworks": detected,
            "primary_framework": detected[0]["name"] if detected else None,
            "total_detected": len(detected)
        }
    
    def _score_framework(self, signals: dict, sig: FrameworkSignature) -> float:
        """Calculate framework match score."""
        score = 0.0
        max_score = 0.0
        
        # Required dependencies (heavy weight)
        for dep in sig.required_dependencies:
            max_score += 2.0
            if dep in signals.get("dependencies", []):
                score += 2.0
        
        # Optional dependencies (medium weight)
        for dep in sig.optional_dependencies:
            max_score += 1.0
            if dep in signals.get("dependencies", []):
                score += 1.0
        
        # Code patterns (medium weight)
        for pattern in sig.code_patterns:
            max_score += 1.0
            if any(re.search(pattern, content, re.IGNORECASE) 
                   for content in signals.get("file_contents", [])[:50]):
                score += 1.0
        
        # Anti-patterns (disqualifier)
        for pattern in sig.anti_patterns:
            if any(re.search(pattern, content, re.IGNORECASE) 
                   for content in signals.get("file_contents", [])[:50]):
                return 0.0  # Disqualify
        
        # Required files (light weight)
        for file in sig.required_files:
            max_score += 0.5
            if any(file in f["path"] for f in signals.get("files", [])):
                score += 0.5
        
        return score / max_score if max_score > 0 else 0.0
    
    def _calculate_confidence(self, score: float, sig: FrameworkSignature) -> str:
        """Convert score to confidence label."""
        if score >= 0.9:
            return "very_high"
        elif score >= 0.8:
            return "high"
        elif score >= sig.min_confidence:
            return "medium"
        else:
            return "low"
```

#### Step 3: Add API Endpoint
```python
# apps/api/app/api/v1/intelligence.py (ADD)

@router.get("/{repo_id}/frameworks")
def get_frameworks(repo_id: str, db: Session = Depends(get_db)):
    """Get detected frameworks with confidence scores."""
    service = ArchetypeService(db)
    result = service.detect_frameworks(repo_id)
    return result
```

**Testing**:
```python
# tests/test_framework_detection.py
def test_react_detection():
    # Index a known React repo
    # Verify react detected with high confidence
    # Verify vue NOT detected
    
def test_false_positive_reduction():
    # Index repos without framework X
    # Verify framework X not detected
```

**Estimated Effort**: 3-4 days

---

### P0-2: Circular Dependency Detection

**Current Problem**: No explicit cycle detection

**Implementation Plan**:

#### Step 1: Create Cycle Detector
```python
# apps/api/app/graph/cycle_detector.py (NEW)
from typing import List, Set, Dict, Tuple
from collections import defaultdict

class CycleDetector:
    """Detect circular dependencies in repository graph."""
    
    def __init__(self, neo4j_session):
        self.session = neo4j_session
    
    def find_all_cycles(self, repository_id: str, max_length: int = 10) -> List[Dict]:
        """
        Find all circular dependencies up to max_length.
        
        Returns:
            [
                {
                    "cycle": ["file_a.py", "file_b.py", "file_c.py", "file_a.py"],
                    "length": 3,
                    "severity": "high",
                    "files_involved": [...],
                    "recommendation": "..."
                }
            ]
        """
        # Build adjacency list from Neo4j
        graph = self._build_dependency_graph(repository_id)
        
        # Find cycles using DFS
        cycles = []
        visited = set()
        rec_stack = set()
        
        for node in graph:
            if node not in visited:
                self._dfs_find_cycles(
                    node, graph, visited, rec_stack, [], cycles, max_length
                )
        
        # Deduplicate and rank cycles
        unique_cycles = self._deduplicate_cycles(cycles)
        ranked = self._rank_cycles(unique_cycles)
        
        return ranked
    
    def _build_dependency_graph(self, repo_id: str) -> Dict[str, List[str]]:
        """Build adjacency list from Neo4j."""
        query = """
        MATCH (f:File {repository_id: $repo_id})-[d:DEPENDS_ON]->(t:File)
        RETURN f.path as source, t.path as target
        """
        results = self.session.run(query, repo_id=repo_id)
        
        graph = defaultdict(list)
        for record in results:
            graph[record["source"]].append(record["target"])
        
        return graph
    
    def _dfs_find_cycles(
        self, node: str, graph: Dict, visited: Set, 
        rec_stack: Set, path: List, cycles: List, max_length: int
    ):
        """DFS to find cycles."""
        visited.add(node)
        rec_stack.add(node)
        path.append(node)
        
        for neighbor in graph.get(node, []):
            if neighbor not in visited:
                if len(path) < max_length:
                    self._dfs_find_cycles(
                        neighbor, graph, visited, rec_stack, path, cycles, max_length
                    )
            elif neighbor in rec_stack:
                # Found cycle
                cycle_start = path.index(neighbor)
                cycle = path[cycle_start:] + [neighbor]
                
                if len(cycle) - 1 <= max_length:  # -1 because of closing node
                    cycles.append(cycle)
        
        path.pop()
        rec_stack.remove(node)
    
    def _deduplicate_cycles(self, cycles: List[List[str]]) -> List[List[str]]:
        """Remove duplicate cycles (same nodes, different rotation)."""
        seen = set()
        unique = []
        
        for cycle in cycles:
            # Normalize: start from smallest element
            normalized = tuple(sorted(cycle[:-1]))  # Exclude closing node
            if normalized not in seen:
                seen.add(normalized)
                unique.append(cycle)
        
        return unique
    
    def _rank_cycles(self, cycles: List[List[str]]) -> List[Dict]:
        """Rank cycles by severity."""
        ranked = []
        
        for cycle in cycles:
            length = len(cycle) - 1
            
            # Severity based on length and file types
            severity = "low"
            if length == 2:
                severity = "critical"  # Direct mutual dependency
            elif length <= 4:
                severity = "high"
            elif length <= 6:
                severity = "medium"
            
            # Check if involves core files
            involves_core = any(
                any(keyword in f.lower() for keyword in ["core", "main", "app", "index"])
                for f in cycle
            )
            if involves_core and severity == "medium":
                severity = "high"
            
            ranked.append({
                "cycle": cycle,
                "length": length,
                "severity": severity,
                "files_involved": list(set(cycle[:-1])),  # Unique files
                "recommendation": self._generate_recommendation(cycle, severity)
            })
        
        # Sort by severity
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        ranked.sort(key=lambda x: (severity_order[x["severity"]], x["length"]))
        
        return ranked
    
    def _generate_recommendation(self, cycle: List[str], severity: str) -> str:
        """Generate remediation recommendation."""
        if severity == "critical":
            return (
                f"Critical: {cycle[0]} and {cycle[1]} have a direct mutual dependency. "
                "Consider extracting shared logic into a separate module."
            )
        elif severity == "high":
            return (
                f"High priority: Break this {len(cycle)-1}-file cycle by introducing "
                "an abstraction layer or using dependency injection."
            )
        else:
            return (
                f"Consider refactoring this {len(cycle)-1}-file cycle to improve "
                "modularity and reduce coupling."
            )
```

#### Step 2: Add API Endpoint
```python
# apps/api/app/api/v1/graph.py (ADD)

@router.get("/{repo_id}/cycles")
def find_circular_dependencies(
    repo_id: str,
    max_length: int = 10,
    db: Session = Depends(get_db)
):
    """Find all circular dependencies."""
    from app.graph.neo4j_client import get_neo4j_session
    from app.graph.cycle_detector import CycleDetector
    
    session = get_neo4j_session()
    detector = CycleDetector(session)
    
    cycles = detector.find_all_cycles(repo_id, max_length)
    
    return {
        "total_cycles": len(cycles),
        "critical": len([c for c in cycles if c["severity"] == "critical"]),
        "high": len([c for c in cycles if c["severity"] == "high"]),
        "medium": len([c for c in cycles if c["severity"] == "medium"]),
        "low": len([c for c in cycles if c["severity"] == "low"]),
        "cycles": cycles
    }
```

#### Step 3: Add Frontend Visualization
```typescript
// apps/web/components/repo/CircularDependencies.tsx (NEW)
import { useQuery } from "@tanstack/react-query";

export function CircularDependencies({ repoId }: { repoId: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ['cycles', repoId],
    queryFn: () => fetch(`/api/v1/graph/${repoId}/cycles`).then(r => r.json())
  });

  if (isLoading) return <Skeleton />;
  if (!data || data.total_cycles === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Circular Dependencies</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center gap-2 text-green-600">
            <CheckCircle size={20} />
            <span>No circular dependencies detected</span>
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          Circular Dependencies ({data.total_cycles})
        </CardTitle>
      </CardHeader>
      <CardContent>
        <div className="space-y-4">
          {data.cycles.map((cycle, idx) => (
            <CycleItem key={idx} cycle={cycle} />
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function CycleItem({ cycle }: { cycle: any }) {
  const severityColors = {
    critical: "bg-red-100 border-red-500",
    high: "bg-orange-100 border-orange-500",
    medium: "bg-yellow-100 border-yellow-500",
    low: "bg-blue-100 border-blue-500"
  };

  return (
    <div className={`p-4 rounded border-l-4 ${severityColors[cycle.severity]}`}>
      <div className="flex justify-between items-start">
        <div>
          <span className="text-xs font-bold uppercase">{cycle.severity}</span>
          <p className="font-mono text-sm mt-1">
            {cycle.cycle.join(" → ")}
          </p>
        </div>
        <Badge>{cycle.length} files</Badge>
      </div>
      <p className="text-sm text-gray-600 mt-2">{cycle.recommendation}</p>
    </div>
  );
}
```

**Testing**:
```python
# tests/test_cycle_detection.py
def test_direct_mutual_dependency():
    # Create A → B → A cycle
    # Verify detected as critical
    
def test_longer_cycle():
    # Create A → B → C → D → A cycle
    # Verify detected and ranked correctly
```

**Estimated Effort**: 2-3 days

---

## Phase 2: Core Enhancements (Weeks 3-6)

### P1-1: Architecture Quality Scoring

**Status**: ❌ Missing  
**Impact**: High  
**Effort**: Medium (2 weeks)

**Implementation**:
```python
# apps/api/app/services/architecture_scorer.py (NEW)

from dataclasses import dataclass
from typing import List

@dataclass
class ArchitectureScore:
    overall: float  # 0-10
    modularity: float
    coupling: float
    cohesion: float
    layer_separation: float
    dependency_depth: float
    circular_deps: float
    test_coverage: float
    strengths: List[str]
    weaknesses: List[str]
    recommendations: List[str]

class ArchitectureScorer:
    def calculate_score(self, repo_id: str, db: Session) -> ArchitectureScore:
        # Gather metrics
        metrics = self._gather_metrics(repo_id, db)
        
        # Calculate component scores
        modularity = self._score_modularity(metrics)
        coupling = self._score_coupling(metrics)
        cohesion = self._score_cohesion(metrics)
        layer_sep = self._score_layer_separation(metrics)
        dep_depth = self._score_dependency_depth(metrics)
        circ_deps = self._score_circular_deps(metrics)
        test_cov = self._score_test_coverage(metrics)
        
        # Weighted average
        weights = {
            "modularity": 0.20,
            "coupling": 0.20,
            "cohesion": 0.15,
            "layer_separation": 0.15,
            "dependency_depth": 0.10,
            "circular_deps": 0.10,
            "test_coverage": 0.10
        }
        
        overall = (
            modularity * weights["modularity"] +
            coupling * weights["coupling"] +
            cohesion * weights["cohesion"] +
            layer_sep * weights["layer_separation"] +
            dep_depth * weights["dependency_depth"] +
            circ_deps * weights["circular_deps"] +
            test_cov * weights["test_coverage"]
        )
        
        # Generate insights
        strengths, weaknesses = self._generate_insights(metrics)
        recommendations = self._generate_recommendations(metrics)
        
        return ArchitectureScore(
            overall=round(overall, 1),
            modularity=round(modularity, 1),
            coupling=round(coupling, 1),
            cohesion=round(cohesion, 1),
            layer_separation=round(layer_sep, 1),
            dependency_depth=round(dep_depth, 1),
            circular_deps=round(circ_deps, 1),
            test_coverage=round(test_cov, 1),
            strengths=strengths,
            weaknesses=weaknesses,
            recommendations=recommendations
        )
```

**Estimated Effort**: 2 weeks

---

### P1-2: Flow Analysis Upgrade

**Status**: ⚠️ Partial (dependency flow only)  
**Impact**: High  
**Effort**: Medium (2-3 weeks)

**Goal**: Detect runtime execution flows, not just file dependencies

**Implementation**:
```python
# apps/api/app/services/api_flow_detector.py (NEW)

class APIFlowDetector:
    def detect_api_flows(self, repo_id: str, db: Session) -> List[APIFlow]:
        """
        Detect API endpoint execution flows.
        
        Example output:
        POST /login
          ↓
        AuthController.login()
          ↓
        AuthService.authenticate()
          ↓
        UserRepository.findByEmail()
          ↓
        PostgreSQL: SELECT * FROM users
          ↓
        JWT.generate()
          ↓
        Response: { token: "..." }
        """
        # 1. Find route definitions
        routes = self._extract_routes(repo_id, db)
        
        # 2. For each route, trace execution
        flows = []
        for route in routes:
            flow = self._trace_route(route, db)
            flows.append(flow)
        
        return flows
    
    def _extract_routes(self, repo_id: str, db: Session) -> List[Route]:
        """Extract HTTP route definitions."""
        routes = []
        
        # FastAPI patterns
        fastapi_routes = self._find_fastapi_routes(repo_id, db)
        routes.extend(fastapi_routes)
        
        # Express.js patterns
        express_routes = self._find_express_routes(repo_id, db)
        routes.extend(express_routes)
        
        # Django patterns
        django_routes = self._find_django_routes(repo_id, db)
        routes.extend(django_routes)
        
        return routes
    
    def _trace_route(self, route: Route, db: Session) -> APIFlow:
        """Trace execution path for a route."""
        path = [route]
        
        # Start from controller/handler
        current = route.handler
        
        # Follow call chain
        depth = 0
        while current and depth < 10:
            callees = self._find_callees(current, db)
            
            # Pick most likely callee (by name/import analysis)
            if callees:
                next_node = self._select_primary_callee(callees, current)
                path.append(next_node)
                current = next_node
            else:
                break
            
            depth += 1
        
        # Identify database queries
        db_queries = self._find_database_calls(path, db)
        
        # Identify auth operations
        auth_ops = self._find_auth_operations(path, db)
        
        return APIFlow(
            route=route,
            path=path,
            database_queries=db_queries,
            auth_operations=auth_ops,
            estimated_confidence=self._calculate_confidence(path)
        )
```

**Estimated Effort**: 2-3 weeks

---

### P1-3: Risk Dashboard Enhancement

**Status**: ⚠️ Basic  
**Impact**: High  
**Effort**: Medium (1-2 weeks)

**Implementation**:
```python
# apps/api/app/services/risk_service.py (ENHANCEMENT)

class RiskAnalyzer:
    def analyze_risks(self, repo_id: str, db: Session) -> RiskReport:
        risks = []
        
        # HIGH severity
        circular_deps = self._find_critical_circular_deps(repo_id, db)
        for cycle in circular_deps:
            risks.append(Risk(
                severity="HIGH",
                category="Architecture",
                title="Critical Circular Dependency",
                description=f"{cycle['cycle']}",
                affected_files=cycle['files'],
                remediation="Extract shared module"
            ))
        
        god_classes = self._find_god_classes(repo_id, db)
        for gc in god_classes:
            risks.append(Risk(
                severity="HIGH",
                category="Design",
                title="God Class Detected",
                description=f"{gc['name']} has {gc['method_count']} methods",
                affected_files=[gc['file']],
                remediation="Split into smaller classes"
            ))
        
        # MEDIUM severity
        overloaded_services = self._find_overloaded_services(repo_id, db)
        for svc in overloaded_services:
            risks.append(Risk(
                severity="MEDIUM",
                category="Architecture",
                title="Overloaded Service",
                description=f"{svc['name']} handles too many responsibilities",
                affected_files=[svc['file']],
                remediation="Apply Single Responsibility Principle"
            ))
        
        missing_tests = self._find_untested_critical_files(repo_id, db)
        for f in missing_tests:
            risks.append(Risk(
                severity="MEDIUM",
                category="Testing",
                title="Missing Test Coverage",
                description=f"Critical file {f['path']} has no tests",
                affected_files=[f['path']],
                remediation="Add unit tests"
            ))
        
        # LOW severity
        unused_deps = self._find_unused_dependencies(repo_id, db)
        for dep in unused_deps:
            risks.append(Risk(
                severity="LOW",
                category="Dependencies",
                title="Unused Dependency",
                description=f"{dep['name']} appears unused",
                affected_files=["package.json" if "npm" in dep else "requirements.txt"],
                remediation="Remove from dependencies"
            ))
        
        return RiskReport(
            total_risks=len(risks),
            high=len([r for r in risks if r.severity == "HIGH"]),
            medium=len([r for r in risks if r.severity == "MEDIUM"]),
            low=len([r for r in risks if r.severity == "LOW"]),
            risks=risks
        )
```

**Estimated Effort**: 1-2 weeks

---

## Phase 3: Advanced Features (Weeks 7-14)

### P3-1: Function-Level Call Graph

**Status**: ❌ Missing  
**Impact**: High  
**Effort**: High (4 weeks)

**Implementation Requirements**:
1. Extend AST parsers to extract function calls
2. Build function-level graph in Neo4j
3. Add function-level impact analysis
4. Update visualization components

**Estimated Effort**: 4 weeks

---

### P3-2: API Flow Detection

**Status**: ❌ Missing  
**Impact**: High  
**Effort**: High (3-4 weeks)

See P1-2 above for initial implementation. Full version includes:
- Authentication flow mapping
- Middleware chain detection
- Error handling paths
- Async operation tracking

**Estimated Effort**: 3-4 weeks

---

### P3-3: Automatic Documentation Generation

**Status**: ⚠️ Partial  
**Impact**: Medium  
**Effort**: Medium (2-3 weeks)

**Implementation**:
```python
# apps/api/app/agents/documentation_agent.py (ENHANCEMENT)

class DocumentationAgent:
    def generate_full_docs(self, repo_id: str, db: Session) -> DocumentationSet:
        return DocumentationSet(
            architecture_doc=self._generate_architecture_doc(repo_id, db),
            module_docs=self._generate_module_docs(repo_id, db),
            api_reference=self._generate_api_reference(repo_id, db),
            onboarding_guide=self._generate_onboarding_guide(repo_id, db),
            readme_sections=self._generate_readme_sections(repo_id, db)
        )
    
    def _generate_architecture_doc(self, repo_id: str, db: Session) -> str:
        """Generate comprehensive architecture documentation."""
        # Use LLM with context from architecture analysis
        context = self._gather_architecture_context(repo_id, db)
        
        prompt = f"""
        Generate comprehensive architecture documentation including:
        - System overview
        - Component diagram (Mermaid format)
        - Data flow description
        - Technology stack
        - Deployment architecture
        
        Context: {context}
        """
        
        return self.llm.generate(prompt)
```

**Estimated Effort**: 2-3 weeks

---

## Testing Strategy

### Unit Tests
```bash
# Add to test suite
tests/test_framework_detection.py
tests/test_cycle_detector.py
tests/test_architecture_scorer.py
tests/test_api_flow_detector.py
tests/test_risk_analyzer.py
tests/test_function_call_graph.py
```

### Integration Tests
```bash
tests/integration/test_full_ingestion_pipeline.py
tests/integration/test_graph_generation.py
tests/integration/test_agent_orchestration.py
```

### E2E Tests
```bash
tests/e2e/test_repository_analysis.py
tests/e2e/test_graph_visualization.py
tests/e2e/test_ask_repo.py
```

---

## Success Metrics

### Phase 1 (Weeks 1-2)
- [ ] Framework detection accuracy > 90%
- [ ] All circular dependencies detected
- [ ] Zero false positives on cycle detection

### Phase 2 (Weeks 3-6)
- [ ] Architecture score correlates with manual review (r > 0.8)
- [ ] Runtime flows detected for 80% of endpoints
- [ ] Risk dashboard identifies top 10 risks accurately

### Phase 3 (Weeks 7-14)
- [ ] Function-level graph built for Python/JS repos
- [ ] API flows include DB queries and auth operations
- [ ] Auto-generated docs rated useful by developers (>4/5)

---

## Resource Requirements

### Development Team
- 2 Backend Engineers (Python/FastAPI)
- 1 Frontend Engineer (React/TypeScript)
- 1 QA Engineer

### Infrastructure
- Neo4j instance (already available)
- Additional storage for function-level graphs (~2x current)
- Increased Celery worker capacity for heavier analysis

### Timeline Summary
- **Phase 1**: 2 weeks (quick wins)
- **Phase 2**: 4 weeks (core enhancements)
- **Phase 3**: 8 weeks (advanced features)
- **Total**: 14 weeks to 9.5/10 system

---

*Generated from RepoBrain Current State Analysis*
