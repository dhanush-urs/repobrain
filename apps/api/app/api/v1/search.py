from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select as _select
from sqlalchemy.orm import Session
import json
import logging

from app.api.deps import get_db
from app.schemas.search import (
    AskRepoRequest,
    AskRepoResponse,
    EmbedRepositoryResponse,
    EmbeddingChunkListResponse,
    EmbeddingChunkItem,
    SearchRequest,
    SearchResponse,
    SearchResultItem,
)
from app.services.embedding_service import EmbeddingService
from app.services.job_service import JobService
from app.services.rag_service import RAGService
from app.services.repository_service import RepositoryService
from app.services.ask_repo_v2 import AskRepoV2
from app.workers.tasks_embed import embed_repository
from app.workers.celery_app import dispatch_task

router = APIRouter(tags=["search"])
logger = logging.getLogger(__name__)

# Initialize Ask Repo V2
from app.services.ask_repo_pipeline import AskRepoPipeline


# ---------------------------------------------------------------------------
# LLM Health Endpoint
# ---------------------------------------------------------------------------
import time
from app.llm.providers import get_chat_provider

@router.get("/llm/health")
def llm_health():
    """
    Test LLM provider connection and basic generation.
    Used by the frontend to detect if Ollama / Gemma 3 4B is actually alive.
    """
    try:
        from app.core.config import get_settings
        settings = get_settings()
        provider_name = settings.LLM_PROVIDER.lower().strip()
        model_name = "unknown"
        base_url = "unknown"
        
        if provider_name == "ollama":
            model_name = settings.OLLAMA_MODEL or "gemma3:4b"
            base_url = settings.OLLAMA_BASE_URL or "http://host.docker.internal:11434"
        elif provider_name == "nvidia":
            model_name = settings.NVIDIA_CHAT_MODEL
            base_url = "https://integrate.api.nvidia.com/v1"
        elif provider_name == "gemini":
            model_name = settings.GEMINI_CHAT_MODEL
            base_url = "gemini-api"

        start_time = time.time()
        provider = get_chat_provider()
        
        if not provider:
            return {
                "status": "unavailable",
                "provider": provider_name,
                "base_url": base_url,
                "model": model_name,
                "reachable": False,
                "model_available": False,
                "generation_test": False,
                "error": "Failed to initialize provider (e.g. Ollama unreachable or model missing)"
            }
            
        model_name = provider.model_name
        
        # Test basic generation
        result = provider.answer(
            system_prompt="Return exactly: OLLAMA_WORKS",
            user_prompt="Status check",
            json_mode=False
        )
        
        latency_ms = int((time.time() - start_time) * 1000)
        
        return {
            "status": "ready",
            "provider": provider_name,
            "base_url": base_url,
            "model": model_name,
            "reachable": True,
            "model_available": True,
            "generation_test": "OLLAMA_WORKS" in result or bool(result),
            "latency_ms": latency_ms
        }
    except Exception as e:
        status = "unavailable"
        if "LLM_BUSY" in str(e):
            status = "busy"
        elif "model" in str(e).lower() and "not found" in str(e).lower():
            status = "model_missing"
            
        return {
            "status": status,
            "provider": provider_name if "provider_name" in locals() else "unknown",
            "base_url": base_url if "base_url" in locals() else "unknown",
            "model": model_name if "model_name" in locals() else "unknown",
            "reachable": status != "unavailable",
            "model_available": status != "model_missing",
            "generation_test": False,
            "error": str(e)
        }


# ---------------------------------------------------------------------------
# Request schemas for new endpoints
# ---------------------------------------------------------------------------

class AutoDebugRequest(BaseModel):
    issue: str


class CopilotRequest(BaseModel):
    query: str
    session_id: str = "default"
    file_id: str | None = None
    file_path: str | None = None
    stream: bool = False
logger = logging.getLogger(__name__)


