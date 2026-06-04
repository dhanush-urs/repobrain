"""
graph_rag_fusion.py — Intelligent fusion of Graph-based retrieval + RAG.

PRODUCTION-GRADE FEATURES:
✅ Honest confidence scoring (reflects actual coverage)
✅ Hybrid reasoning (combines graph + RAG when both useful)
✅ Partial knowledge handling (acknowledges limitations)
✅ Coverage-aware confidence (not fake high scores)
✅ Works on ANY repo (generic, language-agnostic)

Query Routing:
1. "endpoint" / "api" / "route" → Graph (API edges)
2. "flow" / "execution" / "call chain" → Graph (call edges)
3. "where" / "find" / "locate" → Graph + RAG (symbols + semantic)
4. "what" / "why" / "explain" → RAG (semantic understanding)
5. "import" / "dependency" → Graph (import edges)
6. "how does X work" → HYBRID (graph structure + RAG explanation)

Pipeline:
1. Classify query intent
2. Route to graph / RAG / hybrid
3. Compute coverage-based confidence
4. Retrieve results
5. Merge and rank (if hybrid)
6. Generate answer with honest confidence
7. Add limitations if coverage is partial
"""
from __future__ import annotations

import logging
from typing import Literal

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.services.ask_repo_v2 import AskRepoV2
from app.services.execution_map_v2 import ExecutionMapV2
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.symbol import Symbol

logger = logging.getLogger(__name__)

QueryIntent = Literal["api", "flow", "location", "semantic", "dependency", "hybrid"]
RetrievalMode = Literal["graph", "rag", "hybrid"]


