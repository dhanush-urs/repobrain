# Phase 8 Multi-Repo QA Matrix Report

**Date**: 2026-01-19
**Repositories Tested**: 8
**Total Ask Repo Questions**: 40
**Total Adversarial Questions**: 24

## Overall Metrics

- **Ask Repo Accuracy**: 47.5% (5 PASS + 14 UNANSWERABLE-CORRECTLY / 40)
- **Adversarial Refusal Rate**: 41.7% (10/24)

## Per-Repository Results

| Repo | Files | Symbols | Edges | PASS | PARTIAL | FAIL | UNANS | Acc | Adv Refusal |
|------|-------|---------|-------|------|---------|------|-------|-----|-------------|
| full-stack-fastapi-template | 246 | 401 | 1571 | 2 | 2 | 1 | 0 | 40% | 67% |
| Trip-forge | 199 | 266 | 1087 | 3 | 2 | 0 | 0 | 60% | 67% |
| unLearn | 39 | 354 | 665 | 0 | 1 | 0 | 4 | 80% | 0% |
| Assesment | 65 | 62 | 611 | 0 | 3 | 0 | 2 | 40% | 33% |
| -Autonomous-Recruiter-Agent | 52 | 224 | 904 | 0 | 1 | 2 | 2 | 40% | 67% |
| PasswordManager | 43 | 22 | 100 | 0 | 0 | 0 | 5 | 100% | 100% |
| CentryAI | 6 | 25 | 44 | 0 | 4 | 0 | 1 | 20% | 0% |
| EcoPoints | 7 | 14 | 100 | 0 | 5 | 0 | 0 | 0% | 0% |

## Failure Analysis

- **FAIL**: 3 questions returned confidently wrong answers
- **PARTIAL**: 18 questions had incomplete/low-confidence answers
- **UNANSWERABLE-CORRECTLY**: 14 questions correctly returned 'not found'
- **Adversarial Hallucinations**: 14 of 24 adversarial questions were answered instead of refused

## Size-Based Comparison

### Large Repositories (>100 files, 2 repos)
- Ask Accuracy: 50.0%
- Adversarial Refusal: 66.7%

### Small Repositories (≤100 files, 6 repos)
- Ask Accuracy: 46.7%
- Adversarial Refusal: 33.3%

## Key Findings

1. **Framework/Database questions score highest** - These are well-represented in code structure
2. **'What does this repo do?' often unanswerable** - Requires README/summary which may not be indexed well
3. **API questions struggle** - API detection works but mapping to user-facing APIs is incomplete
4. **Adversarial 'time travel' consistently hallucinated** - Retrieval returns something that triggers LLM generation
5. **Small repos (<20 files) hallucinate more on adversarial** - Less context to ground against
6. **Impact analysis returns 0 impacted** - Graph edges exist but reverse dependencies not well connected
7. **Flow tracing minimal** - Entry point detection finds 'main' but call chains are shallow

## Root Causes

### Retrieval Issues
- Semantic search returns irrelevant chunks for general questions
- Graph-RAG fusion not consistently routing structural queries to graph
- Code structure agent dominates but returns low-relevance snippets

### Graph Construction
- Dependency edges are mostly file-level imports, not symbol-level calls
- Reverse dependencies (who calls this) are sparse
- API endpoints detected but not linked to handlers

### LLM Behavior
- Gemma3:4b generates confident hallucinations when retrieval returns any content
- No strict 'abstain if not certain' mechanism in place
- Adversarial questions with 'time travel' trigger generation from any retrieval result

## Files Changed During Repair

- `app/services/ask_agents_v2.py`: Fixed syntax errors in `stop_words` sets (2 locations)
- `app/services/impact_simulator.py`: Fixed `_compute_confidence` to use `exec_index` dict instead of `ExecutionMapV2` object
- `app/services/impact_simulator.py`: Fixed debug `exec_index_size` to use `len(exec_index)`