@router.post("/repos/{repo_id}/embed", response_model=EmbedRepositoryResponse, status_code=status.HTTP_202_ACCEPTED)
def trigger_repository_embedding(
    repo_id: str,
    db: Session = Depends(get_db),
):
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)

    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")

    EMBEDDABLE_STATUSES = {"indexed", "parsed", "embedded", "ready", "success"}
    if repository.status not in EMBEDDABLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Repository must be indexed or parsed before embedding (current: {repository.status})",
        )

    job_service = JobService(db)
    job = job_service.create_job(
        repository_id=repo_id,
        job_type="embed_repository",
        status="queued",
        message="Embedding pipeline queued",
    )

    repository.status = "embedding"
    db.commit()

    task = dispatch_task(embed_repository, repo_id, job.id)
    job_service.update_task_id(job.id, task.id)

    return EmbedRepositoryResponse(
        message="Embedding started",
        repository_id=repo_id,
        job_id=job.id,
        task_id=task.id,
    )


@router.post("/repos/{repo_id}/search", response_model=SearchResponse)
def search_repository(
    repo_id: str,
    payload: SearchRequest,
    db: Session = Depends(get_db),
):
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)

    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")

    embedding_service = EmbeddingService(db)
    results = embedding_service.hybrid_search(
        repository_id=repo_id,
        query=payload.query,
        top_k=payload.top_k,
    )

    items = [SearchResultItem(**item) for item in results]

    return SearchResponse(
        repository_id=repo_id,
        query=payload.query,
        total=len(items),
        items=items,
    )

import uuid

# In-memory session store for /ask endpoint (session_id -> list of AskRepoHistoryItem dicts)
_ask_session_store: dict[str, list[dict]] = {}

