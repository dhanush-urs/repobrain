import logging
import json
import re
import time
from typing import Literal, Dict, Any, List, Optional
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import select, func, or_

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.embedding_chunk import EmbeddingChunk
from app.llm.providers import get_chat_provider
from app.services.repository_service import RepositoryService
from app.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)

class Evidence(BaseModel):
    source: str
    file: str
    symbol: Optional[str] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    content: str
    score: float = 1.0
    retrieval_method: str
    relationships: List[str] = []
    tier: int = 5  # Tier 1=Code, Tier 2=Config, Tier 3=Structural, Tier 4=Docs, Tier 5=Semantic

class AskRepoPipeline:
    def __init__(self, db: Session):
        self.db = db
        self.emb_service = EmbeddingService(db)
        
    def ask(self, repo_id: str, query: str, history: List[Dict[str, Any]] = None, top_k: int = 8) -> Dict[str, Any]:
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
        
        # 5. Fallback for Repository Summary
        if not ranked_evidence and "REPOSITORY_OVERVIEW" in intents:
            ranked_evidence = self._get_deterministic_metadata(repo_id)
            
        if not ranked_evidence:
            logger.info("[ASK_REPO_PIPELINE] No evidence found.")
            return self._not_found_response(query)
            
        # 6. Context Builder
        context_str = self._build_context(ranked_evidence)
            
        # 7. LLM Synthesis
        t3 = time.time()
        answer_raw, claims_raw, llm_model, llm_error = self._synthesize(resolved_query, context_str)
        t4 = time.time()
        logger.info(f"[ASK_REPO_PIPELINE] LLM Synthesis took {t4-t3:.2f}s.")
        
        if llm_error:
            return self._error_response(query, llm_error, llm_model)
        
        # 8. Verification (Critic)
        answer_clean, claims_verified, valid_citations = self._verify_claims(answer_raw, claims_raw, ranked_evidence)
        
        # 9. Final Formatting
        confidence = self._compute_confidence(valid_citations, ranked_evidence, claims_verified)
        confidence_label = "high" if confidence > 0.8 else "medium" if confidence > 0.5 else "low"
        
        mode = "grounded"
        if not claims_verified and not valid_citations:
            confidence_label = "unverified"
            mode = "not_found"
        
        return {
            "answer": answer_clean,
            "claims": [c for c in claims_verified],
            "confidence": confidence,
            "confidence_label": confidence_label,
            "mode": mode,
            "sources": [{"path": c, "score": 1.0} for c in valid_citations],
            "citations": valid_citations,
            "evidence": [e.model_dump() for e in ranked_evidence[:15]],
            "debug": {
                "query": query,
                "resolved_query": resolved_query,
                "intents": intents,
                "evidence_count": len(ranked_evidence),
                "generation_status": "success",
                "verification_status": "passed",
                "llm_model": llm_model
            }
        }
        
    def _not_found_response(self, query: str) -> Dict[str, Any]:
        return {
            "answer": "Not found in repository context.",
            "reason": "Could not find sufficient evidence in the repository.",
            "confidence": 0.0,
            "confidence_label": "none",
            "mode": "not_found",
            "sources": [],
            "citations": [],
            "evidence": [],
            "debug": {
                "query": query,
                "intents": [],
                "evidence_count": 0,
                "generation_status": "skipped",
                "verification_status": "skipped"
            }
        }
        
    def _error_response(self, query: str, error_type: str, model: str) -> Dict[str, Any]:
        return {
            "answer": f"Generation failed: {error_type}",
            "reason": f"Provider error: {error_type}",
            "confidence": 0.0,
            "confidence_label": "none",
            "mode": error_type.lower(),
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
                    # Some items might be strings, others dicts. Handle gracefully.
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
            rewritten = self.emb_service.provider.answer(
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
        # Fast heuristic fallback if LLM is too slow for intent parsing
        q = query.lower()
        intents = []
        intent_map = {
            "REPOSITORY_OVERVIEW": ["what does this", "overview", "purpose"],
            "ARCHITECTURE": ["architecture", "structure", "components", "how does it work", "modules", "classes", "types", "methods", "functions", "objects"],
            "SECURITY": ["auth", "login", "security", "jwt", "password", "token", "encryption", "cors"],
            "DATABASE": ["database", "db", "sql", "postgres", "mysql", "mongo", "redis", "schema", "tables", "jdbc"],
            "FRAMEWORK": ["framework", "library", "react", "fastapi", "spring", "django", "express", "vue", "angular", "gui", "swing", "awt", "javafx", "tkinter", "qt", "gtk", "ui", "widget"],
            "API": ["api", "endpoints", "routes", "rest", "graphql", "http", "controller"],
            "DEPLOYMENT": ["docker", "kubernetes", "k8s", "deploy", "ci/cd", "github actions", "jenkins"]
        }
        
        for intent, keywords in intent_map.items():
            if any(x in q for x in keywords):
                intents.append(intent)
        
        if any(x in q for x in ["call", "depend", "impact", "flow"]): intents.append("DATA_FLOW")
        
        entities = {"files": [], "symbols": []}
        tokens = query.split()
        for t in tokens:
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
        
        # 1. Deterministic metadata
        meta_intents = {"REPOSITORY_OVERVIEW", "ARCHITECTURE", "DATABASE", "API", "FRAMEWORK"}
        if any(i in intents for i in meta_intents):
            evidence.extend(self._get_deterministic_metadata(repo_id))
            
        if "API" in intents:
            evidence.extend(self._get_api_endpoints(repo_id))

            
        # 2. Entity-based Lexical Search
        for f_name in entities.get("files", []):
            files = self.db.execute(select(File).where(File.repository_id == repo_id, File.path.ilike(f"%{f_name}%")).limit(3)).scalars().all()
            for f in files:
                evidence.append(Evidence(source="lexical", file=f.path, content=(f.content or "")[:2000], retrieval_method="exact_file", score=0.9, tier=1))
                
        for s_name in entities.get("symbols", []):
            symbols = self.db.execute(select(Symbol).where(Symbol.repository_id == repo_id, Symbol.name.ilike(f"%{s_name}%")).limit(3)).scalars().all()
            for s in symbols:
                if s.file:
                    symbol_content = ""
                    if s.file.content and s.start_line and s.end_line:
                        lines = s.file.content.split("\n")
                        # start_line is 1-indexed, end_line is 1-indexed (inclusive)
                        start = max(0, s.start_line - 1)
                        symbol_content = "\n".join(lines[start:s.end_line])
                    elif s.signature:
                        symbol_content = s.signature
                    
                    evidence.append(Evidence(source="lexical", file=s.file.path, symbol=s.name, content=symbol_content, line_start=s.start_line, line_end=s.end_line, retrieval_method="exact_symbol", score=0.95, tier=1))
                    self._expand_graph(repo_id, s, evidence)
        
        # 3. Hybrid Semantic Vector Search
        try:
            search_query = query
            if "FRAMEWORK" in intents:
                search_query += " gui swing awt javafx tkinter qt gtk react"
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
                    tier=5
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
            evidence.append(Evidence(
                source="graph", file=file_path or "unknown",
                content=f"{caller_name} calls {symbol.name}", 
                retrieval_method="graph_caller", score=0.8,
                relationships=[f"caller of {symbol.name}"], tier=3
            ))
            
    def _get_deterministic_metadata(self, repo_id: str) -> List[Evidence]:
        evidence = []
        # Fetch configurations and documentations dynamically based on file_kind
        docs = self.db.execute(select(File).where(File.repository_id == repo_id, File.file_kind == 'documentation').limit(3)).scalars().all()
        configs = self.db.execute(select(File).where(File.repository_id == repo_id, File.file_kind == 'config').limit(3)).scalars().all()
        
        for d in docs:
            evidence.append(Evidence(source="metadata", file=d.path, content=(d.content or "")[:1500], retrieval_method="file_kind_docs", score=0.9, tier=4))
        for c in configs:
            evidence.append(Evidence(source="metadata", file=c.path, content=(c.content or "")[:1500], retrieval_method="file_kind_config", score=0.9, tier=2))
            
        repo_service = RepositoryService(self.db)
        repo = repo_service.get_repository(repo_id)
        if repo:
            repo_info = f"Repository Name: {repo.name}\n"
            evidence.append(Evidence(source="metadata", file="[Repository Meta]", content=repo_info, retrieval_method="metadata", score=1.0, tier=2))
        
        # Also fetch orphaned metadata EmbeddingChunks (repo-level summaries with no file_id)
        # These contain structured facts like "Databases/ORMs: MySQL", "Auth Files: Login.java", etc.
        try:
            from app.db.models.embedding_chunk import EmbeddingChunk
            meta_chunks = self.db.execute(
                select(EmbeddingChunk).where(
                    EmbeddingChunk.repository_id == repo_id,
                    EmbeddingChunk.file_id == None  # noqa: E711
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
        # Search for common API annotations/decorators in symbols (e.g. @GetMapping, @app.get)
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
            # Provide explicit evidence that 0 APIs were found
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
        return deduped[:15]
        
    def _build_context(self, evidence: List[Evidence]) -> str:
        ctx = "REPOSITORY CONTEXT:\n\n"
        
        # Group by tier/source for better LLM reasoning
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
            
        sys_prompt = """You are RepoBrain, a highly accurate repository intelligence assistant.
You must ONLY answer using the provided evidence.

Distinguish between:
- FACT: Verified directly by the code/config provided.
- INFERENCE: Strongly supported but not explicitly written.
- UNKNOWN: Insufficient evidence.

Respond in strict JSON format matching this schema:
{
  "answer": "A concise, natural-language answer. State explicitly if evidence is missing.",
  "limitations": ["What cannot be verified from the evidence"],
  "claims": [
    {
      "text": "The repository uses PostgreSQL.",
      "state": "FACT",
      "evidence": [{"file": "backend/db.py", "line_start": 10, "line_end": 15}]
    }
  ]
}

IMPORTANT:
- Never fabricate file names, line numbers, or relationships.
- Do not claim a framework, API, or database exists without explicit code or config evidence.
"""
        
        user_prompt = f"Question: {query}\n\n{context}"
        
        try:
            ans_json_str = provider.answer(sys_prompt, user_prompt)
            match = re.search(r'(\{.*\})', ans_json_str, re.DOTALL)
            if match:
                ans_json_str = match.group(1)
            parsed = json.loads(ans_json_str)
            return parsed.get("answer", "No answer generated."), parsed.get("claims", []), provider.model_name, None
        except Exception as e:
            err_str = str(e).lower()
            if "timeout" in err_str:
                return "", [], provider.model_name, "LLM_TIMEOUT"
            elif "rate limit" in err_str:
                return "", [], provider.model_name, "RATE_LIMITED"
            else:
                return "", [], provider.model_name, "INTERNAL_ERROR"
            
    def _verify_claims(self, answer: str, claims: list, evidence: List[Evidence]) -> tuple[str, list, List[str]]:
        cited_files = set()
        verified_claims = []
        
        for claim in claims:
            c_text = claim.get("text", "")
            c_state = claim.get("state", "INFERENCE")
            c_ev = claim.get("evidence", [])
            
            valid = False
            matched_files = []
            for ev_citation in c_ev:
                ev_file = ev_citation.get("file") or ""
                for e in evidence:
                    efile = e.file or ""
                    if (ev_file and ev_file in efile) or (efile and efile in ev_file):
                        valid = True
                        matched_files.append(e.file)
                        cited_files.add(e.file)
            
            if valid:
                verified_claims.append({
                    "text": c_text,
                    "state": c_state,
                    "verified": True,
                    "confidence": 0.95 if c_state == "FACT" else 0.75,
                    "evidence": [{"file": f} for f in set(matched_files)]
                })
            else:
                # Downgrade claim to UNKNOWN if cited files don't exist
                verified_claims.append({
                    "text": c_text,
                    "state": "UNKNOWN",
                    "verified": False,
                    "confidence": 0.1,
                    "evidence": []
                })
                
        return answer, verified_claims, list(cited_files)
        
    def _compute_confidence(self, citations: List[str], evidence: List[Evidence], claims: list) -> float:
        if not evidence: return 0.0
        
        # Calculate base evidence score
        evidence_score = sum(e.score for e in evidence[:5]) / min(5, len(evidence))
        
        if not citations and not claims: 
            return round(evidence_score * 0.3, 2)  # Low confidence if no citations
            
        if claims:
            verified_claims = [c for c in claims if c.get("verified")]
            if not verified_claims: return 0.1
            
            verified_ratio = len(verified_claims) / len(claims)
            
            # Combine verified ratio with evidence score
            confidence = (verified_ratio * 0.7) + (evidence_score * 0.3)
            return round(min(1.0, confidence), 2)
                
        # If we have citations but no extracted claims
        citation_ratio = min(1.0, len(citations) / 3.0)
        confidence = (citation_ratio * 0.5) + (evidence_score * 0.5)
        return round(min(1.0, confidence), 2)
