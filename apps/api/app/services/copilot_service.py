"""
copilot_service.py — Live Repo Copilot (Cursor-like interactive assistant).

Features:
  - Context-aware memory: remembers last query + files used
  - File-aware suggestions: restrict retrieval to a specific file
  - Inline code explanation: purpose, inputs, outputs, dependencies
  - Follow-up question support: reuses prior context
  - Streaming output: reuses ask_agents streaming pipeline

All answers are strictly grounded — no hallucination.
"""
from __future__ import annotations

import logging
import re
from typing import Generator

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.file import File

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Copilot memory — per-session context store
# ---------------------------------------------------------------------------

class CopilotMemory:
    """
    Lightweight in-process session memory.
    Stores last query, files used, and follow-up context.

    Note: This is per-process memory (not persisted). For production,
    replace with Redis or DB-backed session store.
    """

    def __init__(self):
        # session_id → context dict
        self._store: dict[str, dict] = {}

    def get(self, session_id: str) -> dict:
        return self._store.get(session_id, {})

    def update(self, session_id: str, **kwargs) -> None:
        if session_id not in self._store:
            self._store[session_id] = {}
        self._store[session_id].update(kwargs)

    def clear(self, session_id: str) -> None:
        self._store.pop(session_id, None)


# Module-level singleton memory store
_memory = CopilotMemory()


# ---------------------------------------------------------------------------
# Query type detection for copilot
# ---------------------------------------------------------------------------

def _detect_copilot_intent(query: str) -> str:
    """
    Detect the user's intent for routing.

    Returns one of:
      "explain"     — explain a function/class/file
      "find"        — locate something in the codebase
      "impact"      — what does changing X affect
      "followup"    — follow-up on previous context
      "general"     — general question
    """
    q = query.lower()
    if any(w in q for w in ("explain", "what does", "what is", "describe", "purpose of", "how does")):
        return "explain"
    if any(w in q for w in ("where is", "find", "locate", "which file", "defined in")):
        return "find"
    if any(w in q for w in ("impact", "affect", "change", "break", "depend", "risk")):
        return "impact"
    if any(w in q for w in ("also", "and", "what about", "follow up", "additionally", "more about")):
        return "followup"
    return "general"


# ---------------------------------------------------------------------------
# Inline code explainer
# ---------------------------------------------------------------------------

def _explain_chunk(chunk: dict) -> dict:
    """
    Extract structured explanation from a code chunk.
    Returns: {purpose, inputs, outputs, dependencies, file, line}
    """
    content = chunk.get("snippet") or chunk.get("content") or ""
    file_path = chunk.get("file_path") or "unknown"
    symbol = chunk.get("symbol_name") or ""
    chunk_type = chunk.get("chunk_type") or "code_window"
    start_line = chunk.get("start_line") or "?"

    # Extract function signature
    sig_match = re.search(r"def\s+(\w+)\s*\(([^)]*)\)", content)
    class_match = re.search(r"class\s+(\w+)", content)

    inputs: list[str] = []
    outputs: list[str] = []
    purpose = ""

    if sig_match:
        func_name = sig_match.group(1)
        params_raw = sig_match.group(2)
        # Parse params (skip self/cls)
        params = [p.strip().split(":")[0].strip() for p in params_raw.split(",")
                  if p.strip() and p.strip() not in ("self", "cls")]
        inputs = [p for p in params if p]
        purpose = f"Function `{func_name}` in `{file_path.split('/')[-1]}`"

        # Detect return type from annotation
        ret_match = re.search(r"\)\s*->\s*([^:]+):", content)
        if ret_match:
            outputs = [ret_match.group(1).strip()]
        elif "return " in content:
            # Extract what's returned
            ret_vals = re.findall(r"return\s+([^\n]+)", content)
            outputs = [v.strip()[:50] for v in ret_vals[:2]]

    elif class_match:
        class_name = class_match.group(1)
        purpose = f"Class `{class_name}` in `{file_path.split('/')[-1]}`"

    else:
        purpose = f"Code in `{file_path.split('/')[-1]}` (line {start_line})"

    # Extract imports/dependencies referenced in the chunk
    deps = re.findall(r"(?:from|import)\s+([\w.]+)", content)
    deps = list(dict.fromkeys(deps))[:5]  # deduplicate, limit

    return {
        "purpose": purpose,
        "inputs": inputs,
        "outputs": outputs,
        "dependencies": deps,
        "file": file_path,
        "line": start_line,
        "chunk_type": chunk_type,
        "symbol": symbol,
        "snippet": content[:300],
    }