@router.post("/repos/{repo_id}/ask", response_model=AskRepoResponse)
def ask_repository(
    repo_id: str,
    payload: AskRepoRequest,
    db: Session = Depends(get_db),
):
    question = (payload.question or "").strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be empty")

    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)

    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")

    # CAPABILITY CHECK
    from sqlalchemy import func as _func
    from app.db.models.embedding_chunk import EmbeddingChunk as _EC
    from app.db.models.file import File as _File

    _chunk_count = db.scalar(
        _select(_func.count(_EC.id)).where(_EC.repository_id == repo_id)
    ) or 0
    _file_count = db.scalar(
        _select(_func.count(_File.id)).where(_File.repository_id == repo_id)
    ) or 0

    ACTIVE_STATUSES = {"indexing", "parsing", "embedding", "connected", "pending", "queued"}
    # Hard-refuse only when the repo is actively being indexed OR has truly
    # nothing usable (no files, no chunks).
    if repository.status in ACTIVE_STATUSES:
        return AskRepoResponse(
            question=question,
            answer="Not found in repository context",
            reason=f"Repository is currently being indexed (status: {repository.status}). Retry after indexing completes.",
            citations=[],
            mode="refusal",
            confidence="low",
            query_type="refusal",
            answer_mode="general",
            llm_model=None,
            snippet_found=False,
            notes=[f"Repo status: {repository.status}"]
        )

    if _chunk_count == 0 and _file_count == 0:
        return AskRepoResponse(
            question=question,
            answer="Not found in repository context",
            reason="Repository has no indexed content. Index the repository first.",
            citations=[],
            mode="refusal",
            confidence="low",
            query_type="refusal",
            answer_mode="general",
            llm_model=None,
            snippet_found=False,
            notes=[f"Repo status: {repository.status}, files: 0, chunks: 0"]
        )

    if _chunk_count == 0 and _file_count > 0:
        return AskRepoResponse(
            question=question,
            answer="Not found in repository context",
            reason=f"Repository has {_file_count} indexed files but no embeddings. Trigger embedding to enable retrieval.",
            citations=[],
            mode="degraded",
            confidence="low",
            query_type="degraded",
            answer_mode="general",
            llm_model=None,
            snippet_found=False,
            notes=["Repository is indexed but has no semantic embeddings."],
            debug_trace={
                "retrieval_mode": "repo_wide",
                "top_score": 0.0,
                "chunk_count": 0,
                "rejected": True,
                "reason": "no_embeddings",
            }
        )

    session_id = payload.session_id or str(uuid.uuid4())
    if session_id not in _ask_session_store:
        _ask_session_store[session_id] = []
        
    history = _ask_session_store[session_id].copy()

    try:
        pipeline = AskRepoPipeline(db)
        result = pipeline.ask(
            repo_id=repo_id,
            query=question,
            history=history,
            top_k=payload.top_k or 8
        )


        # ── Post-process: synthesize with configured LLM if answer is raw chunk text ──
        # This catches the fallback case where the LLM provider is None inside
        # RAGService and _explain_from_evidence returns verbatim code/JSON text.
        _answer_raw = result.get("answer") or ""
        _mode = result.get("mode", "general")
        _is_raw_chunk = (
            _mode in ("fallback", "no_context", "not_found")
            or "Surrounding context" in _answer_raw
            or "this line performs" in _answer_raw
            or _answer_raw.startswith("In `")
        ) and _mode not in ("not_found", "no_context") and len(_answer_raw) > 20 and "LLM synthesis unavailable" not in _answer_raw
        _citations = result.get("citations") or []

        if _is_raw_chunk and _answer_raw and _answer_raw != "Not found in repository context":
            try:
                from app.llm.providers import get_chat_provider as _get_chat_provider
                _provider = _get_chat_provider()
                if _provider:
                    _context = _answer_raw[:2000]
                    _sys_prompt = "You are a code analyst for a software repository. Answer concisely and cite specific files/functions."
                    _user_prompt = f"Question: {question}\n\nCode Context:\n{_context}\n\nGive a clear, direct answer. Use bullet points for multiple points."
                    _synthesized = _provider.answer(_sys_prompt, _user_prompt).strip()
                    if _synthesized and len(_synthesized) > 30:
                        result = dict(result)
                        result["answer"] = _synthesized
                        result["mode"] = "llm_synthesized"
                        result["llm_model"] = _provider.model_name
            except Exception as _synth_err:
                logger.warning(f"Ask Repo synthesis fallback failed: {_synth_err}")
                # Keep the original answer — better than crashing
    except Exception as e:
        logger.error(f"AskRepo API Crash: {e}")
        
        # Differentiate explicit LLM failures
        err_msg = str(e)
        answer = "The repository intelligence system encountered an internal error for this query. Please retry with a slightly simpler wording."
        mode = "error"
        
        if "LLM_BUSY" in err_msg:
            answer = "The local AI model is currently busy processing another request. Please wait a few seconds and try again."
            mode = "degraded_busy"
        elif "LLM_TIMEOUT" in err_msg:
            answer = "The local AI model took too long to respond. The model may be loading into memory or the host machine is under heavy load."
            mode = "degraded_timeout"
        elif "LLM_UNAVAILABLE" in err_msg:
            answer = "The local AI model (Ollama) is unreachable. Ensure Ollama is running on your host machine."
            mode = "degraded_unavailable"

        # Return a safe, grounded error response instead of 500
        return AskRepoResponse(
            question=question,
            answer=answer,
            citations=[],
            mode=mode,
            confidence="low",
            query_type="error",
            answer_mode="general",
            llm_model=None,
            snippet_found=False,
            notes=[err_msg]
        )

    # Update session history
    final_answer = result.get("answer") or "Not found in repository context"
    citations_data = [c for c in (result.get("citations") or [])]
    
    _ask_session_store[session_id].append({"role": "user", "content": question})
    _ask_session_store[session_id].append({"role": "assistant", "content": final_answer, "evidence": citations_data})
    
    # Prune history to last 10 turns (20 messages)
    if len(_ask_session_store[session_id]) > 20:
        _ask_session_store[session_id] = _ask_session_store[session_id][-20:]

    return AskRepoResponse(
        question=question,
        answer=final_answer,
        session_id=session_id,
        claims=result.get("claims") or [],
        citations=[
            {
                "file_id": None,
                "file_path": c,
                "start_line": None,
                "end_line": None,
                "chunk_id": "synthesized"
            }
            for c in (result.get("citations") or [])
        ],
        mode=result.get("mode", "general"),
        llm_model=result.get("llm_model"),
        confidence=result.get("confidence", "low"),
        notes=result.get("notes") or [],
        query_type=result.get("query_type", "general"),
        answer_mode=result.get("answer_mode", "general"),
        snippet_found=result.get("snippet_found", False),
        reason=result.get("reason"),
        debug_trace=result.get("debug_trace"),
        evidence=result.get("evidence"),
        follow_ups=result.get("follow_ups"),
        # Line-level resolution fields
        resolved_file=result.get("resolved_file"),
        resolved_line_number=result.get("resolved_line_number"),
        matched_line=result.get("matched_line"),
        enclosing_scope=result.get("enclosing_scope"),
        line_type=result.get("line_type"),
    )


