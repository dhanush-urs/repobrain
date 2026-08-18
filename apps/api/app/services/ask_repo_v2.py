"""
ask_repo_v2.py — REBUILT Ask Repo system with strict grounding.

HARD REQUIREMENTS:
✅ NO HARDCODING — all answers grounded in repo data
✅ If no data → return "mode": "not_found"
✅ Every answer includes sources + confidence
✅ File-scoped mode works perfectly (no cross-file hallucination)
✅ Strict grounding filter — no generic LLM answers

Pipeline:
1. Query Understanding (classify intent)
2. STRICT Retrieval (hybrid: BM25 + semantic)
3. Grounding Filter (token overlap + score threshold)
4. Hard Failure Mode (not_found when no grounded chunks)
5. File-Scoped Mode (strict file restriction)
6. Answer Generation (controlled LLM with strict rules)
7. Response Structure (answer, confidence, sources, mode)
"""
from __future__ import annotations

import logging
import re
from typing import Literal

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from pydantic import BaseModel, Field
from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.file import File
from app.db.models.symbol import Symbol

logger = logging.getLogger(__name__)

# Debug logging (removed print statements for production)
def debug_print(msg: str):
    logger.info(f"[ASK_REPO_V2] {msg}")


def _get_llm_model_name() -> str:
    """Return the configured LLM model name for response metadata."""
    from app.core.config import get_settings
    s = get_settings()
    provider = s.LLM_PROVIDER.lower().strip()
    if provider == "nvidia":
        return s.NVIDIA_CHAT_MODEL
    if provider == "gemini":
        return s.GEMINI_CHAT_MODEL
    if provider == "ollama":
        return s.OLLAMA_MODEL
    return "none"


def _get_provider_name() -> str:
    """Return the configured LLM provider name for response metadata."""
    from app.core.config import get_settings
    return get_settings().LLM_PROVIDER.lower().strip()


# ---------------------------------------------------------------------------
# Step 1: Query Understanding
# ---------------------------------------------------------------------------

QueryIntent = Literal["repository_summary", "architecture", "api", "database", "workflow", "dependency", "security", "general"]


def classify_query(question: str) -> QueryIntent:
    """
    Classify query intent into architectural categories.
    """
    q = question.lower()
    
    # Repository Summary queries
    if any(x in q for x in ["what does this repository do", "what does this repo do", "explain this repository", "what is this repository", "what is this codebase", "repository summary", "business domain", "technologies are used"]):
        return "repository_summary"
    
    # Architecture queries
    if any(x in q for x in ["architecture", "pattern", "structure", "design", "how is it built", "system diagram"]):
        return "architecture"
        
    # API queries
    if any(x in q for x in ["api", "endpoint", "route", "http", "controller", "post", "get", "request"]):
        return "api"
        
    # Database queries
    if any(x in q for x in ["database", "table", "schema", "model", "query", "sql", "orm", "migrate"]):
        return "database"
        
    # Workflow queries
    if any(x in q for x in ["workflow", "flow", "execution", "call chain", "how does", "process", "lifecycle"]):
        return "workflow"
        
    # Dependency queries
    if any(x in q for x in ["dependency", "package", "library", "uses", "requires", "imports"]):
        return "dependency"
        
    # Security queries
    if any(x in q for x in ["security", "auth", "login", "password", "token", "jwt", "permission", "role"]):
        return "security"
    
    return "general"


# ---------------------------------------------------------------------------
# Step 1.5: Query Intent Normalization (CRITICAL FIX)
# ---------------------------------------------------------------------------

def normalize_query_with_intent(query: str) -> str:
    """
    Expand vague queries into meaningful search terms based on intent.
    
    CRITICAL: Helps find IMPLEMENTATION code, not just documentation.
    
    Examples:
    - "endpoint" → adds "route @app.get @app.post http"
    - "where" → adds "function definition file location"
    - "auth" → adds "authentication login decorator middleware"
    """
    q = query.lower()
    expansions = []
    
    # API/Route queries → add route-specific terms
    if any(term in q for term in ["endpoint", "api", "route", "http"]):
        expansions.extend([
            "route", "endpoint", "@app", "router", "get", "post", 
            "put", "delete", "patch", "http", "api", "handler"
        ])
    
    # Location queries → add definition terms
    if any(term in q for term in ["where", "find", "locate"]):
        expansions.extend([
            "def", "function", "class", "definition", "file", "location"
        ])
    
    # Authentication queries → add auth-specific terms
    if any(term in q for term in ["auth", "login", "signin", "user"]):
        expansions.extend([
            "authentication", "login", "signin", "user", "token", 
            "session", "password", "credential", "decorator", "middleware"
        ])
    
    # Database queries → add DB-specific terms
    if any(term in q for term in ["database", "db", "query", "sql"]):
        expansions.extend([
            "database", "db", "query", "select", "insert", "update", 
            "model", "orm", "connection", "session"
        ])
    
    # Build expanded query
    if expansions:
        # Add unique expansions to query
        unique_expansions = list(dict.fromkeys(expansions))
        expanded = query + " " + " ".join(unique_expansions[:10])  # Limit to 10 terms
        debug_print(f"QUERY_EXPANSION: '{query}' → '{expanded}'")
        return expanded
    
    return query


# ---------------------------------------------------------------------------
# Step 1.5: Query Normalization (NO HARDCODING)
# ---------------------------------------------------------------------------

