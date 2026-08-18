import re

def update_rag_service():
    path = "/Users/dhanushursmk/Documents/Repo/repobrain/apps/api/app/services/rag_service.py"
    with open(path, "r") as f:
        content = f.read()

    # 1. Update ask_repo signature
    old_sig = """    def ask_repo(
        self,
        repository_id: str,
        question: str,
        top_k: int = 8,
        file_id: str | None = None,
        strict_grounding: bool = False,
    ) -> dict:"""
    new_sig = """    def ask_repo(
        self,
        repository_id: str,
        question: str,
        top_k: int = 8,
        file_id: str | None = None,
        strict_grounding: bool = False,
        history: list = None,
    ) -> dict:"""
    content = content.replace(old_sig, new_sig)

    # 2. Add ContextResolver usage after clean_question check
    old_clean = """        clean_question = (question or "").strip()
        if not clean_question:
            return {"answer": "Question cannot be empty.", "citations": [], "mode": "error", "query": clean_question}

        repo = self.db.get(Repository, repository_id)"""
    new_clean = """        clean_question = (question or "").strip()
        if not clean_question:
            return {"answer": "Question cannot be empty.", "citations": [], "mode": "error", "query": clean_question}

        from app.services.context_resolver import ContextResolver
        history_dicts = [h.model_dump() if hasattr(h, 'model_dump') else h for h in history] if history else []
        clean_question, is_follow_up, previous_evidence = ContextResolver.resolve_query(clean_question, history_dicts, repository_id)

        repo = self.db.get(Repository, repository_id)"""
    content = content.replace(old_clean, new_clean)

    # 3. Inject previous evidence into _merge
    # Find `def _merge(items: list[dict]) -> None:`
    merge_idx = content.find("def _merge(items: list[dict]) -> None:")
    try_idx = content.find("try:", merge_idx)
    
    inject_prev = """
        if is_follow_up and previous_evidence:
            try:
                from app.db.models.embedding_chunk import EmbeddingChunk as _EC
                from sqlalchemy import select as _sel
                chunk_ids = [ev.get("chunk_id") for ev in previous_evidence if ev.get("chunk_id")]
                if chunk_ids:
                    chunks = self.db.execute(_sel(_EC).where(_EC.id.in_(chunk_ids))).scalars().all()
                    for chunk in chunks:
                        _merge([{
                            "chunk_id": chunk.id,
                            "file_id": chunk.file_id,
                            "file_path": getattr(chunk.file, "path", "") if chunk.file else "",
                            "snippet": chunk.content,
                            "score": 0.9,
                            "start_line": chunk.start_line,
                            "end_line": chunk.end_line
                        }])
            except Exception as e:
                logger.error("Failed to load previous evidence: %s", e)
        
        try:"""
    content = content[:try_idx] + inject_prev + content[try_idx+4:]

    # 4. Handle LLM rejection properly
    old_llm_reject = """                    _not_found_phrases = {
                        "not found in repository context",
                        "not present in the provided context",
                        "not explicitly present",
                        "cannot find",
                        "no information",
                    }"""
    new_llm_reject = """                    _not_found_phrases = {
                        "insufficient repository evidence",
                        "not found in repository context",
                        "not present in the provided context",
                        "not explicitly present",
                        "cannot find",
                        "no information",
                    }"""
    content = content.replace(old_llm_reject, new_llm_reject)

    old_llm_not_found = """                        return {
                            "answer": "Not found in repository context",
                            "citations": _llm_citations,
                            "mode": "not_found",
                            "llm_model": provider.model_name,"""
    new_llm_not_found = """                        return {
                            "answer": "Insufficient repository evidence to answer this confidently.",
                            "citations": _llm_citations,
                            "mode": "not_found",
                            "llm_model": provider.model_name,"""
    content = content.replace(old_llm_not_found, new_llm_not_found)

    with open(path, "w") as f:
        f.write(content)

    print("rag_service.py updated successfully.")

if __name__ == "__main__":
    update_rag_service()