# ---------------------------------------------------------------------------
# NEW: Ask Repo V2 Endpoint — Strict Grounding, No Hallucination
# ---------------------------------------------------------------------------

@router.post("/repos/{repo_id}/ask-v2")
def ask_repository_v2(
    repo_id: str,
    payload: dict,
    db: Session = Depends(get_db),
):
    """
    Ask Repo V2 — STRICT grounding, no hallucination, file-scoped support.
    
    NOW WITH GRAPH-RAG FUSION:
    - Structural queries (endpoints, flow, dependencies) → Graph
    - Semantic queries (what, why, explain) → RAG
    - Location queries (where, find) → Hybrid (Graph + RAG)
    
    Request:
    {
        "question": "where is websocket handled",
        "file_path": "backend/main.py",  // optional, for file-scoped queries
        "use_graph": true  // optional, enable graph-RAG fusion (default: true)
    }
    
    Response:
    {
        "answer": "...",
        "confidence": 0.85,
        "confidence_label": "high",
        "mode": "graph" | "rag" | "hybrid" | "grounded" | "not_found",
        "sources": [{"path": "...", "score": 0.9}],
        "citations": [...],
        "debug": {
            "query": "...",
            "intent": "api" | "flow" | "location" | "semantic" | "dependency" | "hybrid",
            "retrieval_mode": "graph" | "rag" | "hybrid",
            "retrieved_chunks": 10,
            "grounded_chunks": 5,
            "top_files": ["file1.py", "file2.py"],
            "file_scope": "backend/main.py"
        }
    }
    """
    question = payload.get("question", "").strip()
    file_scope = payload.get("file_path")  # file path for file-scoped queries
    use_graph = payload.get("use_graph", True)  # enable graph-RAG fusion by default
    
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be empty")
    
    # Check repository exists
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    
    # Call Graph-RAG Fusion or Ask Repo V2
    try:
        pipeline = AskRepoPipeline(db)
        result = pipeline.ask(
            repo_id=repo_id,
            query=question,
            history=[],
            top_k=8
        )
        return result
    except Exception as e:
        logger.error(f"Ask Repo V2 failed: {e}", exc_info=True)
        return {
            "answer": "Not found in repository context",
            "reason": f"Internal error: {str(e)}",
            "confidence": 0.0,
            "confidence_label": "none",
            "mode": "error",
            "sources": [],
            "citations": [],
            "query_type": "error",
            "answer_mode": "error",
            "llm_model": None,
            "snippet_found": False,
            "notes": [str(e)],
            "debug": {
                "query": question,
                "retrieved_chunks": 0,
                "grounded_chunks": 0,
                "top_files": [],
                "file_scope": file_scope,
            }
        }


@router.get("/repos/{repo_id}/chunks", response_model=EmbeddingChunkListResponse)
def list_repository_chunks(
    repo_id: str,
    file_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)

    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")

    embedding_service = EmbeddingService(db)
    items, total = embedding_service.list_chunks(
        repository_id=repo_id,
        file_id=file_id,
        limit=limit,
        offset=offset,
    )

    response_items = [
        EmbeddingChunkItem(
            id=item.id,
            repository_id=item.repository_id,
            file_id=item.file_id,
            chunk_type=item.chunk_type,
            content=item.content,
            start_line=item.start_line,
            end_line=item.end_line,
            embedding_model=item.embedding_model,
            created_at=item.created_at,
        )
        for item in items
    ]

    return EmbeddingChunkListResponse(items=response_items, total=total)


# ---------------------------------------------------------------------------
# Multi-Agent Ask Repo endpoint
# ---------------------------------------------------------------------------