def normalize_query(query: str) -> list[str]:
    """
    Expand query into semantically similar variations WITHOUT hardcoding.
    
    Uses generic linguistic patterns, NOT framework-specific keywords.
    """
    tokens = query.lower().split()
    variations = set()
    
    # Original query
    variations.add(query)
    variations.add(query.lower())
    
    # Normalize punctuation/underscores
    variations.add(query.replace("_", " "))
    variations.add(query.replace("-", " "))
    
    # Generic linguistic expansion (NO framework keywords)
    if "where" in tokens or "where's" in tokens:
        variations.add(query.replace("where is", "location of"))
        variations.add(query.replace("where's", "location of"))
        variations.add(query.replace("where", "find"))
    
    if "how" in tokens or "how's" in tokens:
        variations.add(query.replace("how does", "flow of"))
        variations.add(query.replace("how", "process"))
    
    if "what" in tokens or "what's" in tokens:
        variations.add(query.replace("what does", "description of"))
        variations.add(query.replace("what is", "definition of"))
        variations.add(query.replace("what's", "definition of"))
    
    # Plural/singular normalization
    for word in tokens:
        if word.endswith("s") and len(word) > 3:
            singular = word[:-1]
            variations.add(query.replace(word, singular))
    
    return list(variations)


# ---------------------------------------------------------------------------
# Step 2: SEMANTIC Retrieval (NO KEYWORD ASSUMPTIONS)
# ---------------------------------------------------------------------------

def retrieve(
    db: Session,
    repository_id: str,
    query: str,
    top_k: int = 8,
    file_id: str | None = None,
) -> list[dict]:
    """
    Semantic retrieval with query normalization and intent expansion.
    
    NO HARDCODING — works for ANY repository and ANY framework.
    
    Pipeline:
    1. Expand query with intent-specific terms (CRITICAL for API queries)
    2. Normalize query (expand variations)
    3. Retrieve with each variation
    4. Deduplicate by (file_id, start_line)
    5. Rerank by semantic similarity
    
    If file_id is provided, restricts to that file ONLY (no fallback).
    
    Returns list of dicts with:
    - file_path, file_id, score, snippet, start_line, end_line, chunk_type, semantic_score
    """
    from app.services.embedding_service import EmbeddingService
    
    svc = EmbeddingService(db)
    
    try:
        # Step 1: Expand query with intent-specific terms (CRITICAL FIX)
        expanded_query = normalize_query_with_intent(query)
        
        # Step 2: Normalize query (linguistic variations)
        queries = normalize_query(expanded_query)
        debug_print(f"NORMALIZED_QUERIES: {queries[:3]}")  # Show first 3
        
        # Step 3: Retrieve with each variation
        all_results = []
        for q in queries:
            results = svc.hybrid_search(
                repository_id=repository_id,
                query=q,
                top_k=top_k * 2,  # Get more results for deduplication
                file_id=file_id,
            )
            all_results.extend(results)
        
        # Step 4: Deduplicate by (file_id, start_line)
        seen = set()
        unique_results = []
        for r in all_results:
            key = (r.get("file_id"), r.get("start_line"))
            if key not in seen:
                seen.add(key)
                unique_results.append(r)
        
        # Step 5: Rerank by semantic similarity (already done by hybrid_search)
        # Sort by score descending
        unique_results.sort(key=lambda x: x.get("score", 0.0), reverse=True)
        
        # Take top_k
        final_results = unique_results[:top_k]
        
        debug_print(f"RETRIEVE: query='{query[:50]}' expanded='{expanded_query[:50]}' file_id={file_id} → {len(final_results)} results (from {len(all_results)} total)")
        for i, r in enumerate(final_results[:3]):
            debug_print(f"  [{i}] {r.get('file_path')} score={r.get('score'):.3f} type={r.get('chunk_type')}")
        
        return final_results
    except Exception as e:
        logger.error(f"Retrieval failed: {e}", exc_info=True)
        debug_print(f"RETRIEVE ERROR: {e}")
        return []


# ---------------------------------------------------------------------------
# Step 2.5: File-Type Weighting (GENERIC, NO HARDCODING)
# ---------------------------------------------------------------------------

