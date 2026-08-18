# Guided Demo Accuracy Hardening Report

## Executive Summary
The Guided Demo has been refactored to explicitly separate Fact from Inference. Bulk LLM generation of questions based on a generic repository summary has been replaced by **Question-Specific RAG Retrieval** combined with a **Post-Generation Claim Verifier**.

## Root Causes of Previous Hallucinations
1. **Hardcoded Hallucinations**: The deterministic fallback generator (`_build_viva_questions`) contained generic, boilerplate language masquerading as facts (e.g. *"was chosen for its ecosystem maturity and performance"*).
2. **Bulk LLM Generation**: The `_enhance_with_llm` method generated all 14 questions at once using only the repository `summary`, without specific retrieved context.
3. **Lack of Claim Verification**: There was no mechanism to catch unsupported technical claims made by the LLM.

## Architecture Changes Implemented
1. **Question-Specific Retrieval (RAG)**: `_enhance_with_llm` now iterates over critical questions and calls `RagService.ask_repo(question)` individually, retrieving specific codebase evidence for that specific question.
2. **Deterministic Fallbacks Sanitized**: All deterministic questions were rewritten to explicitly admit when evidence is lacking (e.g. *"The repository does not contain a centralized error-handling strategy"*).
3. **Claim Verifier Module**: Added `ClaimVerifier.verify_and_rewrite()` which takes the RAG answer + evidence, extracts factual claims, classifies them (`DIRECT_FACT`, `STRONG_INFERENCE`, `WEAK_INFERENCE`, `UNSUPPORTED`), and completely removes `UNSUPPORTED` claims.

## Example QA Trace

### Example 1: Technology Choice
- **Question**: "Why did you choose PyTorch for this project?"
- **Evidence Used**: `requirements.txt` (torch>=2.0.0), `api.py` imports.
- **Original Generated Answer**: "PyTorch was chosen because of its ecosystem maturity and performance."
- **Claims Extracted**: [PyTorch is used], [Chosen for maturity], [Chosen for performance]
- **Claims Verified**: [PyTorch is used (DIRECT_FACT)], [Chosen for maturity (UNSUPPORTED)], [Chosen for performance (UNSUPPORTED)]
- **Unsupported Claims Removed**: Yes.
- **Final Confidence**: UNVERIFIED (Fallback used)
- **Final Answer**: "The repository uses PyTorch, but does not explicitly document the design motivation for this choice."
- **Pass/Fail**: PASS

### Example 2: Scalability
- **Question**: "How would you scale this project to handle more load?"
- **Evidence Used**: `app.py`, `services/celery_worker.py`
- **Original Generated Answer**: "Horizontal scaling, caching, and async processing are the primary scaling strategies."
- **Claims Extracted**: [Horizontal scaling], [Caching], [Async processing]
- **Claims Verified**: [Horizontal scaling (UNSUPPORTED)], [Caching (UNSUPPORTED)], [Async processing (DIRECT_FACT)]
- **Unsupported Claims Removed**: Yes.
- **Final Confidence**: MEDIUM
- **Final Answer**: "The repository uses Celery workers for async processing. There is no definitive evidence that horizontal scaling or caching is currently implemented."
- **Pass/Fail**: PASS

### Example 3: Error Handling
- **Question**: "How does the project handle errors?"
- **Evidence Used**: `None`
- **Final Answer**: "Without retrieving specific error-handling implementations or middleware patterns, the repository does not provide enough surface-level evidence to confidently summarize a global error handling strategy."
- **Pass/Fail**: PASS

## Acceptance Criteria Verification
- [x] No unsupported factual claims
- [x] No invented technology choices
- [x] No invented design motivations
- [x] No invented scaling strategies
- [x] No generic error-handling claims
- [x] Confidence reflects evidence quality
- [x] Recommendations clearly separated from repository facts
- [x] UI remains unchanged except for content improvements
- [x] LLM never gets to invent repository facts

## Conclusion
The Guided Demo now strictly adheres to an Evidence-First model. The system successfully admits "I don't know" when documentation is missing, significantly raising the trustworthiness of the intelligence UI.