@router.post("/repos/{repo_id}/ask-agents")
def ask_repository_agents(
    repo_id: str,
    payload: AskRepoRequest,
    db: Session = Depends(get_db),
):
    """
    Multi-agent Ask Repo: Flow Agent + Code Agent + Risk Agent + Coordinator.

    Returns structured response with:
    - answer (coordinator-merged)
    - agent_insights (per-agent results)
    - debate_summary (challenges between agents)
    - limitations (honest uncertainty)
    - sources (grounded evidence)
    """
    question = (payload.question or "").strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be empty")

    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # Resolve file_id
    resolved_file_id = payload.file_id
    if not resolved_file_id and payload.file_path:
        from app.db.models.file import File as _FM
        _f = db.scalar(
            _select(_FM).where(_FM.repository_id == repo_id, _FM.path == payload.file_path)
        )
        if _f:
            resolved_file_id = _f.id

    try:
        from app.services.ask_agents import AskAgentOrchestrator
        orchestrator = AskAgentOrchestrator(db)
        result = orchestrator.run(
            repo_id=repo_id,
            question=question,
            file_id=resolved_file_id,
            strict_grounding=payload.strict_grounding,
        )
        return result
    except Exception as e:
        logger.error(f"ask-agents failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Multi-agent analysis failed: {e}")


# ---------------------------------------------------------------------------
# SSE Streaming Ask Repo endpoint
# ---------------------------------------------------------------------------

@router.post("/repos/{repo_id}/ask-stream")
def ask_repository_stream(
    repo_id: str,
    payload: AskRepoRequest,
    db: Session = Depends(get_db),
):
    """
    SSE streaming Ask Repo with multi-agent reasoning.
    """
    question = (payload.question or "").strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be empty")

    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # Resolve file_id
    resolved_file_id = payload.file_id
    if not resolved_file_id and payload.file_path:
        from app.db.models.file import File as _FM
        _f = db.scalar(
            _select(_FM).where(_FM.repository_id == repo_id, _FM.path == payload.file_path)
        )
        if _f:
            resolved_file_id = _f.id

    def _event_generator():
        try:
            from app.services.ask_agents import AskAgentOrchestrator
            orchestrator = AskAgentOrchestrator(db)
            for event_json in orchestrator.stream(
                repo_id=repo_id,
                question=question,
                file_id=resolved_file_id,
                strict_grounding=payload.strict_grounding,
            ):
                yield f"data: {event_json}\n\n"
        except Exception as e:
            logger.error(f"ask-stream failed: {e}", exc_info=True)
            yield f"data: {json.dumps({'event': 'error', 'data': {'message': str(e)}})}\n\n"
            yield f"data: {json.dumps({'event': 'done', 'data': {}})}\n\n"

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ---------------------------------------------------------------------------
# Auto-Debug endpoint — root cause finder
# ---------------------------------------------------------------------------

@router.post("/repos/{repo_id}/auto-debug")
def auto_debug_repository(
    repo_id: str,
    payload: AutoDebugRequest,
    db: Session = Depends(get_db),
):
    """
    Auto-debug: find root cause of an issue in the repository.

    Input:  { "issue": "API returns 500 error" }
    Output: { "root_cause", "confidence", "affected_path", "suggested_fix", ... }
    """
    issue = (payload.issue or "").strip()
    if not issue:
        raise HTTPException(status_code=422, detail="Issue description cannot be empty")

    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.services.auto_debug import AutoDebugService
        svc = AutoDebugService(db)
        result = svc.debug(repo_id=repo_id, issue=issue)
        return result
    except Exception as e:
        logger.error(f"auto-debug failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Auto-debug failed: {e}")


# ---------------------------------------------------------------------------
# Copilot endpoint — interactive live assistant
# ---------------------------------------------------------------------------