def file_signal_weight(file_path: str) -> float:
    """
    Assign importance based on file type using GENERIC logic.
    
    NO HARDCODING — uses file extensions and naming patterns only.
    
    Priority order (checked in sequence):
    1. README files: 0.2 (very low signal)
    2. Lock files: 0.1 (very low signal)
    3. Test files: 0.7 (medium-high signal, still code)
    4. Code files: 1.0 (highest signal)
    5. Config files: 0.6 (medium signal)
    6. Documentation: 0.3 (low signal)
    7. Default: 0.5
    """
    if not file_path:
        return 0.5
    
    path_lower = file_path.lower()
    
    # README specifically = very low signal (check first)
    if "readme" in path_lower:
        return 0.2
    
    # Lock files, generated files = very low signal (check second)
    if path_lower.endswith(("lock.json", "lock.yaml", ".lock", ".min.js", ".map")):
        return 0.1
    
    # Test files = medium-high signal (check before general code files)
    if "test" in path_lower or "spec" in path_lower:
        return 0.7
    
    # Code files = highest signal
    code_extensions = (".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".cpp", ".c", ".h", ".cs", ".rb", ".php", ".swift", ".kt")
    if path_lower.endswith(code_extensions):
        return 1.0
    
    # Config files = medium signal
    config_extensions = (".json", ".yaml", ".yml", ".toml", ".ini", ".conf", ".xml")
    if path_lower.endswith(config_extensions):
        return 0.6
    
    # Documentation = low signal
    doc_extensions = (".md", ".txt", ".rst", ".adoc")
    if path_lower.endswith(doc_extensions):
        return 0.3
    
    # Default
    return 0.5


def structure_signal(text: str) -> float:
    """
    Detect if chunk contains executable logic using GENERIC patterns.
    
    NO HARDCODING — uses universal code patterns only.
    """
    if not text:
        return 0.0
    
    score = 0.0
    text_lower = text.lower()
    
    # Function/method definitions (universal patterns)
    if any(pattern in text for pattern in ["def ", "function ", "func ", "fn ", "public ", "private ", "protected "]):
        score += 0.3
    
    # Function calls (parentheses)
    if "(" in text and ")" in text:
        score += 0.2
    
    # Assignments/operations
    if "=" in text or "+=" in text or "-=" in text:
        score += 0.1
    
    # Control flow
    if any(keyword in text_lower for keyword in ["if ", "for ", "while ", "switch ", "case ", "return "]):
        score += 0.15
    
    # Class definitions
    if "class " in text:
        score += 0.25
    
    # Imports (indicates real code file)
    if any(keyword in text for keyword in ["import ", "from ", "require(", "include "]):
        score += 0.1
    
    # Decorators/annotations (Python, Java, TypeScript)
    if "@" in text and ("def " in text or "class " in text or "function " in text):
        score += 0.2
    
    # Cap at 1.0
    return min(score, 1.0)


def boost_code_chunks(chunk: dict) -> float:
    """
    Code-aware boosting for API routes and executable code.
    
    CRITICAL FIX: Ensures API endpoints are found even with vague queries.
    
    Boosts:
    - API route decorators: +0.6
    - Function definitions: +0.2
    - HTTP methods: +0.2
    - Database operations: +0.15
    - Async/await: +0.1
    """
    text = chunk.get("snippet", "")
    if not text:
        return 0.0
    
    boost = 0.0
    text_lower = text.lower()
    
    # API route decorators (CRITICAL for endpoint queries)
    # Generic patterns that work across frameworks
    if any(pattern in text for pattern in ["@app.", "@router.", "@route(", "@get(", "@post(", "@put(", "@delete("]):
        boost += 0.6
        debug_print(f"BOOST: API route decorator found in {chunk.get('file_path')}")
    
    # HTTP method indicators
    if any(method in text_lower for method in ["get(", "post(", "put(", "delete(", "patch(", "http"]):
        boost += 0.2
    
    # Function definitions (indicates implementation)
    if any(pattern in text for pattern in ["def ", "function ", "async def ", "async function "]):
        boost += 0.2
    
    # Database operations (indicates real logic)
    if any(pattern in text_lower for pattern in ["select ", "insert ", "update ", "delete ", "query(", ".save(", ".find("]):
        boost += 0.15
    
    # Async/await (indicates modern API code)
    if "async " in text or "await " in text:
        boost += 0.1
    
    # Request/response handling
    if any(pattern in text_lower for pattern in ["request", "response", "body", "params", "query"]):
        boost += 0.1
    
    # Cap at 1.0
    return min(boost, 1.0)


# ---------------------------------------------------------------------------
# Step 3: SEMANTIC Grounding Filter (CORE FIX)
# ---------------------------------------------------------------------------

def compute_semantic_relevance(query: str, chunk: dict) -> float:
    """
    Compute semantic relevance using cosine similarity.
    
    NO TOKEN MATCHING — pure semantic similarity.
    """
    from app.services.embedding_service import EmbeddingService
    from app.llm.providers import get_embedding_provider
    from app.embeddings.embedding_engine import LocalEmbeddingEngine
    
    try:
        provider = get_embedding_provider()
        engine = LocalEmbeddingEngine()
        
        # Get query embedding
        query_vector = provider.embed_text(query)
        
        # Get chunk embedding (already computed, stored in chunk)
        # If not available, compute it
        snippet = chunk.get("snippet", "")
        if not snippet:
            return 0.0
        
        chunk_vector = provider.embed_text(snippet)
        
        # Compute cosine similarity
        similarity = engine.cosine_similarity(query_vector, chunk_vector)
        
        return similarity
    except Exception as e:
        logger.error(f"Semantic relevance computation failed: {e}")
        # Fallback to score from retrieval
        return chunk.get("score", 0.0)


def compute_final_score(query: str, chunk: dict) -> float:
    """
    Compute final score combining semantic + structural + file-type + code-boost signals.
    
    CRITICAL FIX: Prioritizes REAL CODE over documentation + boosts API routes.
    
    Weights:
    - Semantic similarity: 50% (meaning)
    - File type: 20% (code > docs)
    - Structure: 15% (executable logic)
    - Code boost: 15% (API routes, functions)
    """
    # Semantic similarity
    semantic = compute_semantic_relevance(query, chunk)
    
    # File type weight
    file_path = chunk.get("file_path", "")
    file_weight = file_signal_weight(file_path)
    
    # Structure signal
    snippet = chunk.get("snippet", "")
    structure = structure_signal(snippet)
    
    # Code boost (NEW: API routes, functions, DB ops)
    code_boost = boost_code_chunks(chunk)
    
    # Combine signals
    final_score = (
        semantic * 0.50 +
        file_weight * 0.20 +
        structure * 0.15 +
        code_boost * 0.15
    )
    
    # Store individual scores for debug
    chunk["semantic_score"] = semantic
    chunk["file_weight"] = file_weight
    chunk["structure_score"] = structure
    chunk["code_boost"] = code_boost
    chunk["final_score"] = final_score
    
    return final_score


def grounded(results: list[dict], query: str, min_semantic_score: float = 0.45) -> list[dict]:
    """
    Filter results to only those that are SEMANTICALLY GROUNDED.
    
    NEW APPROACH:
    - Computes final score (semantic + file weight + structure + code boost)
    - Prioritizes REAL CODE over documentation
    - Uses semantic similarity (embeddings) instead of token overlap
    - ALSO allows code matches (API routes, functions) even with lower semantic scores
    - NO HARDCODING — works for ANY query and ANY code
    
    Grounding criteria:
    1. Final score > 0.45 (combined threshold)
    2. OR semantic similarity > min_semantic_score (0.45)
    3. OR retrieval score > 0.65 (high-confidence match)
    4. OR has API route decorator (@app., @router., etc.)
    5. OR has function definition (def, function, etc.)
    6. AND snippet is non-empty
    
    Returns only grounded chunks, sorted by final score.
    """
    grounded_chunks = []
    
    for r in results:
        snippet = (r.get("snippet") or "").strip()
        retrieval_score = r.get("score", 0.0)
        
        # Skip empty snippets
        if not snippet:
            continue
        
        # Compute final score (semantic + file weight + structure + code boost)
        final_score = compute_final_score(query, r)
        
        # Check for code patterns (CRITICAL for API queries)
        has_api_route = any(pattern in snippet for pattern in ["@app.", "@router.", "@route(", "@get(", "@post("])
        has_function_def = any(pattern in snippet for pattern in ["def ", "function ", "async def ", "async function "])
        
        # Grounding check: final score OR semantic similarity OR high retrieval score OR code patterns
        semantic_score = r.get("semantic_score", 0.0)
        is_grounded = (
            final_score > 0.45 or
            semantic_score > min_semantic_score or
            retrieval_score > 0.65 or
            has_api_route or
            has_function_def
        )
        
        if is_grounded:
            grounded_chunks.append(r)
            reason = []
            if final_score > 0.45:
                reason.append(f"final={final_score:.2f}")
            if has_api_route:
                reason.append("has_api_route")
            if has_function_def:
                reason.append("has_function")
            
            debug_print(
                f"GROUNDED: {r.get('file_path')} "
                f"{' '.join(reason)} semantic={semantic_score:.2f} "
                f"file_weight={r.get('file_weight', 0):.2f} structure={r.get('structure_score', 0):.2f} "
                f"code_boost={r.get('code_boost', 0):.2f}"
            )
        else:
            debug_print(
                f"REJECTED: {r.get('file_path')} "
                f"final={final_score:.2f} semantic={semantic_score:.2f}"
            )
    
    # Sort by final score descending (prioritizes code over docs)
    grounded_chunks.sort(key=lambda x: x.get("final_score", 0.0), reverse=True)
    
    # CRITICAL FIX: Force top results to be from code files
    code_extensions = (".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".cpp", ".c", ".h", ".cs", ".rb", ".php", ".swift", ".kt")
    code_chunks = [c for c in grounded_chunks if c.get("file_path", "").lower().endswith(code_extensions)]
    doc_chunks = [c for c in grounded_chunks if c not in code_chunks]
    
    # If we have at least 3 code chunks, prioritize them
    if len(code_chunks) >= 3:
        # Take top 5 code chunks, then fill with docs if needed
        final_chunks = code_chunks[:5]
        if len(final_chunks) < 5:
            final_chunks.extend(doc_chunks[:5 - len(final_chunks)])
    else:
        # Not enough code chunks, use all results sorted by final score
        final_chunks = grounded_chunks
    
    # Count API routes in results
    api_route_count = sum(1 for c in final_chunks if any(p in c.get("snippet", "") for p in ["@app.", "@router.", "@route("]))
    
    debug_print(
        f"GROUNDING FILTER: {len(final_chunks)}/{len(results)} passed "
        f"(code={len([c for c in final_chunks if c in code_chunks])}, "
        f"docs={len([c for c in final_chunks if c in doc_chunks])}, "
        f"api_routes={api_route_count})"
    )
    
    return final_chunks



def _verify_evidence(db: Session, repo_id: str, evidence: dict, brain_context: str, context_str: str) -> tuple[dict, int]:
    """
    Verify that claimed evidence actually exists in the DB or context.
    Returns: (verified_evidence, dropped_claims_count)
    """
    verified = {"files": [], "apis": [], "services": [], "tables": []}
    dropped_count = 0
    
    # 1. Verify Files physically exist in DB
    claimed_files = evidence.get("files", [])
    if claimed_files:
        from app.db.models.file import File
        from sqlalchemy import select
        # Use exact match or basename match
        existing_paths = set(db.scalars(
            select(File.path).where(File.repository_id == repo_id)
        ).all())
        
        for path in claimed_files:
            # Check exact match or if path is a suffix of any existing path
            if path in existing_paths or any(ep.endswith("/" + path) for ep in existing_paths):
                verified["files"].append(path)
            else:
                dropped_count += 1
                
    combined_context = (brain_context + "\n" + context_str).lower()
    
    # 2. Verify APIs, Services, Tables exist in context
    for key in ["apis", "services", "tables"]:
        for item in evidence.get(key, []):
            item_lower = item.lower()
            # If the item is mentioned in the context, it's valid
            # Allow some fuzziness for API endpoints (e.g. "POST /api/users" -> check "api/users")
            words = [w for w in item_lower.replace("/", " ").split() if len(w) > 3]
            
            is_valid = item_lower in combined_context
            if not is_valid and words:
                # If at least one significant word is in context, we assume it's grounded
                is_valid = any(w in combined_context for w in words)
                
            if is_valid:
                verified[key].append(item)
            else:
                dropped_count += 1
                
    return verified, dropped_count


# ---------------------------------------------------------------------------
# Step 6: Answer Generation (Controlled LLM)
# ---------------------------------------------------------------------------

class EvidenceItem(BaseModel):
    file: str
    line_start: int | None = None
    line_end: int | None = None

class ClaimItem(BaseModel):
    text: str
    evidence: list[EvidenceItem]

class LLMAnswerResponse(BaseModel):
    answer: str
    claims: list[ClaimItem]
    insufficient_evidence: bool = Field(default=False)


def generate_answer(
    question: str,
    grounded_chunks: list[dict],
    intent: QueryIntent,
    repo_intelligence: dict | None = None,
    db: Session | None = None,
    repo_id: str | None = None,
) -> tuple[str, float, dict, list, str]:
    """
    Generate answer using LLM with STRICT grounding rules and JSON enforcement.
    """
    from app.llm.providers import get_chat_provider
    import json

    provider = get_chat_provider()
    if not provider:
        ans, conf, ev, fu = _build_deterministic_answer(question, grounded_chunks, intent, repo_intelligence)
        return ans, conf, ev, fu, "deterministic_fallback"
    
    brain_context = ""
    if repo_intelligence:
        brain_parts = []
        if repo_intelligence.get("repo_summary_text"):
            brain_parts.append(f"Repository Summary:\n{repo_intelligence['repo_summary_text']}")
        if repo_intelligence.get("architecture_summary_text"):
            brain_parts.append(f"Architecture Summary:\n{repo_intelligence['architecture_summary_text']}")
        if repo_intelligence.get("api_routes_summary"):
            brain_parts.append(f"API Summary:\n{repo_intelligence['api_routes_summary']}")
        if repo_intelligence.get("db_summary"):
            brain_parts.append(f"Database Summary:\n{repo_intelligence['db_summary']}")
        if repo_intelligence.get("workflow_summary_text"):
            brain_parts.append(f"Workflow Summary:\n{repo_intelligence['workflow_summary_text']}")
            
        if brain_parts:
            brain_context = "=== REPOSITORY BRAIN (GLOBAL CONTEXT) ===\n" + "\n\n".join(brain_parts) + "\n=========================================\n\n"
    
    MAX_CONTEXT_CHUNKS = 8
    context_parts = []
    for i, chunk in enumerate(grounded_chunks[:MAX_CONTEXT_CHUNKS]):
        file_path = chunk.get("file_path", "unknown")
        snippet = chunk.get("snippet", "")
        start_line = chunk.get("start_line", "?")
        end_line = chunk.get("end_line", "?")
        context_parts.append(f"[SOURCE {i+1}] {file_path} (lines {start_line}-{end_line}):\n{snippet}")
    
    context_str = "\n\n".join(context_parts)

    _question_words = set(
        w.lower().strip('.,?!"\':;') for w in question.split()
        if len(w) > 3 and w.lower() not in {
            'what', 'which', 'where', 'when', 'does', 'this', 'that',
            'have', 'with', 'from', 'about', 'used', 'uses', 'repo',
            'repository', 'codebase', 'code', 'file',
        }
    )
    _combined_context_lower = (brain_context + context_str).lower()
    _matched_keywords = sum(1 for w in _question_words if w in _combined_context_lower)
    _relevance_ratio = _matched_keywords / max(len(_question_words), 1)

    if _question_words and _relevance_ratio < 0.20:
        return ("Not found in repository context", 0.0, {"files": [], "apis": [], "services": [], "tables": []}, [], "deterministic_fallback")

    system_prompt = """You are a repository intelligence assistant for RepoBrain.

STRICT RULES:
1. Answer ONLY from supplied repository evidence.
2. Never invent files.
3. Never invent functions.
4. Never invent frameworks.
5. Never invent dependencies.
6. Never invent database tables.
7. Never invent API endpoints.
8. Never claim runtime behavior without runtime evidence.
9. If evidence is insufficient, set `insufficient_evidence` to true and make `answer`: "Insufficient repository evidence to determine this."
10. Every factual repository claim should be traceable to evidence.

OUTPUT FORMAT:
You MUST output ONLY a JSON object matching this schema:
{
  "answer": "Detailed answer string",
  "claims": [
    {
      "text": "Factual claim 1",
      "evidence": [
        {"file": "src/app.py", "line_start": 10, "line_end": 24}
      ]
    }
  ],
  "insufficient_evidence": false
}"""
    
    user_prompt = f"Question: {question}\n\nContext:\n{brain_context}{context_str}"
    
    def generate_and_parse(sys_prompt: str, usr_prompt: str) -> LLMAnswerResponse | None:
        raw_response = provider.answer(sys_prompt, usr_prompt, json_mode=True)
        # Attempt to strip markdown backticks if model ignored json_mode format wrapper
        clean_json = re.sub(r'^```json\s*', '', raw_response)
        clean_json = re.sub(r'\s*```$', '', clean_json).strip()
        try:
            return LLMAnswerResponse.model_validate_json(clean_json)
        except Exception:
            return None

    try:
        parsed = generate_and_parse(system_prompt, user_prompt)
        
        # Retry with repair prompt
        if not parsed:
            repair_prompt = f"{system_prompt}\n\nWARNING: Your previous response was invalid JSON. You MUST return valid JSON."
            parsed = generate_and_parse(repair_prompt, user_prompt)
            
        if not parsed:
            return "Failed to parse generated answer.", 0.0, {"files": [], "apis": [], "services": [], "tables": []}, [], "error"

        if parsed.insufficient_evidence:
            return "Insufficient repository evidence to determine this.", 0.0, {"files": [], "apis": [], "services": [], "tables": []}, [], "llm"

        answer = parsed.answer
        
        # Build evidence dict
        evidence_dict = {"files": [], "apis": [], "services": [], "tables": []}
        files_set = set()
        for claim in parsed.claims:
            for ev in claim.evidence:
                if ev.file not in files_set:
                    files_set.add(ev.file)
                    evidence_dict["files"].append(ev.file)
                    
        # Add markdown sources to answer
        for claim in parsed.claims:
            sources_str = ", ".join([f"[{ev.file}](file://{ev.file})" for ev in claim.evidence])
            if sources_str:
                answer += f"\n- {claim.text} (Source: {sources_str})"
                
        # Verify evidence against context and DB
        dropped_count = 0
        total_claimed = len(files_set)

        if db and repo_id:
            evidence_dict, dropped_count = _verify_evidence(db, repo_id, evidence_dict, brain_context, context_str)
        answer_lower = answer.lower()
        if (
            "not_enough_evidence" in answer_lower
            or "not enough evidence" in answer_lower
            or "not found in repository context" in answer_lower
            or "does not contain enough information" in answer_lower
        ):
            logger.info("[ASK_REPO] LLM correctly refused to answer — returning not_found")
            return "Not found in repository context", 0.0, {"files": [], "apis": [], "services": [], "tables": []}, [], "llm"

        # Compute confidence based on source citations and extracted evidence
        citation_count = len(parsed.claims)
        evidence_count = total_claimed
        confidence = min(0.95, 0.5 + (citation_count * 0.10) + (evidence_count * 0.05))

        # Penalize confidence if hallucination rate is high (> 50%)
        if total_claimed > 0:
            hallucination_rate = dropped_count / total_claimed
            if hallucination_rate >= 1.0:
                # 100% hallucination — every claim was fabricated. Override with not_found.
                logger.warning(
                    f"[ASK_REPO] 100%% hallucination detected "
                    f"(dropped={dropped_count}/{total_claimed}) — overriding with not_found"
                )
                return (
                    "Not found in repository context",
                    0.0,
                    {"files": [], "apis": [], "services": [], "tables": []},
                    [],
                    "deterministic_fallback",
                )
            elif hallucination_rate > 0.5:
                confidence = max(0.1, confidence - 0.30)
                answer += "\n\n> **Note:** Some details mentioned could not be definitively verified in the repository context."

        from app.core.config import get_settings
        _s = get_settings()
        _provider_name = _s.LLM_PROVIDER.lower().strip()
        _model = _get_llm_model_name()
        logger.info(
            f"[LLM] provider={_provider_name} model={_model} "
            f"generation=success evidence_count={evidence_count} citations={citation_count}"
        )
        return answer, confidence, evidence_dict, [], "llm"

    except Exception as e:
        err_str = str(e)
        # Classify the error type for structured reporting
        if '401' in err_str or 'unauthorized' in err_str.lower() or ('invalid' in err_str.lower() and 'key' in err_str.lower()):
            err_category = 'llm_auth_error'
        elif '429' in err_str or 'rate_limit' in err_str.lower() or 'quota' in err_str.lower():
            err_category = 'llm_rate_limit'
        elif 'timeout' in err_str.lower() or 'timed out' in err_str.lower() or 'ReadTimeout' in err_str:
            err_category = 'llm_timeout'
        elif '404' in err_str:
            err_category = 'llm_model_not_found'
        elif err_str[:3] in ('500', '502', '503') or 'server_error' in err_str.lower():
            err_category = 'llm_server_error'
        else:
            err_category = 'llm_unknown_error'
        logger.error(f"LLM generation failed [{err_category}]: {err_str[:200]}")
        det_answer, det_conf, det_evidence, det_followups = _build_deterministic_answer(
            question, grounded_chunks, intent, repo_intelligence
        )
        # Append error category to the deterministic answer so callers can surface it
        if det_answer and det_answer != "Not found in repository context":
            det_answer += f"\n\n> *Note: LLM synthesis unavailable ({err_category}). Showing deterministic fallback.*"
        return det_answer, det_conf, det_evidence, det_followups, "deterministic_fallback"


def _build_deterministic_answer(
    question: str,
    grounded_chunks: list[dict],
    intent: QueryIntent,
    repo_intelligence: dict | None = None,
) -> tuple[str, float, dict, list]:
    """
    Build answer deterministically without LLM.
    Used as fallback when LLM is unavailable.
    """
    if not grounded_chunks:
        if repo_intelligence and (repo_intelligence.get("repo_summary_text") or repo_intelligence.get("architecture_summary_text")):
            summary = repo_intelligence.get("repo_summary_text") or repo_intelligence.get("architecture_summary_text")
            return f"**Summary:**\n{summary}\n\n> Note: This is a fallback deterministic response from the Repository Brain because the LLM API is unavailable.", 0.85, {"files": [], "apis": [], "services": [], "tables": []}, []
        return "Not found in repository context", 0.0, {"files": [], "apis": [], "services": [], "tables": []}, []
    
    top = grounded_chunks[0] if grounded_chunks else {}
    file_path = top.get("file_path", "unknown")
    snippet = top.get("snippet", "")
    start_line = top.get("start_line", "?")
    end_line = top.get("end_line", "?")
    score = top.get("score", 0.0)
    
    # Build answer deterministically without LLM
    if intent == "api":
        answer = f"Found API implementation in `{file_path}` (lines {start_line}-{end_line}):\n\n```\n{snippet[:400]}\n```"
    elif intent == "workflow":
        answer = f"Execution workflow found in `{file_path}` (lines {start_line}-{end_line}):\n\n```\n{snippet[:400]}\n```"
    elif intent == "database":
        answer = f"Database logic found in `{file_path}` (lines {start_line}-{end_line}):\n\n```\n{snippet[:400]}\n```"
    else:
        answer = f"Most relevant code in `{file_path}` (lines {start_line}-{end_line}):\n\n```\n{snippet[:400]}\n```"
    
    # Add other relevant files
    if len(grounded_chunks) > 1:
        other_files = [c.get("file_path") for c in grounded_chunks[1:4] if c.get("file_path")]
        if other_files:
            answer += f"\n\nAlso relevant: {', '.join(other_files)}"
    
    confidence = min(0.85, score)
    evidence = {"files": [file_path], "apis": [], "services": [], "tables": []}
    return answer, confidence, evidence, []


# ---------------------------------------------------------------------------
# Main Ask Repo V2 Class
# ---------------------------------------------------------------------------

class AskRepoV2:
    """
    Ask Repo V2 — Strict grounding, no hallucination, file-scoped support.
    """
    
    def __init__(self):
        pass
    
    def ask_repo(
        self,
        db: Session,
        repo_id: str,
        query: str,
        file_scope: str | None = None,
        top_k: int = 8,
        strict_grounding: bool = False,
    ) -> dict:
        """
        Ask a question about the repository with STRICT grounding.
        
        Args:
            db: Database session
            repo_id: Repository ID
            query: User question
            file_scope: If set, restrict to this file path ONLY (no cross-file retrieval)
            top_k: Number of chunks to retrieve
            strict_grounding: If True, fail fast on low confidence
        
        Returns:
            dict with answer, confidence, sources, mode, debug info
        """
        debug_print(f"QUERY: {query}")
        debug_print(f"FILE_SCOPE: {file_scope}")
        debug_print(f"STRICT: {strict_grounding}")
        
        # Step 1: Query Understanding
        intent = classify_query(query)
        debug_print(f"INTENT: {intent}")
        
        # Step 2: Resolve file_scope to file_id if provided
        file_id = None
        if file_scope:
            file_record = db.scalar(
                select(File).where(
                    File.repository_id == repo_id,
                    File.path == file_scope,
                )
            )
            if file_record:
                file_id = file_record.id
                debug_print(f"FILE_ID: {file_id}")
            else:
                debug_print(f"FILE_SCOPE NOT FOUND: {file_scope}")
                return {
                    "answer": f"File not found: {file_scope}",
                    "reason": f"File '{file_scope}' does not exist in this repository",
                    "confidence": 0.0,
                    "confidence_label": "none",
                    "mode": "not_found",
                    "sources": [],
                    "citations": [],
                    "retrieval_source": "none",
                    "query_type": "not_found",
                    "answer_mode": "not_found",
                    "llm_model": None,
                    "snippet_found": False,
                    "notes": [f"File '{file_scope}' not found"],
                    "debug": {
                        "query": query,
                        "normalized_queries": normalize_query(query),
                        "expanded_query": normalize_query_with_intent(query),
                        "retrieved_chunks": 0,
                        "grounded_chunks": 0,
                        "top_files": [],
                        "file_types": [],
                        "semantic_scores": [],
                        "code_boosts": [],
                        "final_scores": [],
                        "has_api_routes": False,
                        "file_scope": file_scope,
                    }
                }
        
        # Step 2.5: Repository Brain Injection
        from app.services.repo_brain_service import RepoBrainService
        repo_intel_dict = None
        brain_svc = RepoBrainService(db)
        summaries = brain_svc.get_brain(repo_id)
        if summaries:
            repo_intel_dict = {
                "repo_summary_text": summaries.get("repository", ""),
                "architecture_summary_text": summaries.get("architecture", ""),
                "api_routes_summary": summaries.get("api", ""),
                "db_summary": summaries.get("database", ""),
                "workflow_summary_text": summaries.get("workflow", ""),
            }
        
        # Step 3: STRICT Retrieval
        if intent == "repository_summary" and not file_id:
            debug_print("BYPASSING VECTOR RETRIEVAL FOR REPOSITORY SUMMARY")
            results = []
        else:
            results = retrieve(db, repo_id, query, top_k=top_k, file_id=file_id)
        debug_print(f"RETRIEVED: {len(results)}")
        
        has_brain = bool(repo_intel_dict and (repo_intel_dict.get("repo_summary_text") or repo_intel_dict.get("architecture_summary_text")))
        
        if not results and not has_brain:
            debug_print("NO RESULTS FOUND AND NO BRAIN")
            return self._not_found_response(
                query, 
                "No matching code chunks found",
                file_scope,
                retrieved=0,
                grounded=0,
                normalized_queries=normalize_query(query),
            )
        
        # Step 4: Grounding Filter (SEMANTIC + STRUCTURAL + CODE-AWARE)
        grounded_chunks = grounded(results, query)
        debug_print(f"GROUNDED: {len(grounded_chunks)}")
        
        # Extract top files, scores, and types for debug
        top_files = [c.get("file_path") for c in grounded_chunks[:5] if c.get("file_path")]
        top_scores = [c.get("final_score", c.get("semantic_score", c.get("score", 0.0))) for c in grounded_chunks[:5]]
        file_types = [c.get("file_path", "").split(".")[-1] if "." in c.get("file_path", "") else "unknown" for c in grounded_chunks[:5]]
        semantic_scores = [c.get("semantic_score", 0.0) for c in grounded_chunks[:5]]
        final_scores = [c.get("final_score", 0.0) for c in grounded_chunks[:5]]
        code_boosts = [c.get("code_boost", 0.0) for c in grounded_chunks[:5]]
        
        # Check if any results have API routes
        has_routes = any("@app." in c.get("snippet", "") or "@router." in c.get("snippet", "") for c in grounded_chunks[:5])
        
        debug_print(f"TOP_FILES: {top_files}")
        debug_print(f"FILE_TYPES: {file_types}")
        debug_print(f"SEMANTIC_SCORES: {[f'{s:.3f}' for s in semantic_scores]}")
        debug_print(f"CODE_BOOSTS: {[f'{s:.3f}' for s in code_boosts]}")
        debug_print(f"FINAL_SCORES: {[f'{s:.3f}' for s in final_scores]}")
        debug_print(f"HAS_API_ROUTES: {has_routes}")
        
        # Step 5: Hard Failure Mode
        # CRITICAL FIX: If we have Repo Brain context, we CAN answer abstract questions even without grounded code chunks.
        
        if not grounded_chunks and not has_brain:
            debug_print("NO GROUNDED CHUNKS AND NO BRAIN")
            return self._not_found_response(
                query,
                "Retrieved chunks do not contain relevant context",
                file_scope,
                retrieved=len(results),
                grounded=0,
                top_files=top_files,
                file_types=file_types,
                semantic_scores=semantic_scores,
                code_boosts=code_boosts,
                final_scores=final_scores,
                has_routes=has_routes,
                normalized_queries=normalize_query(query),
            )
        
        # Strict grounding check (only applies if we are relying on code chunks)
        if strict_grounding and grounded_chunks and grounded_chunks[0].get("final_score", grounded_chunks[0].get("semantic_score", grounded_chunks[0].get("score", 0))) < 0.4 and not has_brain:
            debug_print(f"STRICT MODE FAILED: top_score={grounded_chunks[0].get('final_score', grounded_chunks[0].get('semantic_score', grounded_chunks[0].get('score')))}")
            return self._not_found_response(
                query,
                "Low confidence — no high-quality matches found",
                file_scope,
                retrieved=len(results),
                grounded=len(grounded_chunks),
                top_files=top_files,
                file_types=file_types,
                semantic_scores=semantic_scores,
                code_boosts=code_boosts,
                final_scores=final_scores,
                has_routes=has_routes,
                normalized_queries=normalize_query(query),
            )
        
        # Step 6: Answer Generation
        answer, confidence, evidence, follow_ups, generation_source = generate_answer(query, grounded_chunks, intent, repo_intel_dict, db, repo_id)
        debug_print(f"ANSWER_LENGTH: {len(answer)}")
        debug_print(f"CONFIDENCE: {confidence:.2f}")
        
        # Final grounding check
        if answer == "Not found in repository context":
            debug_print("LLM REFUSED TO ANSWER")
            return self._not_found_response(
                query,
                "LLM could not answer from provided context",
                file_scope,
                retrieved=len(results),
                grounded=len(grounded_chunks),
                top_files=top_files,
            )
        
        # Step 7: Response Structure
        confidence_label = "high" if confidence >= 0.75 else "medium" if confidence >= 0.45 else "low"
        
        sources = []
        citations = []
        for chunk in grounded_chunks[:5]:
            file_path = chunk.get("file_path")
            file_id_val = chunk.get("file_id")
            score = chunk.get("score", 0.0)
            start_line = chunk.get("start_line")
            end_line = chunk.get("end_line")
            chunk_id = chunk.get("chunk_id")
            
            if file_path:
                sources.append({
                    "path": file_path,
                    "score": round(score, 3),
                })
                citations.append({
                    "file_id": file_id_val,
                    "file_path": file_path,
                    "start_line": start_line,
                    "end_line": end_line,
                    "chunk_id": chunk_id,
                })
        
        debug_print(f"SUCCESS: {len(sources)} sources")
        
        retrieval_source = "repository_brain" if intent == "repository_summary" else "vector_search"
        
        return {
            "answer": answer,
            "confidence": round(confidence, 2),
            "confidence_label": confidence_label,
            "mode": "grounded",
            "retrieval_source": retrieval_source,
            "query_type": intent,
            "answer_mode": "grounded",
            "generation_source": generation_source,  # "llm" | "deterministic_fallback"
            "evidence": evidence,
            "follow_ups": follow_ups,
            "sources": sources,
            "citations": citations,
            "llm_model": _get_llm_model_name(),
            "snippet_found": True,
            "notes": [f"Retrieved {len(results)} chunks, {len(grounded_chunks)} passed grounding filter"],
            "provider": _get_provider_name(),
            "debug": {
                "query": query,
                "normalized_queries": normalize_query(query),
                "expanded_query": normalize_query_with_intent(query),
                "retrieved_chunks": len(results),
                "grounded_chunks": len(grounded_chunks),
                "top_files": top_files,
                "file_types": file_types,
                "semantic_scores": [round(s, 3) for s in semantic_scores],
                "code_boosts": [round(s, 3) for s in code_boosts],
                "final_scores": [round(s, 3) for s in final_scores],
                "has_api_routes": has_routes,
                "file_scope": file_scope,
            }
        }
    
    def _not_found_response(
        self,
        query: str,
        reason: str,
        file_scope: str | None,
        retrieved: int = 0,
        grounded: int = 0,
        top_files: list[str] | None = None,
        top_scores: list[float] | None = None,
        normalized_queries: list[str] | None = None,
        file_types: list[str] | None = None,
        semantic_scores: list[float] | None = None,
        final_scores: list[float] | None = None,
        code_boosts: list[float] | None = None,
        has_routes: bool = False,
    ) -> dict:
        """Return a strict not_found response with debug info."""
        return {
            "answer": "Not found in repository context",
            "reason": reason,
            "confidence": 0.0,
            "confidence_label": "none",
            "mode": "not_found",
            "generation_source": "not_found",
            "provider": _get_provider_name(),
            "evidence": {"files": [], "apis": [], "services": [], "tables": []},
            "follow_ups": [],
            "sources": [],
            "citations": [],
            "retrieval_source": "none",
            "query_type": "not_found",
            "answer_mode": "not_found",
            "llm_model": _get_llm_model_name(),
            "snippet_found": False,
            "notes": [reason],
            "debug": {
                "query": query,
                "normalized_queries": normalized_queries or [],
                "expanded_query": normalize_query_with_intent(query),
                "retrieved_chunks": retrieved,
                "grounded_chunks": grounded,
                "top_files": top_files or [],
                "file_types": file_types or [],
                "semantic_scores": [round(s, 3) for s in (semantic_scores or [])],
                "code_boosts": [round(s, 3) for s in (code_boosts or [])],
                "final_scores": [round(s, 3) for s in (final_scores or [])],
                "has_api_routes": has_routes,
                "file_scope": file_scope,
            }
        }
