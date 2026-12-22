from __future__ import annotations
import json
import logging
import re
from typing import Optional
from sqlalchemy.orm import Session
from app.llm.providers import get_chat_provider
from app.services.rag_service import RAGService, QueryClassifier

logger = logging.getLogger(__name__)

class ClaimVerifier:
    def __init__(self, db: Session):
        self.db = db
        self.rag_service = RAGService(db)
        self.provider = get_chat_provider()

    def retrieve_evidence_for_question(self, repository_id: str, question: str) -> str:
        """Run question-specific retrieval to gather evidence before generation."""
        # We can just use the RagService to get context, but without letting it generate the final answer.
        # RagService doesn't have a public method just for context. We can use ask() and extract the context used.
        # Wait, ask() returns the final answer. We can look at what RagService does and replicate the retrieval,
        # or we can use ask() and capture the evidence it prints.
        pass

    def verify_and_rewrite(self, question: str, answer: str, evidence: str) -> dict:
        """
        Extracts claims, verifies them against evidence, and rewrites the answer.
        Returns {"verified_answer": str, "claims": list, "confidence": str}
        """
        if not self.provider:
            return {"verified_answer": answer, "claims": [], "confidence": "UNVERIFIED"}
            
        system_prompt = (
            "You are a strict Claim Verifier. Your job is to check an answer against the provided evidence.\n"
            "1. Extract factual claims from the answer (e.g. tech choices, architecture, motivations, scaling).\n"
            "2. For each claim, check if it is explicitly supported by the evidence.\n"
            "   - DIRECT_FACT: The evidence explicitly states this.\n"
            "   - STRONG_INFERENCE: The evidence strongly implies this based on code structure.\n"
            "   - WEAK_INFERENCE: The evidence loosely hints at this.\n"
            "   - UNSUPPORTED: The evidence does not contain this information at all.\n"
            "3. Rewrite the answer to REMOVE all UNSUPPORTED claims. If WEAK_INFERENCE, use cautious language ('It is possible that...').\n"
            "4. Determine the final confidence (HIGH, MEDIUM, LOW, UNVERIFIED).\n\n"
            "Return JSON ONLY with this format:\n"
            "{\n"
            "  \"claims\": [{\"claim\": \"...\", \"classification\": \"UNSUPPORTED/DIRECT_FACT/etc\", \"reason\": \"...\"}],\n"
            "  \"verified_answer\": \"...\",\n"
            "  \"confidence\": \"HIGH|MEDIUM|LOW|UNVERIFIED\"\n"
            "}"
        )
        
        user_prompt = f"Question: {question}\n\nEvidence:\n{evidence}\n\nOriginal Answer to Verify:\n{answer}"
        
        try:
            raw = self.provider.answer(system_prompt, user_prompt)
            if not raw:
                return {"verified_answer": answer, "claims": [], "confidence": "UNVERIFIED"}
                
            raw = raw.strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```[a-z]*\n?", "", raw)
                raw = re.sub(r"\n?```$", "", raw)
                
            data = json.loads(raw)
            return data
        except Exception as e:
            logger.warning(f"ClaimVerifier failed: {e}")
            return {"verified_answer": answer, "claims": [], "confidence": "UNVERIFIED"}
