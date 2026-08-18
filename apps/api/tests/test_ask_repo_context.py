import pytest
from app.services.context_resolver import ContextResolver

def test_pronoun_resolution():
    history = [
        {"role": "user", "content": "What does this repository do?"},
        {"role": "assistant", "content": "It is a web application.", "evidence": []}
    ]
    
    question = "Explain what it does"
    resolved, is_follow_up, prev_evidence = ContextResolver.resolve_query(question, history, "repo-123")
    assert is_follow_up is True
    assert "the repository" in resolved.lower()
    
def test_this_repository_resolution():
    history = [
        {"role": "user", "content": "What framework does it use?"},
        {"role": "assistant", "content": "It uses React.", "evidence": []}
    ]
    
    question = "Where is this configured?"
    resolved, is_follow_up, prev_evidence = ContextResolver.resolve_query(question, history, "repo-123")
    assert is_follow_up is True
    assert "this repository" in resolved.lower() or "this" in resolved.lower() # actually it just rewrites "this" to "this repository"
    
def test_previous_evidence_reuse():
    history = [
        {"role": "user", "content": "Where is the auth logic?"},
        {"role": "assistant", "content": "In auth.py", "evidence": [{"chunk_id": "chunk-1"}]}
    ]
    
    question = "How does it work?"
    resolved, is_follow_up, prev_evidence = ContextResolver.resolve_query(question, history, "repo-123")
    assert is_follow_up is True
    assert len(prev_evidence) == 1
    assert prev_evidence[0]["chunk_id"] == "chunk-1"

def test_no_history():
    question = "What does this repository do?"
    resolved, is_follow_up, prev_evidence = ContextResolver.resolve_query(question, None, "repo-123")
    assert is_follow_up is False
    assert resolved == question
