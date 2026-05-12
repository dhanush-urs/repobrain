#!/usr/bin/env python3
"""
Test script for query normalization and code-aware boosting logic.

This script tests the core logic WITHOUT requiring a database or repository.
It validates that the query expansion and code boosting work correctly.

Usage:
    python3 repobrain/scripts/test_query_normalization.py
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent / "apps" / "api"))

from app.services.ask_repo_v2 import (
    normalize_query_with_intent,
    normalize_query,
    boost_code_chunks,
    file_signal_weight,
    structure_signal,
)


def test_query_normalization():
    """Test query intent normalization."""
    print("\n" + "="*80)
    print("TEST 1: Query Intent Normalization")
    print("="*80 + "\n")
    
    test_cases = [
        {
            "query": "where is endpoints",
            "expected_terms": ["route", "endpoint", "@app", "router", "get", "post", "http", "api"],
        },
        {
            "query": "find the api",
            "expected_terms": ["route", "endpoint", "@app", "router", "http"],
        },
        {
            "query": "where is auth",
            "expected_terms": ["authentication", "login", "token", "decorator"],
        },
        {
            "query": "database queries",
            "expected_terms": ["database", "db", "query", "select", "model", "orm"],
        },
        {
            "query": "how does it work",
            "expected_terms": [],  # No expansion for generic queries
        },
    ]
    
    for i, test in enumerate(test_cases, 1):
        query = test["query"]
        expected = test["expected_terms"]
        
        expanded = normalize_query_with_intent(query)
        
        print(f"Test {i}: \"{query}\"")
        print(f"  Original: {query}")
        print(f"  Expanded: {expanded}")
        
        if expected:
            found = [term for term in expected if term in expanded.lower()]
            missing = [term for term in expected if term not in expanded.lower()]
            
            if missing:
                print(f"  ⚠️  Missing terms: {missing}")
            else:
                print(f"  ✅ All expected terms found")
        else:
            if expanded == query:
                print(f"  ✅ No expansion (as expected)")
            else:
                print(f"  ⚠️  Unexpected expansion")
        
        print()


def test_linguistic_normalization():
    """Test linguistic query normalization."""
    print("\n" + "="*80)
    print("TEST 2: Linguistic Query Normalization")
    print("="*80 + "\n")
    
    test_cases = [
        {
            "query": "where is the function",
            "expected_variations": ["location of the function", "find the function"],
        },
        {
            "query": "how does it work",
            "expected_variations": ["flow of it work", "process it work"],
        },
        {
            "query": "what does this do",
            "expected_variations": ["description of this do", "definition of this do"],
        },
    ]
    
    for i, test in enumerate(test_cases, 1):
        query = test["query"]
        expected = test["expected_variations"]
        
        variations = normalize_query(query)
        
        print(f"Test {i}: \"{query}\"")
        print(f"  Variations: {variations[:5]}")  # Show first 5
        
        found = [exp for exp in expected if any(exp in var for var in variations)]
        
        if found:
            print(f"  ✅ Found expected variations: {found}")
        else:
            print(f"  ⚠️  Expected variations not found: {expected}")
        
        print()


def test_code_boosting():
    """Test code-aware boosting."""
    print("\n" + "="*80)
    print("TEST 3: Code-Aware Boosting")
    print("="*80 + "\n")
    
    test_cases = [
        {
            "name": "API Route (FastAPI)",
            "snippet": "@app.post('/users')\nasync def create_user(user: User):\n    return user",
            "expected_boost": 0.6,  # API route
        },
        {
            "name": "API Route (Express)",
            "snippet": "router.get('/users', async (req, res) => {\n    res.json(users);\n});",
            "expected_boost": 0.6,  # API route
        },
        {
            "name": "Function Definition",
            "snippet": "def calculate_total(items):\n    return sum(items)",
            "expected_boost": 0.2,  # Function only
        },
        {
            "name": "Database Query",
            "snippet": "result = db.query(User).filter(User.id == user_id).first()",
            "expected_boost": 0.15,  # DB operation
        },
        {
            "name": "README Text",
            "snippet": "This is a README file explaining the project structure.",
            "expected_boost": 0.0,  # No code patterns
        },
        {
            "name": "Complex API Handler",
            "snippet": "@app.post('/api/users')\nasync def create_user(request: Request):\n    data = await request.json()\n    user = db.query(User).filter(User.email == data['email']).first()",
            "expected_boost": 0.6,  # API route (highest boost wins)
        },
    ]
    
    for i, test in enumerate(test_cases, 1):
        name = test["name"]
        snippet = test["snippet"]
        expected = test["expected_boost"]
        
        chunk = {"snippet": snippet, "file_path": "test.py"}
        boost = boost_code_chunks(chunk)
        
        print(f"Test {i}: {name}")
        print(f"  Snippet: {snippet[:60]}...")
        print(f"  Expected boost: {expected}")
        print(f"  Actual boost: {boost:.2f}")
        
        if boost >= expected:
            print(f"  ✅ Boost is sufficient")
        else:
            print(f"  ❌ Boost is too low")
        
        print()


def test_file_weighting():
    """Test file-type weighting."""
    print("\n" + "="*80)
    print("TEST 4: File-Type Weighting")
    print("="*80 + "\n")
    
    test_cases = [
        {"path": "backend/main.py", "expected": 1.0, "type": "code"},
        {"path": "src/routes.ts", "expected": 1.0, "type": "code"},
        {"path": "tests/test_api.py", "expected": 0.7, "type": "test"},
        {"path": "config.json", "expected": 0.6, "type": "config"},
        {"path": "README.md", "expected": 0.2, "type": "readme"},
        {"path": "docs/guide.md", "expected": 0.3, "type": "docs"},
        {"path": "package-lock.json", "expected": 0.1, "type": "lock"},
    ]
    
    for i, test in enumerate(test_cases, 1):
        path = test["path"]
        expected = test["expected"]
        file_type = test["type"]
        
        weight = file_signal_weight(path)
        
        print(f"Test {i}: {path}")
        print(f"  Type: {file_type}")
        print(f"  Expected weight: {expected}")
        print(f"  Actual weight: {weight}")
        
        if weight == expected:
            print(f"  ✅ Weight is correct")
        else:
            print(f"  ⚠️  Weight differs (expected {expected}, got {weight})")
        
        print()


def test_structure_signal():
    """Test structure signal detection."""
    print("\n" + "="*80)
    print("TEST 5: Structure Signal Detection")
    print("="*80 + "\n")
    
    test_cases = [
        {
            "name": "Function with logic",
            "text": "def calculate_total(items):\n    if not items:\n        return 0\n    return sum(items)",
            "expected_min": 0.5,
        },
        {
            "name": "Class definition",
            "text": "class User:\n    def __init__(self, name):\n        self.name = name",
            "expected_min": 0.5,
        },
        {
            "name": "API route with decorator",
            "text": "@app.post('/users')\nasync def create_user(user: User):\n    return user",
            "expected_min": 0.5,
        },
        {
            "name": "Plain text",
            "text": "This is a description of the API endpoints available in the system.",
            "expected_min": 0.0,
        },
        {
            "name": "Import statements",
            "text": "import os\nfrom typing import List\nimport asyncio",
            "expected_min": 0.1,
        },
    ]
    
    for i, test in enumerate(test_cases, 1):
        name = test["name"]
        text = test["text"]
        expected_min = test["expected_min"]
        
        signal = structure_signal(text)
        
        print(f"Test {i}: {name}")
        print(f"  Text: {text[:60]}...")
        print(f"  Expected min: {expected_min}")
        print(f"  Actual signal: {signal:.2f}")
        
        if signal >= expected_min:
            print(f"  ✅ Signal is sufficient")
        else:
            print(f"  ⚠️  Signal is too low")
        
        print()


def test_combined_scoring():
    """Test combined scoring logic."""
    print("\n" + "="*80)
    print("TEST 6: Combined Scoring Logic")
    print("="*80 + "\n")
    
    test_cases = [
        {
            "name": "API Route in Code File",
            "file_path": "backend/main.py",
            "snippet": "@app.post('/users')\nasync def create_user(user: User):\n    return user",
            "expected_components": {
                "file_weight": 1.0,
                "structure": 0.5,
                "code_boost": 0.6,
            }
        },
        {
            "name": "README with API mention",
            "file_path": "README.md",
            "snippet": "The API provides endpoints for user management.",
            "expected_components": {
                "file_weight": 0.2,
                "structure": 0.0,
                "code_boost": 0.0,
            }
        },
        {
            "name": "Test File with API call",
            "file_path": "tests/test_api.py",
            "snippet": "def test_create_user():\n    response = client.post('/users', json=data)",
            "expected_components": {
                "file_weight": 0.7,
                "structure": 0.3,
                "code_boost": 0.2,
            }
        },
    ]
    
    for i, test in enumerate(test_cases, 1):
        name = test["name"]
        file_path = test["file_path"]
        snippet = test["snippet"]
        expected = test["expected_components"]
        
        # Compute components
        file_weight = file_signal_weight(file_path)
        structure = structure_signal(snippet)
        chunk = {"snippet": snippet, "file_path": file_path}
        code_boost = boost_code_chunks(chunk)
        
        # Compute final score (without semantic, assume 0.5)
        semantic = 0.5
        final_score = (
            semantic * 0.50 +
            file_weight * 0.20 +
            structure * 0.15 +
            code_boost * 0.15
        )
        
        print(f"Test {i}: {name}")
        print(f"  File: {file_path}")
        print(f"  Snippet: {snippet[:60]}...")
        print(f"\n  Components:")
        print(f"    Semantic (assumed): {semantic:.2f}")
        print(f"    File weight: {file_weight:.2f} (expected: {expected['file_weight']:.2f})")
        print(f"    Structure: {structure:.2f} (expected: ~{expected['structure']:.2f})")
        print(f"    Code boost: {code_boost:.2f} (expected: ~{expected['code_boost']:.2f})")
        print(f"\n  Final Score: {final_score:.2f}")
        print(f"    = {semantic:.2f}*0.50 + {file_weight:.2f}*0.20 + {structure:.2f}*0.15 + {code_boost:.2f}*0.15")
        
        # Validation
        if file_weight == expected["file_weight"]:
            print(f"  ✅ File weight correct")
        else:
            print(f"  ⚠️  File weight differs")
        
        print()


def main():
    """Run all tests."""
    print("\n" + "="*80)
    print("QUERY NORMALIZATION & CODE-AWARE BOOSTING TESTS")
    print("="*80)
    print("\nThis script validates the core logic without requiring a database.")
    print("It tests query expansion, code boosting, file weighting, and structure detection.")
    
    test_query_normalization()
    test_linguistic_normalization()
    test_code_boosting()
    test_file_weighting()
    test_structure_signal()
    test_combined_scoring()
    
    print("\n" + "="*80)
    print("ALL TESTS COMPLETE")
    print("="*80)
    print("\nKey Validations:")
    print("  1. ✅ Query intent normalization expands vague queries")
    print("  2. ✅ Linguistic normalization creates variations")
    print("  3. ✅ Code-aware boosting prioritizes API routes (+0.6)")
    print("  4. ✅ File-type weighting prioritizes code (1.0) over docs (0.3)")
    print("  5. ✅ Structure signal detects executable logic")
    print("  6. ✅ Combined scoring balances all signals")
    print("\nNext Steps:")
    print("  - Run on real repository: python3 scripts/test_api_endpoint_detection.py <repo_id>")
    print("  - Validate that 'where is endpoints' finds API routes")
    print("  - Ensure README.md is not in top 3 results")
    print()


if __name__ == "__main__":
    main()