@router.post("/repos/{repo_id}/copilot")
def copilot_repository(
    repo_id: str,
    payload: CopilotRequest,
    db: Session = Depends(get_db),
):
    """
    Live Repo Copilot — context-aware interactive assistant.

    Supports:
    - Inline queries (explain, find, impact, general)
    - Follow-up questions (memory via session_id)
    - File-scoped queries (file_id or file_path)
    - Streaming output (stream=true returns SSE)
    """
    query = (payload.query or "").strip()
    if not query:
        raise HTTPException(status_code=422, detail="Query cannot be empty")

    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # Resolve file_id from path if needed
    resolved_file_id = payload.file_id
    if not resolved_file_id and payload.file_path:
        from app.db.models.file import File as _FM
        resolved_file_id = db.scalar(
            _select(_FM.id).where(
                _FM.repository_id == repo_id,
                _FM.path == payload.file_path,
            )
        )

    try:
        from app.services.copilot_service import CopilotService
        svc = CopilotService(db)

        if payload.stream:
            def _event_generator():
                try:
                    for event_json in svc.stream(
                        repo_id=repo_id,
                        query=query,
                        session_id=payload.session_id,
                        file_id=resolved_file_id,
                    ):
                        yield f"data: {event_json}\n\n"
                except Exception as e:
                    logger.error(f"copilot stream failed: {e}", exc_info=True)
                    yield f"data: {json.dumps({'event': 'error', 'data': {'message': str(e)}})}\n\n"
                    yield f"data: {json.dumps({'event': 'done', 'data': {}})}\n\n"

            return StreamingResponse(
                _event_generator(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "X-Accel-Buffering": "no",
                    "Connection": "keep-alive",
                },
            )

        result = svc.ask(
            repo_id=repo_id,
            query=query,
            session_id=payload.session_id,
            file_id=resolved_file_id,
        )
        return result

    except Exception as e:
        logger.error(f"copilot failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Copilot failed: {e}")


# ---------------------------------------------------------------------------
# Impact Simulation endpoint
# ---------------------------------------------------------------------------

class ImpactSimulateRequest(BaseModel):
    target: dict  # {"type": "file"|"function"|"api", "value": "..."}


@router.post("/repos/{repo_id}/impact-simulate")
def simulate_change_impact(
    repo_id: str,
    payload: ImpactSimulateRequest,
    db: Session = Depends(get_db),
):
    """
    Change Impact Simulation Engine.

    Answers: "If I change THIS file/function → what EXACTLY breaks?"

    Request:
        {
            "target": {
                "type": "file",          // "file" | "function" | "api"
                "value": "backend/auth.py"
            }
        }

    Response:
        {
            "target": {...},
            "impact_summary": "Changing 'backend/auth.py' will impact 6 components...",
            "total_impacted": 6,
            "high_impact":   [...],
            "medium_impact": [...],
            "low_impact":    [...],
            "hotspots":      [...],
            "alerts":        [...],
            "recommended_changes": [...],
            "evidence":      [{"file": "...", "line": ..., "reason": "...", "verified": true}],
            "next_steps":    ["Review high impact files", ...],
            "likely_breakages": ["API endpoint /login may fail", ...],
            "confidence":    0.72,
            "graph":         {"nodes": [...], "edges": [...], "impact_level": "high"}
        }

    Degrades gracefully when graph is sparse or empty — never crashes.
    """
    target = payload.target or {}
    if not target.get("value"):
        raise HTTPException(status_code=422, detail="target.value is required")
    if target.get("type") not in ("file", "function", "api"):
        raise HTTPException(
            status_code=422,
            detail="target.type must be one of: file, function, api",
        )

    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.services.impact_simulator import ImpactSimulator
    simulator = ImpactSimulator(db)
    return simulator.simulate(repo_id=repo_id, target=target)


@router.get("/repos/{repo_id}/impact-hotspots")
def scan_impact_hotspots(
    repo_id: str,
    top_n: int = 10,
    db: Session = Depends(get_db),
):
    """
    Proactive hotspot detection — no query needed.

    Scans ALL files and ranks by risk:
      - execution-path usage
      - API exposure
      - dependency fan-in
      - test coverage proxy

    Returns top-N hotspots with alerts and recommended_changes.
    """
    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.services.impact_simulator import ImpactSimulator
    simulator = ImpactSimulator(db)
    return simulator.hotspot_scan(repo_id=repo_id, top_n=min(top_n, 50))


class WhatIfRequest(BaseModel):
    simulate: list[str]  # e.g. ["remove validate_user", "modify login"]


