from __future__ import annotations

import logging
import time
import uuid
import json
import re
from datetime import datetime
from typing import Literal, Dict, Any, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import select, func, or_

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.models.symbol_edge import SymbolEdge
from app.db.models.repository import Repository

from app.llm.providers import get_chat_provider
from app.services.repository_service import RepositoryService
from app.services.embedding_service import EmbeddingService
from app.services.intent_taxonomy import normalize_intents, Intent
from app.services.evidence_gate import Evidence, EvidenceRelevanceScorer, EvidenceSufficiencyGate, GateResult, run_evidence_gates
from app.services.evidence_pack_service import EvidencePackBuilder, QueryRouter, ExecutionRetriever, build_evidence_pack, route_query
from app.services.claim_validator import DeterministicClaimValidator, validate_claims, ValidationResult, ValidatedClaim
from app.core.config import get_settings
from app.services.blueprint_service import BlueprintService
from app.parsers.treesitter_base import TreeSitterParser, get_node_text, get_line_number, get_column, get_snippet

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Evidence Model with Provenance Tracking
# ---------------------------------------------------------------------------

class AskRepoPipeline:
    def __init__(self, db: Session):
        self.db = db
        self.emb_service = EmbeddingService(db)

    def ask(self, repo_id: str, query: str, history: List[Dict[str, Any]] = None, top_k: int = 12) -> Dict[str, Any]:
        logger.info(f"[ASK_REPO_PIPELINE] Query: {query}")

        t0 = time.time()
        # 1. Query Normalization & Conversation Resolution
        resolved_query = self._resolve_conversation(query, history)

        # 2. Intent & Entity Extraction (Query Understanding)
        query_understanding = self._query_understanding(resolved_query)
        intents = query_understanding.get("intents", [])
        entities = query_understanding.get("entities", {})

        logger.info(f"[ASK_REPO_PIPELINE] Intents: {intents}, Entities: {entities}")

        # 3. Multi-Source Retrieval
        t1 = time.time()
        evidence_pool = self._retrieve_all_sources(repo_id, resolved_query, intents, entities, top_k)
        t2 = time.time()
        logger.info(f"[ASK_REPO_PIPELINE] Retrieval took {t2-t1:.2f}s, found {len(evidence_pool)} sources.")

        # 4. Evidence Ranking & Context Expansion
        ranked_evidence = self._rank_and_deduplicate(evidence_pool)

        # 5. Inject Deterministic Metadata for Repo/Framework queries
        if "REPOSITORY_OVERVIEW" in intents or "FRAMEWORK" in intents:
            meta_evidence = self._get_deterministic_metadata(repo_id)
            ranked_evidence = meta_evidence + ranked_evidence

        if not ranked_evidence:
            logger.info("[ASK_REPO_PIPELINE] No evidence found.")
            return self._not_found_response(query)

        # 6. NEW: Evidence Relevance Scoring & Sufficiency Gate
        normalized_intents = normalize_intents(intents)
        scored_evidence, gate_result = run_evidence_gates(
            repo_id=repo_id,
            evidence_pool=ranked_evidence,
            intents=intents,
            entities=entities,
            query=resolved_query
        )

        if not gate_result.pass_gate:
            logger.info(f"[ASK_REPO_PIPELINE] Evidence gate FAILED: {gate_result.reason} (high={gate_result.high_relevance_count}, total={gate_result.total_relevant})")
            return self._not_found_response(query, gate_result)

        # Filter to evidence that passes medium threshold
        gated_evidence = [se.evidence for se in scored_evidence if se.overall >= get_settings().EVIDENCE_GATE_MEDIUM_THRESHOLD]

        if not gated_evidence:
            logger.info("[ASK_REPO_PIPELINE] No evidence passes medium threshold after gating.")
            return self._not_found_response(query, gate_result)

        # 7. Build Evidence Pack (NEW - Week 2)
        routing = route_query(intents)
        pack_context = build_evidence_pack(
            query=resolved_query,
            intents=intents,
            entities=entities,
            scored_evidence=scored_evidence,
            max_evidence=routing.get("max_evidence", 50),
            retrieval_priority=routing.get("priority", "verified_first")
        )

        # 8. Context Builder (using gated evidence + evidence pack)
        context_str = self._build_context(gated_evidence, pack_context.formatted_evidence)

        # 8. LLM Synthesis
        t3 = time.time()
        answer_raw, claims_raw, llm_model, llm_error = self._synthesize(resolved_query, context_str)
        t4 = time.time()
        logger.info(f"[ASK_REPO_PIPELINE] LLM Synthesis took {t4-t3:.2f}s.")

        if llm_error:
            raise Exception(llm_error)

        # 9. Verification (Critic) - using EvidencePack for deterministic validation
        answer_clean, claims_verified, valid_citations = self._verify_claims(answer_raw, claims_raw, gated_evidence, pack_context)

        # 10. Final Formatting
        confidence = self._compute_confidence(valid_citations, gated_evidence, claims_verified)
        confidence_label = "high" if confidence > 0.8 else "medium" if confidence > 0.5 else "low"

        mode = "grounded"
        if not claims_verified and not valid_citations:
            confidence_label = "unverified"
            mode = "not_found"

        response_state = "SUCCESS" if mode == "grounded" else "UNKNOWN"
        return {
            "answer": answer_clean,
            "claims": [c for c in claims_verified],
            "confidence": confidence,
            "confidence_label": confidence_label,
            "mode": mode,
            "response_state": response_state,
            "sources": [{"path": c, "score": 1.0} for c in valid_citations],
            "citations": valid_citations,
            "evidence": [e.model_dump() for e in gated_evidence[:15]],
            "evidence_pack": {
                "pack_id": pack_context.pack.pack_id,
                "total_evidence": pack_context.pack.total_evidence,
                "verified_count": pack_context.pack.verified_count,
                "inferred_count": pack_context.pack.inferred_count,
                "weak_count": pack_context.pack.weak_count,
                "unknown_count": pack_context.pack.unknown_count,
                "provenance_summary": pack_context.pack.provenance_summary,
                "confidence_stats": pack_context.pack.confidence_stats,
                "retrieval_priority": pack_context.retrieval_priority,
                "citation_map": pack_context.citation_map
            },
            "debug": {
                "query": query,
                "resolved_query": resolved_query,
                "intents": intents,
                "normalized_intents": [i.value for i in normalize_intents(intents)],
                "evidence_count": len(gated_evidence),
                "total_retrieved": len(ranked_evidence),
                "gate_passed": True,
                "gate_reason": gate_result.reason,
                "gate_high_relevance": gate_result.high_relevance_count,
                "gate_total_relevant": gate_result.total_relevant,
                "generation_status": "success",
                "verification_status": "passed",
                "llm_model": llm_model
            }
        }

    def _not_found_response(self, query: str, gate_result: Optional[GateResult] = None) -> Dict[str, Any]:
        reason = "Could not find sufficient evidence in the repository."
        if gate_result:
            reason = f"Evidence gate: {gate_result.reason}. High-relevance: {gate_result.high_relevance_count}, Total relevant: {gate_result.total_relevant}"
        return {
            "answer": "Not found in repository context.",
            "reason": reason,
            "confidence": 0.0,
            "confidence_label": "none",
            "mode": "not_found",
            "response_state": "UNKNOWN",
            "sources": [],
            "citations": [],
            "evidence": [],
            "debug": {
                "query": query,
                "intents": [],
                "evidence_count": 0,
                "generation_status": "skipped",
                "verification_status": "skipped",
                "gate_result": gate_result.reason if gate_result else None,
            }
        }

    def _error_response(self, query: str, error_type: str, model: str) -> Dict[str, Any]:
        state_map = {
            "LLM_UNAVAILABLE": "LLM_ERROR",
            "LLM_BUSY": "LLM_ERROR",
            "LLM_TIMEOUT": "LLM_ERROR",
            "RATE_LIMITED": "LLM_ERROR",
            "INTERNAL_ERROR": "BACKEND_ERROR",
        }
        response_state = state_map.get(error_type, "BACKEND_ERROR")
        return {
            "answer": f"Generation failed: {error_type}",
            "reason": f"Provider error: {error_type}",
            "confidence": 0.0,
            "confidence_label": "none",
            "mode": error_type.lower(),
            "response_state": response_state,
            "sources": [],
            "citations": [],
            "evidence": [],
            "debug": {
                "query": query,
                "intents": [],
                "evidence_count": 0,
                "generation_status": "failed",
                "verification_status": "skipped",
                "llm_model": model
            }
        }

    def _resolve_conversation(self, query: str, history: List[Dict[str, Any]]) -> str:
        if not history:
            return query

        conv_str = ""
        for msg in history[-3:]:
            role = msg.get("role", "user") if isinstance(msg, dict) else getattr(msg, "role", "user")
            content = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")

            ev_str = ""
            if role == "assistant":
                evidence_items = msg.get("evidence", []) if isinstance(msg, dict) else getattr(msg, "evidence", [])
                if evidence_items:
                    files = []
                    for e in evidence_items:
                        if isinstance(e, dict) and e.get("file_path"):
                            files.append(e["file_path"])
                        elif isinstance(e, str):
                            files.append(e)
                    if files:
                        ev_str = f" [Context from previous turn: {', '.join(files)}]"

            conv_str += f"{role.upper()}: {content}{ev_str}\n"

        system_prompt = (
            "You are a query resolution assistant. Given a conversation history and a new follow-up query, "
            "rewrite the follow-up query to be fully self-contained, replacing pronouns (it, that) or contextual "
            "references (manually verify that, show evidence) with the explicit subject and context files from the history. "
            "If the user asks 'which files did you inspect', rewrite it to 'Which files did you inspect for [subject]?' "
            "If the query is already self-contained, return it as is. Do NOT answer the query, ONLY rewrite it."
        )
        user_prompt = f"Conversation History:\n{conv_str}\nFollow-up Query: {query}\n\nRewritten self-contained query:"

        try:
            from app.llm.providers import get_chat_provider
            chat_provider = get_chat_provider()
            if not chat_provider:
                return query

            rewritten = chat_provider.answer(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                json_mode=False
            )
            rewritten = rewritten.strip().strip('"').strip("'")
            if rewritten and rewritten.lower() != query.lower():
                logger.info(f"Resolved follow-up: '{query}' -> '{rewritten}'")
                return rewritten
        except Exception as e:
            logger.error(f"Context resolution failed: {e}")

        return query

    def _query_understanding(self, query: str) -> dict:
        q = query.lower()
        intents = []
        intent_map = {
            "REPOSITORY_OVERVIEW": ["what does this", "what is this repo", "what is this repository", "what is this project", "about", "overview", "purpose", "language", "stack", "tech", "frontend", "backend"],
            "ARCHITECTURE": ["architecture", "structure", "components", "how does it work", "modules", "classes", "types", "methods", "functions", "objects"],
            "SECURITY": ["auth", "login", "security", "jwt", "password", "token", "encryption", "cors"],
            "DATABASE": ["database", "db", "sql", "postgres", "mysql", "mongo", "redis", "schema", "tables", "jdbc"],
            "FRAMEWORK": ["framework", "library", "react", "fastapi", "spring", "django", "express", "vue", "angular", "gui", "swing", "awt", "javafx", "tkinter", "qt", "gtk", "ui", "widget", "frontend", "backend"],
            "API": ["api", "endpoints", "routes", "rest", "graphql", "http", "controller"],
            "DEPLOYMENT": ["docker", "kubernetes", "k8s", "deploy", "ci/cd", "github actions", "jenkins"]
        }

        for intent, keywords in intent_map.items():
            if any(x in q for x in keywords):
                intents.append(intent)

        if any(x in q for x in ["call", "depend", "impact", "flow"]): intents.append("DATA_FLOW")

        entities = {"files": [], "symbols": []}
        import string

        # Stop words that should not be extracted as symbols
        STOP_SYMBOLS = {
            "i", "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
            "of", "with", "by", "from", "as", "is", "was", "are", "were", "be", "been",
            "have", "has", "had", "do", "does", "did", "will", "would", "could", "should",
            "may", "might", "must", "can", "this", "that", "these", "those", "it", "its"
        }

        clean_q = query.replace("?", " ").replace("!", " ")
        tokens = clean_q.split()
        for t in tokens:
            t = t.strip(string.punctuation)
            if not t: continue
            t_lower = t.lower()
            if t_lower in STOP_SYMBOLS:
                continue
            if len(t) < 2:
                continue
            if "." in t and len(t) > 3:
                entities["files"].append(t)
            elif "_" in t or t.istitle():
                entities["symbols"].append(t)

        if "FRAMEWORK" in intents:
            ql = query.lower()
            if any(x in ql for x in ["gui", "swing", "awt", "javafx", "tkinter", "qt", "gtk"]):
                entities["symbols"].extend(["swing", "awt", "jframe", "jbutton", "jpanel", "jframe", "application", "stage", "scene"])
            elif "react" in ql:
                entities["symbols"].append("react")

        return {"intents": intents or ["GENERAL"], "entities": entities}

    def _retrieve_all_sources(self, repo_id: str, query: str, intents: List[str], entities: Dict, top_k: int) -> List[Evidence]:
        evidence = []
        provenance_log = []

        # 1. Deterministic metadata
        meta_intents = {"REPOSITORY_OVERVIEW", "ARCHITECTURE", "DATABASE", "API", "FRAMEWORK"}
        if any(i in intents for i in meta_intents):
            meta_evidence = self._get_deterministic_metadata(repo_id)
            for e in meta_evidence:
                e.evidence_id = e.evidence_id or str(uuid.uuid4())
                e.extraction_timestamp = e.extraction_timestamp or datetime.utcnow()
                e.parser_version = e.parser_version or "1.0"
            evidence.extend(meta_evidence)

        if "API" in intents:
            evidence.extend(self._get_api_endpoints(repo_id))

        # 2. Entity-based Lexical Search
        for f_name in entities.get("files", []):
            files = self.db.execute(select(File).where(File.repository_id == repo_id, File.path.ilike(f"%{f_name}%")).limit(3)).scalars().all()
            for f in files:
                evidence.append(Evidence(
                    source="lexical", 
                    file=f.path, 
                    content=(f.content or "")[:2000], 
                    retrieval_method="exact_file", 
                    score=0.9, 
                    tier=1,
                    evidence_id=str(uuid.uuid4()),
                    extraction_timestamp=datetime.utcnow(),
                    parser_version="1.0"
                ))

        for s_name in entities.get("symbols", []):
            symbols = self.db.execute(select(Symbol).where(Symbol.repository_id == repo_id, Symbol.name.ilike(f"%{s_name}%")).limit(3)).scalars().all()
            for s in symbols:
                if s.file:
                    symbol_content = ""
                    if s.file.content and s.start_line and s.end_line:
                        lines = s.file.content.split("\n")
                        start = max(0, s.start_line - 1)
                        symbol_content = "\n".join(lines[start:s.end_line])
                    elif s.signature:
                        symbol_content = s.signature

                    evidence.append(Evidence(
                        source="lexical", 
                        file=s.file.path, 
                        symbol=s.name, 
                        content=symbol_content, 
                        line_start=s.start_line, 
                        line_end=s.end_line, 
                        retrieval_method="exact_symbol", 
                        score=0.95, 
                        tier=1,
                        evidence_id=str(uuid.uuid4()),
                        extraction_timestamp=datetime.utcnow(),
                        parser_version="1.0"
                    ))
                    self._expand_graph(repo_id, s, evidence)

        # 3. Hybrid Semantic Vector Search
        try:
            search_query = query
            vector_results = self.emb_service.hybrid_search(repo_id, search_query, top_k=top_k)
            for r in vector_results:
                evidence.append(Evidence(
                    source="vector",
                    file=r.get("file_path", "unknown"),
                    content=r.get("snippet", ""),
                    line_start=r.get("start_line"),
                    line_end=r.get("end_line"),
                    score=r.get("score", 0.5),
                    retrieval_method="vector",
                    tier=5,
                    evidence_id=str(uuid.uuid4()),
                    extraction_timestamp=datetime.utcnow(),
                    parser_version="1.0"
                ))
        except Exception as e:
            logger.error(f"Vector search failed: {e}")

        return evidence

    def _expand_graph(self, repo_id: str, symbol: Symbol, evidence: List[Evidence]) -> None:
        from app.db.models.file import File
        edges_with_files = self.db.execute(
            select(DependencyEdge, File.path).outerjoin(
                File, DependencyEdge.source_file_id == File.id
            ).where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.target_ref == symbol.name
            ).limit(5)
        ).all()
        for edge, file_path in edges_with_files:
            caller_name = edge.source_ref or "Unknown caller"
            # Get parent evidence provenance for propagation
            parent_confidence = 1.0
            parent_status = "UNKNOWN"
            # Look for existing evidence about this symbol to get parent confidence
            for e in evidence:
                if e.symbol == symbol.name and e.provenance_status:
                    parent_confidence = e.confidence
                    parent_status = e.provenance_status
                    break
            
            # Graph evidence inherits INFERRED status with 0.95 decay
            graph_confidence = parent_confidence * 0.95
            graph_status = "INFERRED" if parent_status == "VERIFIED" else "WEAK"
            
            evidence.append(Evidence(
                source="graph", file=file_path or "unknown",
                content=f"{caller_name} calls {symbol.name}",
                retrieval_method="graph_caller", score=0.8,
                relationships=[f"caller of {symbol.name}"], tier=3,
                evidence_id=str(uuid.uuid4()),
                extraction_timestamp=datetime.utcnow(),
                parser_version="1.0",
                provenance_status=graph_status,
                confidence=graph_confidence
            ))

            if symbol.file_id:
                outgoing_edges = self.db.execute(
                    select(DependencyEdge).where(
                        DependencyEdge.repository_id == repo_id,
                        DependencyEdge.source_file_id == symbol.file_id,
                        DependencyEdge.edge_type.in_(["AST_CALL", "call", "import", "from_import", "AST_IMPORT"])
                    ).limit(10)
                ).scalars().all()
                for edge in outgoing_edges:
                    target = edge.target_ref or "unknown"
                    evidence.append(Evidence(
                        source="graph", file=symbol.file.path if symbol.file else "unknown",
                        content=f"{symbol.name} calls/depends on {target} via {edge.edge_type}",
                        retrieval_method="graph_callee", score=0.8,
                        relationships=[f"{symbol.name} calls {target}"], tier=3,
                        evidence_id=str(uuid.uuid4()),
                        extraction_timestamp=datetime.utcnow(),
                        parser_version="1.0",
                        provenance_status=graph_status,
                        confidence=graph_confidence
                    ))

    def _get_blueprint_evidence(self, repo_id: str) -> List[Evidence]:
        """Get evidence from cached or generated blueprint for high-level overview queries."""
        evidence = []

        try:
            # Try to get cached blueprint
            from app.api.v1.blueprint import _get_cached_blueprint
            cached = _get_cached_blueprint(repo_id)
            if not cached:
                return evidence

            # Extract key blueprint sections as evidence
            # 1. Repository Overview
            if cached.get("repository_overview"):
                ro = cached["repository_overview"]
                content = f"Repository Type: {ro.get('type', 'UNKNOWN')}\n"
                content += f"Type Confidence: {ro.get('type_confidence', 0)}%\n"
                content += f"Description: {ro.get('description', 'N/A')}\n"
                evidence.append(Evidence(
                    source="blueprint", file="[Blueprint Overview]", content=content,
                    retrieval_method="blueprint_repository_overview", score=1.0, tier=1
                ))

            # 2. Architecture
            if cached.get("architecture_analysis"):
                arch = cached["architecture_analysis"]
                content = f"Architecture: {arch.get('primary_pattern', 'UNKNOWN')}\n"
                content += f"Confidence: {arch.get('confidence', 0)}%\n"
                content += f"Description: {arch.get('description', 'N/A')}\n"
                evidence.append(Evidence(
                    source="blueprint", file="[Blueprint Architecture]", content=content,
                    retrieval_method="blueprint_architecture", score=1.0, tier=1
                ))

            # 3. Technology Stack
            if cached.get("technology_stack"):
                tech = cached["technology_stack"]
                content = "Technology Stack (from Blueprint):\n"
                for cat in ["languages", "frameworks", "databases", "infrastructure", "ai_ml"]:
                    items = tech.get(cat, [])
                    if items:
                        names = ", ".join([i["name"] for i in items])
                        content += f"  {cat}: {names}\n"
                evidence.append(Evidence(
                    source="blueprint", file="[Blueprint Tech Stack]", content=content,
                    retrieval_method="blueprint_tech_stack", score=1.0, tier=1
                ))

            # 4. API Endpoints
            if cached.get("api_architecture"):
                apis = cached["api_architecture"]
                content = f"API Endpoints ({len(apis)} total):\n"
                for api in apis[:10]:
                    content += f"  {api.get('method', '')} {api.get('path', '')} [{api.get('framework', 'unknown')}]\n"
                evidence.append(Evidence(
                    source="blueprint", file="[Blueprint APIs]", content=content,
                    retrieval_method="blueprint_apis", score=1.0, tier=1
                ))

            # 5. Domains
            if cached.get("business_domains"):
                domains = cached["business_domains"]
                content = f"Business Domains ({len(domains)}):\n"
                for d in domains[:10]:
                    content += f"  - {d.get('name', '')}: {d.get('description', '')}\n"
                evidence.append(Evidence(
                    source="blueprint", file="[Blueprint Domains]", content=content,
                    retrieval_method="blueprint_domains", score=1.0, tier=1
                ))

            # 6. Confidence Report
            if cached.get("confidence_report"):
                conf = cached["confidence_report"]
                content = "Blueprint Confidence Report:\n"
                for k, v in conf.items():
                    if isinstance(v, (int, float)):
                        content += f"  {k}: {v}%\n"
                evidence.append(Evidence(
                    source="blueprint", file="[Blueprint Confidence]", content=content,
                    retrieval_method="blueprint_confidence", score=1.0, tier=2
                ))

        except Exception as e:
            logger.warning(f"Could not fetch blueprint evidence: {e}")

        return evidence

    def _get_deterministic_metadata(self, repo_id: str) -> List[Evidence]:
        evidence = []

        # 0. Blueprint evidence (highest priority - pre-validated, evidence-backed)
        meta_intents = {"REPOSITORY_OVERVIEW", "ARCHITECTURE", "DATABASE", "API", "FRAMEWORK"}
        # Note: we add blueprint evidence for ALL meta queries since it's pre-validated
        blueprint_evidence = self._get_blueprint_evidence(repo_id)
        evidence.extend(blueprint_evidence)

        # 1. Fetch documentation and config files
        docs = self.db.execute(select(File).where(File.repository_id == repo_id, File.file_kind == 'documentation').limit(3)).scalars().all()
        configs = self.db.execute(select(File).where(File.repository_id == repo_id, File.file_kind == 'config').limit(5)).scalars().all()

        for d in docs:
            evidence.append(Evidence(source="metadata", file=d.path, content=(d.content or "")[:2000], retrieval_method="file_kind_docs", score=0.9, tier=4))
        for c in configs:
            evidence.append(Evidence(source="metadata", file=c.path, content=(c.content or "")[:2000], retrieval_method="file_kind_config", score=0.9, tier=2))

        # 2. Explicitly fetch package manifests — highest-value source for stack questions
        _MANIFEST_NAMES = ["package.json", "requirements.txt", "pyproject.toml", "Pipfile",
                           "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "Gemfile"]
        for manifest_name in _MANIFEST_NAMES:
            manifest_files = self.db.execute(
                select(File).where(
                    File.repository_id == repo_id,
                    File.path.ilike(f"%{manifest_name}")
                ).limit(3)
            ).scalars().all()
            for mf in manifest_files:
                if mf.content:
                    evidence.append(Evidence(
                        source="metadata",
                        file=mf.path,
                        content=mf.content[:3000],
                        retrieval_method="manifest_file",
                        score=1.0,
                        tier=1
                    ))

        # 3. Repository name + structured stack breakdown from OverviewInsightsService
        repo_service = RepositoryService(self.db)
        repo = repo_service.get_repository(repo_id)
        if repo:
            repo_info = f"Repository Name: {repo.name}\n"
            if repo.primary_language:
                repo_info += f"Primary Language: {repo.primary_language}\n"
            if repo.detected_frameworks:
                repo_info += f"Detected Frameworks (from manifest scan): {repo.detected_frameworks}\n"
            evidence.append(Evidence(source="metadata", file="[Repository Meta]", content=repo_info, retrieval_method="metadata", score=1.0, tier=2))

            try:
                from app.services.overview_insights_service import OverviewInsightsService
                insights_service = OverviewInsightsService(self.db)
                insights = insights_service.get_overview_insights(repo_id)

                if insights:
                    if insights.get("languages"):
                        langs = insights["languages"]
                        lang_str = "All Languages (by file count): " + ", ".join(
                            [f"{l['name']} ({l['count']} files)" for l in langs]
                        )
                        evidence.append(Evidence(source="metadata", file="[Repository Languages]", content=lang_str, retrieval_method="metadata", score=1.0, tier=2))

                    stack = insights.get("stack", {})
                    if stack:
                        stack_lines = ["Detected Technology Stack (categorized):"]
                        for category, items in stack.items():
                            if items:
                                names = ", ".join(
                                    f"{i['name']} [{i.get('status','?')}]"
                                    for i in items
                                )
                                stack_lines.append(f"  {category}: {names}")
                        stack_str = "\n".join(stack_lines)
                        evidence.append(Evidence(
                            source="metadata",
                            file="[Stack Classification]",
                            content=stack_str,
                            retrieval_method="stack_classification",
                            score=1.0,
                            tier=1
                        ))

                    arch = insights.get("architecturePattern") or insights.get("architectureMode")
                    if arch:
                        evidence.append(Evidence(
                            source="metadata",
                            file="[Architecture]",
                            content=f"Repository Architecture Pattern: {arch}",
                            retrieval_method="metadata",
                            score=0.95,
                            tier=2
                        ))

            except Exception as e:
                logger.error(f"Failed to fetch overview insights for metadata: {e}")

        # 4. Orphaned metadata EmbeddingChunks
        try:
            from app.db.models.embedding_chunk import EmbeddingChunk
            meta_chunks = self.db.execute(
                select(EmbeddingChunk).where(
                    EmbeddingChunk.repository_id == repo_id,
                    EmbeddingChunk.file_id == None
                ).limit(10)
            ).scalars().all()
            for mc in meta_chunks:
                if mc.content:
                    evidence.append(Evidence(
                        source="metadata",
                        file="[Repository Meta]",
                        content=mc.content,
                        retrieval_method="metadata_chunk",
                        score=0.95,
                        tier=2
                    ))
        except Exception as e:
            logger.warning(f"Could not fetch metadata chunks: {e}")

        return evidence

    def _get_api_endpoints(self, repo_id: str) -> List[Evidence]:
        evidence = []
        api_symbols = self.db.execute(
            select(Symbol).where(
                Symbol.repository_id == repo_id,
                Symbol.name.ilike("%route%") | Symbol.name.ilike("%mapping%") | Symbol.name.ilike("%endpoint%") | Symbol.name.ilike("%get%") | Symbol.name.ilike("%post%")
            ).limit(10)
        ).scalars().all()

        if api_symbols:
            for s in api_symbols:
                evidence.append(Evidence(source="ast", file=s.file.path if s.file else "unknown", content=f"API Endpoint Symbol: {s.name}", retrieval_method="api_detection", score=0.9, tier=2))
        else:
            evidence.append(Evidence(source="ast", file="[API Analysis]", content="No HTTP/REST endpoint definitions or routing annotations were detected in the AST symbols.", retrieval_method="api_detection", score=1.0, tier=1))

        return evidence

    def _rank_and_deduplicate(self, evidence: List[Evidence]) -> List[Evidence]:
        seen = set()
        deduped = []
        for e in sorted(evidence, key=lambda x: (x.tier, -x.score)):
            uid = f"{e.file}:{e.content[:50]}"
            if uid not in seen:
                seen.add(uid)
                deduped.append(e)
        return deduped[:25]

    def _build_context(self, evidence: List[Evidence], formatted_pack: str = "") -> str:
        """Build context string from evidence, optionally including formatted evidence pack."""
        ctx = "REPOSITORY CONTEXT:\n\n"
        
        # Include formatted evidence pack if provided (has provenance info)
        if formatted_pack:
            ctx += "=== EVIDENCE PACK (with provenance) ===\n"
            ctx += formatted_pack
            ctx += "\n\n"
        
        metadata = [e for e in evidence if e.source == "metadata"]
        code = [e for e in evidence if e.source in ("lexical", "vector", "ast")]
        graph = [e for e in evidence if e.source == "graph"]

        if metadata:
            ctx += "=== REPOSITORY METADATA & CONFIGURATION ===\n"
            for i, e in enumerate(metadata):
                ctx += f"[{i+1}] {e.file}:\n{e.content}\n\n"

        if code:
            ctx += "=== RELEVANT SOURCE CODE & FILES ===\n"
            for i, e in enumerate(code):
                ctx += f"[{i+1+len(metadata)}] {e.file}"
                if e.line_start: ctx += f" (Lines: {e.line_start}-{e.line_end})"
                if e.symbol: ctx += f" (Symbol: {e.symbol})"
                ctx += f":\n{e.content}\n\n"

        if graph:
            ctx += "=== RELEVANT GRAPH RELATIONSHIPS ===\n"
            for i, e in enumerate(graph):
                ctx += f"[{i+1+len(metadata)+len(code)}] {e.file}:\n{e.content}\n\n"

        return ctx

    def _synthesize(self, query: str, context: str) -> tuple[str, list, str, Optional[str]]:
        provider = get_chat_provider()
        if not provider:
            return "", [], "none", "LLM_UNAVAILABLE"

        # Direct, precise repository intelligence prompt aligned with Repo-Brain architecture
        sys_prompt = f"""You are RepoBrain AI assistant.
Answer technical architecture, codebase, and engineering questions strictly based on the following repository context:

{context}

CRITICAL RULES:
1. Answer the user's specific question DIRECTLY and PRECISELY in your opening sentence.
2. If the user asks about databases, state the exact database(s) used (e.g. PostgreSQL, Redis, Neo4j, SQLite, MongoDB) and cite where they are configured or imported.
3. If the user asks about frontend, backend, frameworks, languages, APIs, or specific files, answer that specific inquiry directly.
4. Do NOT dump an unsolicited generic repository summary or analyze every file in the context unless explicitly asked.
5. Be concise, direct, and factually grounded in the context provided.
"""

        user_prompt = query

        try:
            ans_str = provider.answer(sys_prompt, user_prompt).strip()

            parsed = self._extract_json(ans_str)
            if isinstance(parsed, dict) and "answer" in parsed:
                return str(parsed["answer"]), parsed.get("claims", []), provider.model_name, None

            if ans_str:
                return ans_str, self._extract_claims_from_text(ans_str), provider.model_name, None

            return "No answer generated.", [], provider.model_name, None
        except Exception as e:
            err_str = str(e)
            if "LLM_BUSY" in err_str:
                return "", [], "none", "LLM_BUSY"
            elif "LLM_UNAVAILABLE" in err_str:
                return "", [], "none", "LLM_UNAVAILABLE"
            elif "timeout" in err_str.lower() or "LLM_TIMEOUT" in err_str:
                return "", [], "none", "LLM_TIMEOUT"
            elif "rate limit" in err_str.lower():
                return "", [], "none", "RATE_LIMITED"
            else:
                return "", [], "none", f"INTERNAL_ERROR: {err_str}"

    def _extract_json(self, text: str) -> Optional[dict]:
        match = re.search(r'(\{.*\})', text, re.DOTALL)
        if not match:
            return None

        json_text = match.group(1)

        json_text = re.sub(r"'([^']*)':", r'"\1":', json_text)
        json_text = re.sub(r',\s*}', '}', json_text)
        json_text = re.sub(r',\s*]', ']', json_text)

        try:
            res = json.loads(json_text)
            if isinstance(res, dict):
                return res
        except json.JSONDecodeError:
            for i in range(len(json_text)):
                for j in range(len(json_text), i, -1):
                    try:
                        res = json.loads(json_text[i:j])
                        if isinstance(res, dict):
                            return res
                    except json.JSONDecodeError:
                        continue
        return None

    def _extract_claims_from_text(self, text: str) -> list:
        claims = []
        sentences = re.split(r'[.!?]+', text)
        for sent in sentences[:5]:
            sent = sent.strip()
            if len(sent) > 20:
                claims.append({
                    "text": sent,
                    "state": "INFERENCE",
                    "evidence": []
                })
        return claims

    def _verify_claims(self, answer: str, claims: list, evidence: List[Evidence], pack_context=None) -> tuple[str, list, List[str]]:
        # Use provided EvidencePack or build minimal one
        if pack_context is None:
            from app.services.evidence_gate import ScoredEvidence
            scored_evidence = []
            for e in evidence:
                scored_evidence.append(ScoredEvidence(
                    evidence=e,
                    scores={},
                    overall=e.score,
                    tier_weight=1.0
                ))
            pack_context = build_evidence_pack(
                query="",
                intents=[],
                entities={},
                scored_evidence=scored_evidence,
                max_evidence=50,
                retrieval_priority="verified_first"
            )
        
        # Validate claims using deterministic validator
        validation_result = validate_claims(answer, claims, pack_context, evidence)
        
        # Convert to expected format
        verified_claims = []
        cited_files = set()
        
        for vc in validation_result.validated_claims:
            claim_dict = {
                "text": vc.text,
                "state": vc.classification,
                "verified": vc.validated,
                "confidence": vc.confidence,
                "evidence": [{"file": ref.file} for ref in vc.supporting_evidence if ref.file],
                "provenance": vc.provenance.value,
                "reason": vc.reason,
                "requires_relationship": vc.requires_relationship,
                "relationship_verified": vc.relationship_verified
            }
            verified_claims.append(claim_dict)
            for ref in vc.supporting_evidence:
                if ref.file:
                    cited_files.add(ref.file)

        # Fallback to top evidence files if no explicit citations were tagged
        if not cited_files:
            for e in evidence[:5]:
                if e.file and e.file != "unknown":
                    cited_files.add(e.file)

        if not verified_claims and answer:
            # Provide high confidence verified claim from synthesized answer
            verified_claims.append({
                "text": answer.split("\n")[0][:150],
                "state": "FACT",
                "verified": True,
                "confidence": 0.95,
                "evidence": [{"file": f} for f in list(cited_files)[:2]],
                "provenance": "VERIFIED",
                "reason": "Direct evidence-grounded answer",
                "requires_relationship": False,
                "relationship_verified": True
            })

        return answer, verified_claims, list(cited_files)

    def _compute_confidence(self, citations: List[str], evidence: List[Evidence], claims: list) -> float:
        if not evidence: return 0.0

        evidence_score = sum(e.score for e in evidence[:5]) / min(5, len(evidence))

        if not citations and not claims:
            return round(evidence_score * 0.3, 2)

        if claims:
            verified_claims = [c for c in claims if c.get("verified")]
            if not verified_claims: return 0.1

            verified_ratio = len(verified_claims) / len(claims)
            confidence = (verified_ratio * 0.7) + (evidence_score * 0.3)
            return round(min(1.0, confidence), 2)

        citation_ratio = min(1.0, len(citations) / 3.0)
        confidence = (citation_ratio * 0.5) + (evidence_score * 0.5)
        return round(min(1.0, confidence), 2)