# ---------------------------------------------------------------------------
# CopilotService
# ---------------------------------------------------------------------------

class CopilotService:
    """
    Live Repo Copilot — interactive, context-aware assistant.

    Usage:
        svc = CopilotService(db)
        result = svc.ask(repo_id, query, session_id, file_id=None)
        # or streaming:
        for event in svc.stream(repo_id, query, session_id, file_id=None):
            yield event
    """

    def __init__(self, db: Session):
        self.db = db

    def ask(
        self,
        repo_id: str,
        query: str,
        session_id: str,
        file_id: str | None = None,
        file_path: str | None = None,
    ) -> dict:
        """
        Non-streaming copilot response.
        """
        # Resolve file_id from path if needed
        resolved_file_id = self._resolve_file_id(repo_id, file_id, file_path)

        # Load memory context
        memory = _memory.get(session_id)
        intent = _detect_copilot_intent(query)

        # For follow-ups, augment query with prior context
        augmented_query = query
        if intent == "followup" and memory.get("last_query"):
            prior = memory["last_query"]
            augmented_query = f"{query} [follow-up to: {prior[:80]}]"

        # Route to appropriate handler
        if intent == "explain":
            result = self._handle_explain(repo_id, augmented_query, resolved_file_id)
        elif intent == "find":
            result = self._handle_find(repo_id, augmented_query, resolved_file_id)
        elif intent == "impact":
            result = self._handle_impact(repo_id, augmented_query, resolved_file_id)
        else:
            result = self._handle_general(repo_id, augmented_query, resolved_file_id)

        # Update memory
        files_used = [s.get("path") or s.get("file_path") or "" for s in result.get("sources", [])]
        _memory.update(
            session_id,
            last_query=query,
            last_intent=intent,
            files_used=files_used,
            last_answer=result.get("answer", "")[:200],
        )

        result["session_context"] = {
            "session_id": session_id,
            "intent": intent,
            "memory_used": bool(memory),
            "file_scoped": resolved_file_id is not None,
        }
        return result

    def stream(
        self,
        repo_id: str,
        query: str,
        session_id: str,
        file_id: str | None = None,
        file_path: str | None = None,
    ) -> Generator[str, None, None]:
        """
        Streaming copilot response — reuses ask_agents streaming pipeline.
        """
        import json

        resolved_file_id = self._resolve_file_id(repo_id, file_id, file_path)
        memory = _memory.get(session_id)
        intent = _detect_copilot_intent(query)

        augmented_query = query
        if intent == "followup" and memory.get("last_query"):
            augmented_query = f"{query} [follow-up to: {memory['last_query'][:80]}]"

        yield json.dumps({"event": "copilot_start", "data": {
            "query": query,
            "intent": intent,
            "file_scoped": resolved_file_id is not None,
            "memory_active": bool(memory),
        }})

        # Stream via AskAgentOrchestrator
        try:
            from app.services.ask_agents import AskAgentOrchestrator
            orchestrator = AskAgentOrchestrator(self.db)
            for event_json in orchestrator.stream(
                repo_id=repo_id,
                question=augmented_query,
                file_id=resolved_file_id,
            ):
                yield event_json
        except Exception as e:
            logger.error(f"CopilotService stream failed: {e}", exc_info=True)
            yield json.dumps({"event": "error", "data": {"message": str(e)}})
            yield json.dumps({"event": "done", "data": {}})

    # ── Intent handlers ──────────────────────────────────────────────────────

    def _handle_explain(
        self, repo_id: str, query: str, file_id: str | None
    ) -> dict:
        """Explain a function/class/file — returns structured explanation."""
        chunks = self._retrieve_chunks(repo_id, query, file_id, top_k=4)
        if not chunks:
            return self._not_found(query)

        explanations = [_explain_chunk(c) for c in chunks[:3]]
        top = explanations[0]

        answer_lines = [f"**{top['purpose']}**"]
        if top["inputs"]:
            answer_lines.append(f"Inputs: {', '.join(top['inputs'])}")
        if top["outputs"]:
            answer_lines.append(f"Returns: {', '.join(top['outputs'])}")
        if top["dependencies"]:
            answer_lines.append(f"Dependencies: {', '.join(top['dependencies'])}")
        answer_lines.append(f"\n```\n{top['snippet']}\n```")

        return {
            "answer": "\n".join(answer_lines),
            "intent": "explain",
            "explanations": explanations,
            "sources": [{"path": c.get("file_path"), "line": c.get("start_line"), "score": c.get("score")}
                        for c in chunks[:3]],
            "confidence": chunks[0].get("score", 0.5),
        }

    def _handle_find(
        self, repo_id: str, query: str, file_id: str | None
    ) -> dict:
        """Locate a symbol or file in the codebase."""
        chunks = self._retrieve_chunks(repo_id, query, file_id, top_k=5)
        if not chunks:
            return self._not_found(query)

        top = chunks[0]
        file_path = top.get("file_path") or "unknown"
        symbol = top.get("symbol_name") or ""
        line = top.get("start_line") or "?"

        if symbol:
            answer = f"`{symbol}` found in `{file_path}` at line {line}."
        else:
            answer = f"Most relevant code found in `{file_path}` at line {line}."

        return {
            "answer": answer,
            "intent": "find",
            "locations": [
                {
                    "file": c.get("file_path"),
                    "symbol": c.get("symbol_name"),
                    "line": c.get("start_line"),
                    "score": c.get("score"),
                }
                for c in chunks[:5]
            ],
            "sources": [{"path": c.get("file_path"), "score": c.get("score")} for c in chunks[:3]],
            "confidence": top.get("score", 0.5),
        }

    def _handle_impact(
        self, repo_id: str, query: str, file_id: str | None
    ) -> dict:
        """Assess impact of a change."""
        from app.services.ask_agents import RiskAgent
        risk_agent = RiskAgent()
        result = risk_agent.run(repo_id, query, self.db)
        return {
            "answer": result.answer,
            "intent": "impact",
            "risk_evidence": result.evidence[:5],
            "sources": [{"path": e.get("path"), "risk_score": e.get("risk_score")}
                        for e in result.evidence[:3]],
            "confidence": result.confidence,
            "limitations": result.limitations,
        }

    def _handle_general(
        self, repo_id: str, query: str, file_id: str | None
    ) -> dict:
        """General question — use multi-agent orchestrator."""
        from app.services.ask_agents import AskAgentOrchestrator
        orchestrator = AskAgentOrchestrator(self.db)
        result = orchestrator.run(
            repo_id=repo_id,
            question=query,
            file_id=file_id,
        )
        result["intent"] = "general"
        return result

    # ── Utilities ────────────────────────────────────────────────────────────

    def _retrieve_chunks(
        self,
        repo_id: str,
        query: str,
        file_id: str | None,
        top_k: int = 5,
    ) -> list[dict]:
        """Retrieve relevant chunks via hybrid search."""
        try:
            from app.services.embedding_service import EmbeddingService
            svc = EmbeddingService(self.db)
            return svc.hybrid_search(
                repository_id=repo_id,
                query=query,
                top_k=top_k,
                file_id=file_id,
            )
        except Exception as e:
            logger.warning(f"CopilotService chunk retrieval failed: {e}")
            return []

    def _resolve_file_id(
        self,
        repo_id: str,
        file_id: str | None,
        file_path: str | None,
    ) -> str | None:
        """Resolve file_id from path if not directly provided."""
        if file_id:
            return file_id
        if file_path:
            row = self.db.execute(
                select(File.id).where(
                    File.repository_id == repo_id,
                    File.path == file_path,
                )
            ).scalar_one_or_none()
            return row
        return None

    def _not_found(self, query: str) -> dict:
        return {
            "answer": "Not found in repository context",
            "intent": "unknown",
            "sources": [],
            "confidence": 0.0,
            "limitations": ["No relevant code found. Ensure the repository is indexed and embedded."],
        }