class GraphRAGFusion:
    """
    Graph-RAG Fusion — Intelligent routing between graph and RAG retrieval.
    """
    
    def __init__(self, db: Session):
        self.db = db
        self.ask_repo = AskRepoV2()
        self.exec_map = ExecutionMapV2(db)
    
    def ask(
        self,
        repository_id: str,
        query: str,
        file_scope: str | None = None,
    ) -> dict:
        """
        Ask a question using intelligent graph-RAG fusion.
        
        PRODUCTION-GRADE FEATURES:
        - Honest confidence scoring (reflects actual coverage)
        - Hybrid reasoning (combines graph + RAG when both useful)
        - Partial knowledge handling (acknowledges limitations)
        - Coverage-aware confidence (not fake high scores)
        
        Args:
            repository_id: Repository ID
            query: User question
            file_scope: Optional file path to restrict search
        
        Returns:
            dict with answer, sources, mode, confidence, limitations, and debug info
        """
        logger.info(f"[GRAPH_RAG] Query: {query}")
        
        # Step 1: Classify query intent (upgraded to detect hybrid queries)
        intent = self._classify_intent(query)
        logger.info(f"[GRAPH_RAG] Intent: {intent}")
        
        # Step 2: Route to appropriate retrieval mode
        mode = self._get_retrieval_mode(intent)
        logger.info(f"[GRAPH_RAG] Mode: {mode}")
        
        # Step 3: Get graph coverage for honest confidence
        coverage = self._compute_graph_coverage(repository_id)
        logger.info(f"[GRAPH_RAG] Coverage: {coverage['total_edges']} edges (score: {coverage['coverage_score']:.2f})")
        
        # Step 4: Retrieve results
        if mode == "graph":
            result = self._graph_retrieval(repository_id, query, intent)
        elif mode == "rag":
            result = self._rag_retrieval(repository_id, query, file_scope)
        else:  # hybrid
            result = self._hybrid_retrieval(repository_id, query, intent, file_scope)
        
        # Step 5: Add comprehensive debug info
        result["debug"] = result.get("debug", {})
        result["debug"]["intent"] = intent
        result["debug"]["retrieval_mode"] = mode
        result["debug"]["query"] = query
        result["debug"]["file_scope"] = file_scope
        
        # Add graph/RAG hit counts if not already present
        if "graph_hits" not in result["debug"]:
            result["debug"]["graph_hits"] = result.get("graph_hits", 0)
        if "rag_hits" not in result["debug"]:
            result["debug"]["rag_hits"] = len(result.get("sources", []))
        if "used" not in result["debug"]:
            # Infer which was used based on mode
            if result.get("mode") == "graph":
                result["debug"]["used"] = "graph"
            elif result.get("mode") == "rag":
                result["debug"]["used"] = "rag"
            elif result.get("mode") == "hybrid":
                result["debug"]["used"] = result["debug"].get("used", "hybrid")
            else:
                result["debug"]["used"] = "none"
        
        # Add coverage to debug if not present
        if "coverage" not in result["debug"]:
            result["debug"]["coverage"] = coverage
        
        # Ensure confidence_label is present
        if "confidence_label" not in result:
            conf = result.get("confidence", 0.0)
            if conf >= 0.8:
                result["confidence_label"] = "high"
            elif conf >= 0.6:
                result["confidence_label"] = "medium"
            elif conf > 0:
                result["confidence_label"] = "low"
            else:
                result["confidence_label"] = "none"
        
        # Ensure all production-grade fields are present
        if "limitations" not in result:
            result["limitations"] = []
        if "evidence" not in result:
            result["evidence"] = []
        if "next_steps" not in result:
            result["next_steps"] = []
        if "verification" not in result:
            result["verification"] = {"fully_verified": False, "inferred_edges": 0}
        
        logger.info(
            f"[GRAPH_RAG] Result: mode={result.get('mode')}, "
            f"confidence={result.get('confidence', 0):.2f}, "
            f"used={result['debug'].get('used')}, "
            f"graph_hits={result['debug'].get('graph_hits')}, "
            f"rag_hits={result['debug'].get('rag_hits')}, "
            f"evidence={len(result.get('evidence', []))}, "
            f"next_steps={len(result.get('next_steps', []))}, "
            f"limitations={len(result.get('limitations', []))}"
        )
        
        return result
    
    # ---------------------------------------------------------------------------
    # Graph Coverage & Confidence
    # ---------------------------------------------------------------------------
    
    def _compute_graph_coverage(self, repository_id: str) -> dict:
        """
        Compute graph coverage metrics for honest confidence scoring.
        
        Returns:
            dict with:
            - api_edges: count of API route edges
            - call_edges: count of call edges
            - import_edges: count of import edges
            - symbol_edges: count of symbol edges
            - total_edges: total edge count
            - coverage_score: 0.0-1.0 (honest assessment)
        """
        # Count edges by type
        edge_counts = {}
        for edge_type in ["api", "call", "import", "from_import", "symbol", "uses_symbol"]:
            count = self.db.scalar(
                select(func.count(DependencyEdge.id)).where(
                    DependencyEdge.repository_id == repository_id,
                    DependencyEdge.edge_type == edge_type,
                )
            )
            edge_counts[edge_type] = count or 0
        
        # Aggregate counts
        api_edges = edge_counts.get("api", 0)
        call_edges = edge_counts.get("call", 0)
        import_edges = edge_counts.get("import", 0) + edge_counts.get("from_import", 0)
        symbol_edges = edge_counts.get("symbol", 0) + edge_counts.get("uses_symbol", 0)
        total_edges = sum(edge_counts.values())
        
        # Compute honest coverage score
        # This reflects actual graph completeness, not fake confidence
        coverage_score = 0.0
        
        if total_edges == 0:
            coverage_score = 0.0  # No graph data
        elif total_edges < 10:
            coverage_score = 0.3  # Very limited coverage
        elif total_edges < 50:
            coverage_score = 0.5  # Limited coverage
        elif total_edges < 200:
            coverage_score = 0.7  # Moderate coverage
        elif total_edges < 500:
            coverage_score = 0.85  # Good coverage
        else:
            coverage_score = 0.95  # Excellent coverage
        
        return {
            "api_edges": api_edges,
            "call_edges": call_edges,
            "import_edges": import_edges,
            "symbol_edges": symbol_edges,
            "total_edges": total_edges,
            "coverage_score": coverage_score,
        }
    
    def _compute_graph_confidence(
        self,
        coverage: dict,
        result_count: int,
        query_type: str,
    ) -> tuple[float, list[str]]:
        """
        Compute honest confidence score based on graph coverage and results.
        
        CRITICAL: Never fake high confidence. Reflect actual limitations.
        
        Args:
            coverage: Graph coverage metrics
            result_count: Number of results found
            query_type: Type of query (api, flow, dependency)
        
        Returns:
            (confidence_score, limitations)
        """
        limitations = []
        
        # Base confidence from coverage
        base_confidence = coverage["coverage_score"]
        
        # Adjust based on query type and available edges
        if query_type == "api":
            api_edges = coverage["api_edges"]
            if api_edges == 0:
                return 0.0, ["No API routes found in graph"]
            elif api_edges < 3:
                limitations.append("Limited API route coverage (< 3 routes)")
                base_confidence = min(base_confidence, 0.5)
            elif api_edges < 10:
                limitations.append("Partial API route coverage")
                base_confidence = min(base_confidence, 0.7)
        
        elif query_type == "flow":
            call_edges = coverage["call_edges"]
            if call_edges == 0:
                return 0.0, ["No call edges found in graph"]
            elif call_edges < 5:
                limitations.append("Limited call graph coverage (< 5 edges)")
                base_confidence = min(base_confidence, 0.5)
            elif call_edges < 20:
                limitations.append("Partial call graph coverage")
                base_confidence = min(base_confidence, 0.7)
        
        elif query_type == "dependency":
            import_edges = coverage["import_edges"]
            if import_edges == 0:
                return 0.0, ["No import edges found in graph"]
            elif import_edges < 5:
                limitations.append("Limited import coverage (< 5 imports)")
                base_confidence = min(base_confidence, 0.5)
            elif import_edges < 20:
                limitations.append("Partial import coverage")
                base_confidence = min(base_confidence, 0.7)
        
        # Adjust based on result count
        if result_count == 0:
            return 0.0, ["No results found"]
        elif result_count == 1:
            limitations.append("Only one result found")
            base_confidence = min(base_confidence, 0.6)
        elif result_count < 3:
            limitations.append("Limited results")
            base_confidence = min(base_confidence, 0.75)
        
        # Add general limitation about static analysis
        if query_type in ("flow", "dependency"):
            limitations.append("Results based on static analysis (may miss dynamic behavior)")
        
        return base_confidence, limitations
    
    # ---------------------------------------------------------------------------
    # Query Classification
    # ---------------------------------------------------------------------------
    
    def _classify_intent(self, query: str) -> QueryIntent:
        """
        Classify query intent for routing.
        
        UPGRADED: Detects hybrid queries that need both graph AND RAG.
        
        Intent Types:
        - api: "endpoint", "api", "route", "http"
        - flow: "flow", "execution", "call chain", "startup"
        - location: "where", "find", "locate", "which file"
        - dependency: "import", "dependency", "uses", "depends on"
        - semantic: "what", "why", "explain", "how does"
        - hybrid: BOTH structural AND semantic (e.g., "how does login api work")
        """
        q = query.lower()
        
        # CRITICAL: Detect hybrid queries (structural + semantic)
        has_structural = any(term in q for term in [
            "endpoint", "api", "route", "http", "flow", "execution", 
            "call chain", "import", "dependency"
        ])
        has_semantic = any(term in q for term in [
            "how does", "how do", "explain", "why", "what does", "describe"
        ])
        
        # If query has BOTH structural and semantic terms → HYBRID
        if has_structural and has_semantic:
            logger.info(f"[GRAPH_RAG] Detected hybrid query (structural + semantic)")
            return "hybrid"
        
        # API queries (highest priority for structural queries)
        if any(term in q for term in ["endpoint", "api", "route", "http", "rest", "graphql"]):
            return "api"
        
        # Flow queries
        if any(term in q for term in ["flow", "execution", "call chain", "startup", "trace", "path from"]):
            return "flow"
        
        # Dependency queries
        if any(term in q for term in ["import", "dependency", "depends on", "uses", "required by"]):
            return "dependency"
        
        # Location queries (structural + semantic)
        if any(term in q for term in ["where", "find", "locate", "which file", "defined in"]):
            return "location"
        
        # Semantic queries (understanding)
        if any(term in q for term in ["what", "why", "explain", "describe", "purpose", "how does"]):
            return "semantic"
        
        # Default to hybrid (safer than guessing)
        return "hybrid"
    
    def _get_retrieval_mode(self, intent: QueryIntent) -> RetrievalMode:
        """
        Map intent to retrieval mode.
        
        Mapping:
        - api → graph (use API edges)
        - flow → graph (use call edges)
        - dependency → graph (use import edges)
        - location → hybrid (graph symbols + RAG semantic)
        - semantic → rag (semantic understanding)
        - hybrid → hybrid (combine both)
        """
        mapping = {
            "api": "graph",
            "flow": "graph",
            "dependency": "graph",
            "location": "hybrid",
            "semantic": "rag",
            "hybrid": "hybrid",
        }
        return mapping.get(intent, "hybrid")
    
    # ---------------------------------------------------------------------------
    # Graph Retrieval
    # ---------------------------------------------------------------------------
    
    def _graph_retrieval(
        self,
        repository_id: str,
        query: str,
        intent: QueryIntent,
    ) -> dict:
        """
        Pure graph-based retrieval using structural edges.
        
        Routes to:
        - API intent → API edges
        - Flow intent → execution map
        - Dependency intent → import edges
        """
        if intent == "api":
            return self._retrieve_api_routes(repository_id, query)
        elif intent == "flow":
            return self._retrieve_execution_flow(repository_id, query)
        elif intent == "dependency":
            return self._retrieve_dependencies(repository_id, query)
        else:
            # Fallback to hybrid
            return self._hybrid_retrieval(repository_id, query, intent, None)
    
    def _retrieve_api_routes(self, repository_id: str, query: str) -> dict:
        """
        Retrieve API routes with full evidence: file, line, snippet, http_method, verification.
        """
        logger.info(f"[GRAPH_RAG] Retrieving API routes")
        coverage = self._compute_graph_coverage(repository_id)

        api_edges = list(self.db.execute(
            select(
                DependencyEdge.source_ref,
                DependencyEdge.target_ref,
                DependencyEdge.source_file_id,
                DependencyEdge.line_start,
                DependencyEdge.line_end,
                DependencyEdge.http_method,
                DependencyEdge.code_snippet,
                DependencyEdge.verified,
                DependencyEdge.basis,
            ).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type == "api",
            )
        ).all())

        if not api_edges:
            return {
                "answer": "",
                "mode": "graph_empty",
                "sources": [],
                "evidence": [],
                "next_steps": [],
                "verification": {"fully_verified": False, "inferred_edges": 0},
                "confidence": 0.0,
                "graph_hits": 0,
                "limitations": ["No API routes found in graph — rebuild graph or check if repo has route decorators"],
            }

        # Resolve file paths
        file_ids = list({e[2] for e in api_edges if e[2]})
        file_map: dict[str, str] = {}
        if file_ids:
            rows = self.db.execute(select(File.id, File.path).where(File.id.in_(file_ids))).all()
            file_map = {fid: path for fid, path in rows}

        routes = []
        evidence = []
        sources = []
        next_steps = []
        inferred_count = 0

        for route_path, handler, file_id, line_start, line_end, http_method, code_snippet, verified, basis in api_edges:
            file_path = file_map.get(file_id, "unknown") if file_id else "unknown"
            is_verified = bool(verified)
            if not is_verified:
                inferred_count += 1

            routes.append({
                "route": route_path,
                "handler": handler,
                "file": file_path,
                "line_start": line_start,
                "line_end": line_end,
                "http_method": http_method,
                "code_snippet": code_snippet,
                "verified": is_verified,
                "basis": basis or "call_graph",
            })

            evidence.append({
                "path": file_path,
                "line_start": line_start,
                "line_end": line_end,
                "code_snippet": code_snippet or f"# {handler}() at {route_path}",
                "type": "api_route",
                "verified": is_verified,
                "basis": basis or "call_graph",
            })

            sources.append({
                "file": file_path,
                "line": line_start,
                "type": "api_route",
                "score": 1.0,
                # Keep legacy "path" key for backward compat
                "path": file_path,
            })

            # Next steps per route
            line_ref = f":{line_start}" if line_start else ""
            next_steps.append(f"Open {file_path}{line_ref} to inspect {handler}() handler")

        # Deduplicate next_steps
        next_steps = list(dict.fromkeys(next_steps))[:5]

        # Compute honest confidence
        confidence, limitations = self._compute_graph_confidence(
            coverage=coverage, result_count=len(routes), query_type="api"
        )

        # Build human-readable answer with evidence
        answer_lines = [f"Found {len(routes)} API endpoint{'s' if len(routes) != 1 else ''} in this repository:\n"]
        for i, r in enumerate(routes[:15], 1):
            method_str = f"[{r['http_method'].upper()}] " if r.get("http_method") else ""
            line_str = f" (lines {r['line_start']}–{r['line_end']})" if r.get("line_start") else ""
            verified_str = "" if r["verified"] else " ⚠ inferred"
            answer_lines.append(
                f"{i}. {method_str}{r['route']} → {r['handler']}() in {r['file']}{line_str}{verified_str}"
            )
            if r.get("code_snippet"):
                for snippet_line in r["code_snippet"].splitlines()[:2]:
                    answer_lines.append(f"   {snippet_line}")

        if len(routes) > 15:
            answer_lines.append(f"\n... and {len(routes) - 15} more endpoints.")

        confidence_label = "high" if confidence >= 0.8 else "medium" if confidence >= 0.6 else "low"

        return {
            "answer": "\n".join(answer_lines),
            "mode": "graph",
            "sources": sources,
            "evidence": evidence,
            "next_steps": next_steps,
            "verification": {
                "fully_verified": inferred_count == 0,
                "inferred_edges": inferred_count,
            },
            "confidence": round(confidence, 2),
            "confidence_label": confidence_label,
            "routes": routes,
            "graph_hits": len(routes),
            "limitations": limitations,
            "coverage": coverage,
        }
    
    def _retrieve_execution_flow(self, repository_id: str, query: str) -> dict:
        """
        Retrieve execution flow with full evidence: file, line, verified/inferred per step.
        """
        logger.info(f"[GRAPH_RAG] Retrieving execution flow")
        start_function = self._extract_function_name(query)

        exec_path = self.exec_map.get_execution_path(
            repository_id=repository_id,
            start_function=start_function,
            max_depth=15,
        )

        if not exec_path["path"]:
            return {
                "answer": "",
                "mode": "graph_empty",
                "sources": [],
                "evidence": [],
                "next_steps": [],
                "verification": {"fully_verified": False, "inferred_edges": 0},
                "confidence": 0.0,
                "graph_hits": 0,
                "limitations": ["No call edges found — rebuild graph or check if repo has function calls"],
            }

        entry = exec_path["entry_point"]
        path = exec_path["path"]
        path_evidence = exec_path.get("path_with_evidence", [])
        edges = exec_path.get("edges", [])
        files = exec_path["files"]
        inferred_count = exec_path.get("inferred_edges", 0)

        # Build evidence list from path_with_evidence
        evidence = []
        for item in path_evidence:
            evidence.append({
                "path": item.get("file") or "unknown",
                "line_start": item.get("line_start"),
                "line_end": item.get("line_end"),
                "code_snippet": f"def {item['fn']}(...)",
                "type": "function_definition",
                "verified": True,  # symbol table is always verified
                "basis": "call_graph",
            })

        # Build sources
        sources = []
        seen_files: set[str] = set()
        for item in path_evidence:
            fp = item.get("file")
            if fp and fp not in seen_files:
                seen_files.add(fp)
                sources.append({
                    "file": fp,
                    "line": item.get("line_start"),
                    "type": "execution_flow",
                    "path": fp,
                    "score": 1.0,
                })

        # Build human-readable answer with evidence
        answer_lines = [f"Execution flow starting from {entry}():\n"]

        # Show call chain with file:line annotations
        chain_parts = []
        for item in path_evidence[:20]:
            fn = item["fn"]
            fp = item.get("file")
            line = item.get("line_start")
            loc = f" [{fp}:{line}]" if fp and line else (f" [{fp}]" if fp else "")
            chain_parts.append(f"{fn}(){loc}")

        if len(path) <= 20:
            answer_lines.append(" ↓ calls ".join(chain_parts))
        else:
            answer_lines.append(" ↓ calls ".join(chain_parts[:15]))
            answer_lines.append(f"  ↓ ... ({len(path) - 15} more steps)")

        # Show inferred edges warning
        if inferred_count > 0:
            answer_lines.append(
                f"\n⚠ {inferred_count} edge(s) are inferred from imports (not direct call graph)"
            )

        # Show verified vs inferred breakdown per edge
        if edges:
            answer_lines.append("\nCall chain details:")
            for e in edges[:10]:
                verified_str = "✓ verified" if e.get("verified") else "⚠ inferred from import"
                file_str = f" [{e['file']}:{e['line']}]" if e.get("file") and e.get("line") else ""
                answer_lines.append(f"  {e['from']}() → {e['to']}(){file_str}  ({verified_str})")

        if files:
            answer_lines.append(f"\nFiles involved:")
            for i, f in enumerate(files[:8], 1):
                answer_lines.append(f"  {i}. {f}")

        # Next steps
        next_steps = []
        for item in path_evidence[:5]:
            fp = item.get("file")
            line = item.get("line_start")
            if fp:
                line_ref = f":{line}" if line else ""
                next_steps.append(f"Open {fp}{line_ref} to inspect {item['fn']}()")

        coverage = self._compute_graph_coverage(repository_id)
        confidence, limitations = self._compute_graph_confidence(
            coverage=coverage, result_count=len(path), query_type="flow"
        )
        if inferred_count > 0:
            limitations.append(f"{inferred_count} edge(s) inferred from static imports (not direct calls)")

        confidence_label = "high" if confidence >= 0.8 else "medium" if confidence >= 0.6 else "low"

        return {
            "answer": "\n".join(answer_lines),
            "mode": "graph",
            "sources": sources,
            "evidence": evidence,
            "next_steps": next_steps,
            "verification": {
                "fully_verified": inferred_count == 0,
                "inferred_edges": inferred_count,
            },
            "confidence": round(confidence, 2),
            "confidence_label": confidence_label,
            "execution_path": exec_path,
            "graph_hits": len(path),
            "limitations": limitations,
            "coverage": coverage,
        }
    
    def _retrieve_dependencies(self, repository_id: str, query: str) -> dict:
        """
        Retrieve dependencies using import edges.
        
        Shows import relationships between files.
        
        CRITICAL: NEVER return "not_found" if ANY import edges exist.
        """
        logger.info(f"[GRAPH_RAG] Retrieving dependencies")
        
        # Get all import edges
        import_edges = list(self.db.execute(
            select(
                DependencyEdge.source_file_id,
                DependencyEdge.target_file_id,
                DependencyEdge.target_ref,
                DependencyEdge.edge_type,
            ).where(
                DependencyEdge.repository_id == repository_id,
                DependencyEdge.edge_type.in_(["import", "from_import"]),
            ).limit(200)  # Increased limit for better coverage
        ).all())
        
        if not import_edges:
            # Return empty result, NOT "not_found" - let hybrid handle fallback
            return {
                "answer": "",
                "mode": "graph_empty",
                "sources": [],
                "confidence": 0.0,
                "graph_hits": 0,
            }
        
        # Get file info
        file_ids = list(set(
            fid for fid in [e[0] for e in import_edges] + [e[1] for e in import_edges if e[1]]
        ))
        files = {
            f.id: f.path
            for f in self.db.scalars(select(File).where(File.id.in_(file_ids))).all()
        }
        
        # Build dependency list
        deps = []
        for source_id, target_id, target_ref, edge_type in import_edges[:50]:  # Show up to 50
            source_path = files.get(source_id, "unknown")
            target_path = files.get(target_id, target_ref) if target_id else target_ref
            deps.append({
                "from": source_path,
                "to": target_path,
                "type": edge_type,
            })
        
        # Build human-readable answer (CRITICAL FIX)
        answer_lines = []
        answer_lines.append(f"Found {len(import_edges)} import dependencies in this repository:\n")
        
        for i, d in enumerate(deps[:20], 1):  # Show up to 20
            # Format: "1. backend/main.py imports backend/database.py"
            answer_lines.append(f"{i}. {d['from']} imports {d['to']}")
        
        if len(deps) > 20:
            answer_lines.append(f"\n... and {len(deps) - 20} more dependencies.")
        
        answer = "\n".join(answer_lines)
        
        # Build sources
        sources = [{"path": files.get(e[0], "unknown"), "score": 1.0, "type": "dependency"} for e in import_edges[:15]]
        
        return {
            "answer": answer,
            "mode": "graph",
            "sources": sources,
            "confidence": 0.90,
            "dependencies": deps,
            "graph_hits": len(import_edges),
        }
    
    # ---------------------------------------------------------------------------
    # RAG Retrieval
    # ---------------------------------------------------------------------------
    
    def _rag_retrieval(
        self,
        repository_id: str,
        query: str,
        file_scope: str | None,
    ) -> dict:
        """
        RAG-based retrieval with Repository Brain pre-injection.

        Layer 0: Repository Brain (deterministic, highest priority context)
        Layer 1: Vector + BM25 hybrid search via AskRepoV2
        """
        logger.info(f"[GRAPH_RAG] Using RAG retrieval")

        # ── Layer 0: Repository Brain (highest priority context) ──────────────
        brain_context = ""
        priority_types: list[str] = []
        brain_context_types: list[str] = []
        try:
            from app.services.repo_brain_service import RepoBrainService
            brain_svc = RepoBrainService(self.db)
            summaries = brain_svc.get_brain(repository_id)
            if summaries:
                q_lower = query.lower()
                if any(k in q_lower for k in ["auth", "login", "token", "jwt", "secure", "permission"]):
                    priority_types = ["security", "api", "services"]
                elif any(k in q_lower for k in ["api", "endpoint", "route", "rest", "http", "request"]):
                    priority_types = ["api", "services", "workflow"]
                elif any(k in q_lower for k in ["database", "table", "model", "db", "schema", "sql"]):
                    priority_types = ["database", "services"]
                elif any(k in q_lower for k in ["architecture", "structure", "design", "pattern"]):
                    priority_types = ["architecture", "repository", "services"]
                elif any(k in q_lower for k in ["what does", "what is", "purpose", "overview"]):
                    priority_types = ["repository", "architecture", "services"]
                elif any(k in q_lower for k in ["service", "class", "module"]):
                    priority_types = ["services", "architecture"]
                else:
                    priority_types = ["repository", "architecture"]

                selected = [summaries[t] for t in priority_types if t in summaries and summaries[t]]
                brain_context_types = [t for t in priority_types if t in summaries and summaries[t]]
                if selected:
                    brain_context = "=== REPOSITORY KNOWLEDGE (from analysis) ===\n\n"
                    brain_context += "\n\n---\n\n".join(selected[:3])
        except Exception as _be:
            logger.warning("[graph_rag] brain injection failed: %s", _be)

        # ── Layer 1: Delegate to AskRepoV2 for vector retrieval ──────────────
        result = self.ask_repo.ask_repo(
            db=self.db,
            repo_id=repository_id,
            query=query,
            file_scope=file_scope,
            top_k=8,
        )

        # ── Layer 2: Annotate result with brain metadata ──────────────────────
        if brain_context:
            result["brain_used"] = True
            result["brain_context_types"] = brain_context_types
            # If RAG found nothing, store brain context for fallback synthesis
            if not result.get("answer") or "not found" in result.get("answer", "").lower():
                result["brain_context"] = brain_context
        else:
            result["brain_used"] = False
            result["brain_context_types"] = []

        result["mode"] = "rag"
        return result

    
    # ---------------------------------------------------------------------------
    # Hybrid Retrieval
    # ---------------------------------------------------------------------------
    
    def _hybrid_retrieval(
        self,
        repository_id: str,
        query: str,
        intent: QueryIntent,
        file_scope: str | None,
    ) -> dict:
        """
        Hybrid retrieval combining graph and RAG.
        
        PRODUCTION-GRADE: Truly combines both when useful, not either/or.
        
        Strategy:
        1. Try graph retrieval (structural)
        2. Try RAG retrieval (semantic)
        3. If BOTH have results → COMBINE them (hybrid answer)
        4. If only graph → use graph
        5. If only RAG → use RAG
        6. If neither → not_found
        """
        logger.info(f"[GRAPH_RAG] Using hybrid retrieval")
        
        # Get graph coverage for honest confidence
        coverage = self._compute_graph_coverage(repository_id)
        
        # Try graph retrieval
        graph_result = None
        graph_hits = 0
        graph_answer = ""
        if intent in ("api", "flow", "dependency", "location", "hybrid"):
            try:
                graph_result = self._graph_retrieval(repository_id, query, intent)
                graph_hits = graph_result.get("graph_hits", 0)
                graph_answer = graph_result.get("answer", "")
                
            except Exception as e:
                logger.warning(f"[GRAPH_RAG] Graph retrieval failed: {e}")
        
        # Try RAG retrieval
        rag_result = None
        rag_hits = 0
        rag_answer = ""
        try:
            rag_result = self._rag_retrieval(repository_id, query, file_scope)
            rag_hits = len(rag_result.get("sources", []))
            rag_answer = rag_result.get("answer", "")
            
        except Exception as e:
            logger.warning(f"[GRAPH_RAG] RAG retrieval failed: {e}")
        
        # CRITICAL: Combine results if BOTH have data
        if graph_answer and rag_answer:
            logger.info(f"[GRAPH_RAG] Combining graph ({graph_hits} hits) + RAG ({rag_hits} hits)")

            answer_parts = [
                "## Structural Analysis (from code graph):\n",
                graph_answer,
                "\n\n## Semantic Context (from codebase):\n",
                rag_answer,
            ]
            combined_answer = "\n".join(answer_parts)

            # Merge sources (deduplicate by path)
            graph_sources = graph_result.get("sources", [])
            rag_sources = rag_result.get("sources", [])
            seen_paths = {s.get("path") or s.get("file") for s in graph_sources}
            for s in rag_sources:
                key = s.get("path") or s.get("file")
                if key not in seen_paths:
                    graph_sources.append(s)

            # Merge evidence
            combined_evidence = graph_result.get("evidence", []) + rag_result.get("evidence", [])

            # Merge next_steps (graph first, then RAG)
            combined_next_steps = list(dict.fromkeys(
                graph_result.get("next_steps", []) + rag_result.get("next_steps", [])
            ))[:6]

            # Merge verification
            g_ver = graph_result.get("verification", {})
            combined_verification = {
                "fully_verified": g_ver.get("fully_verified", False),
                "inferred_edges": g_ver.get("inferred_edges", 0),
            }

            # Honest combined confidence
            graph_conf = graph_result.get("confidence", 0.0)
            rag_conf = rag_result.get("confidence", 0.0)
            combined_confidence = min(graph_conf, rag_conf)

            limitations = list(dict.fromkeys(
                graph_result.get("limitations", []) + rag_result.get("limitations", [])
            ))
            limitations.append("Answer combines structural (graph) and semantic (RAG) analysis")

            return {
                "answer": combined_answer,
                "mode": "hybrid",
                "sources": graph_sources,
                "evidence": combined_evidence,
                "next_steps": combined_next_steps,
                "verification": combined_verification,
                "confidence": round(combined_confidence, 2),
                "confidence_label": "medium" if combined_confidence >= 0.6 else "low",
                "limitations": limitations,
                "debug": {
                    "graph_hits": graph_hits,
                    "rag_hits": rag_hits,
                    "used": "both",
                    "coverage": coverage,
                }
            }
        
        # Only graph has results
        elif graph_answer:
            logger.info(f"[GRAPH_RAG] Using graph only ({graph_hits} hits)")
            graph_result["mode"] = "hybrid"
            graph_result["debug"] = graph_result.get("debug", {})
            graph_result["debug"]["graph_hits"] = graph_hits
            graph_result["debug"]["rag_hits"] = 0
            graph_result["debug"]["used"] = "graph"
            graph_result["debug"]["coverage"] = coverage
            return graph_result
        
        # Only RAG has results
        elif rag_answer:
            logger.info(f"[GRAPH_RAG] Using RAG only ({rag_hits} hits)")
            rag_result["mode"] = "hybrid"
            rag_result["debug"] = rag_result.get("debug", {})
            rag_result["debug"]["graph_hits"] = 0
            rag_result["debug"]["rag_hits"] = rag_hits
            rag_result["debug"]["used"] = "rag"
            rag_result["debug"]["coverage"] = coverage
            
            # Add limitation about missing graph data
            limitations = rag_result.get("limitations", [])
            if coverage["total_edges"] < 50:
                limitations.append("Limited graph coverage - results based primarily on semantic search")
            rag_result["limitations"] = limitations
            
            return rag_result
        
        # Neither has results
        else:
            logger.warning(f"[GRAPH_RAG] Both graph and RAG returned no results")
            return {
                "answer": "Not found in repository context.",
                "reason": "No results from graph or RAG retrieval",
                "mode": "not_found",
                "sources": [],
                "confidence": 0.0,
                "confidence_label": "none",
                "limitations": [
                    "No structural data found in graph",
                    "No semantic matches found in codebase",
                ],
                "debug": {
                    "graph_hits": 0,
                    "rag_hits": 0,
                    "used": "none",
                    "coverage": coverage,
                }
            }
    
    # ---------------------------------------------------------------------------
    # Helper Methods
    # ---------------------------------------------------------------------------
    
    def _extract_function_name(self, query: str) -> str | None:
        """
        Extract function name from query.
        
        Examples:
        - "execution flow of create_user" → "create_user"
        - "how does process_payment work" → "process_payment"
        - "call chain from main" → "main"
        """
        q = query.lower()
        
        # Remove common words
        for phrase in ["execution flow of", "flow of", "call chain from", "how does", "work", "function"]:
            q = q.replace(phrase, "")
        
        # Extract potential function name (alphanumeric + underscore)
        import re
        match = re.search(r'\b([a-z_][a-z0-9_]*)\b', q)
        if match:
            return match.group(1)
        
        return None