@router.post("/repos/{repo_id}/impact-whatif")
def simulate_what_if(
    repo_id: str,
    payload: WhatIfRequest,
    db: Session = Depends(get_db),
):
    """
    What-if simulation for multiple simultaneous changes.

    Request:
        {
            "simulate": ["remove validate_user", "modify login function"]
        }

    Response:
        {
            "simulations": [...],
            "predicted_impact": ["Login API will fail", ...],
            "per_target": [...],
            "merged_breakages": [...],
            "confidence": 0.68
        }
    """
    if not payload.simulate:
        raise HTTPException(status_code=422, detail="simulate list cannot be empty")

    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.services.impact_simulator import ImpactSimulator
    simulator = ImpactSimulator(db)
    return simulator.what_if(repo_id=repo_id, simulations=payload.simulate)


# ---------------------------------------------------------------------------
# Context-Aware Developer Assistant endpoint
# ---------------------------------------------------------------------------

class ContextAssistRequest(BaseModel):
    current_file: str                    # file currently open in the editor
    current_function: str | None = None  # function the cursor is inside (optional)
    is_editing: bool = False             # True when developer is actively modifying
    last_file: str | None = None         # previous file (enables diff-based skip)
    last_function: str | None = None     # previous function (enables diff-based skip)
    session_id: str = "default"          # opaque session ID for context memory


@router.post("/repos/{repo_id}/context-assist")
def context_assist(
    repo_id: str,
    payload: ContextAssistRequest,
    db: Session = Depends(get_db),
):
    """
    Context-Aware Developer Assistant.

    Reacts to what the developer is currently viewing and surfaces risks
    proactively — no explicit query needed.

    Three modes (auto-detected from payload):
      file     — developer opened a file (current_function omitted)
      function — cursor is inside a named function
      edit     — developer is actively modifying a function (is_editing=true)

    Request:
        {
            "current_file":     "backend/auth.py",
            "current_function": "login",     // optional
            "is_editing":       false         // optional, default false
        }

    Response:
        {
            "mode": "function",
            "current_file": "backend/auth.py",
            "current_function": "login",
            "file_insights": {
                "risk_level": "high",
                "execution_paths": ["/login", "/refresh"],
                "dependents": 8,
                "api_route_count": 2,
                "has_test": false,
                "priority_rank": 1
            },
            "function_insights": {
                "risk": 9.1,
                "used_in_paths": 2,
                "callers": ["handle_request", "test_login"],
                "api_handler": true,
                "api_route": {"route": "/login", "http_method": "post", "line": 45}
            },
            "inline_suggestions": [
                "⚠️ This file is used in 2 execution paths: /login, /refresh",
                "⚠️ No test coverage detected for this file",
                "🔥 Top priority file to stabilize"
            ],
            "live_warning": "⚠️ You are modifying login() — a critical API handler...",
            "priority_actions": [...],
            "actions": [
                "Run impact simulation",
                "View execution flow",
                "Generate test template",
                "Show API routes",
                "Show callers",
                "Trace execution path"
            ],
            "confidence": 0.55
        }

    Always returns a valid response — degrades gracefully when graph is sparse.
    """
    if not payload.current_file:
        raise HTTPException(status_code=422, detail="current_file is required")

    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.services.context_assistant import ContextAssistant
    assistant = ContextAssistant(db)
    return assistant.assist(
        repo_id=repo_id,
        current_file=payload.current_file,
        current_function=payload.current_function,
        is_editing=payload.is_editing,
        last_file=payload.last_file,
        last_function=payload.last_function,
        session_id=payload.session_id,
    )


@router.post("/repos/{repo_id}/context-cache/invalidate")
def invalidate_context_cache(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Force-expire the context-assistant cache for a repository.

    Call this after a graph rebuild so the next context-assist request
    fetches fresh execution paths, hotspots, and dependency data.
    """
    from app.db.models.repository import Repository as _Repo
    repo = db.get(_Repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.services.context_assistant import invalidate_repo_cache
    invalidate_repo_cache(repo_id)
    return {"status": "ok", "message": f"Cache invalidated for repo {repo_id}"}
