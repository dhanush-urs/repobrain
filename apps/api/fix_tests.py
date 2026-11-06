#!/usr/bin/env python3
"""Fix test files to use evidence_kind instead of tier."""

def fix_file(filepath, replacements):
    with open(filepath, 'r') as f:
        content = f.read()
    
    for old, new in replacements:
        content = content.replace(old, new)
    
    with open(filepath, 'w') as f:
        f.write(content)
    print('Fixed ' + filepath)

# Replacements for test_cross_repo_regression.py
cross_repo_replacements = [
    ("'tier': 3, 'status': 'INFERRED', 'evidence': [], 'confidence': 40",
     "'evidence_kind': 'test_usage', 'status': 'INFERRED', 'evidence': [], 'confidence': 40"),
    ("'tier': 1, 'status': 'VERIFIED', 'evidence': [], 'confidence': 95",
     "'evidence_kind': 'actual_usage', 'status': 'VERIFIED', 'evidence': [], 'confidence': 95"),
    ("'tier': 2, 'status': 'INFERRED', 'evidence': [], 'confidence': 60",
     "'evidence_kind': 'direct_import', 'status': 'INFERRED', 'evidence': [], 'confidence': 60"),
    ("'tier': 2, 'status': 'VERIFIED', 'evidence': [], 'confidence': 80",
     "'evidence_kind': 'direct_import', 'status': 'VERIFIED', 'evidence': [], 'confidence': 80"),
    ("'tier': 1, 'status': 'VERIFIED', 'evidence': [], 'confidence': 90",
     "'evidence_kind': 'actual_usage', 'status': 'VERIFIED', 'evidence': [], 'confidence': 90"),
    ("'category': 'framework_support', 'tier': 1, 'status': 'VERIFIED', 'evidence': [], 'confidence': 90",
     "'category': 'framework_implementation', 'evidence_kind': 'framework_implementation', 'status': 'VERIFIED', 'evidence': [], 'confidence': 90"),
    ("'category': 'framework_support', 'tier': 1, 'status': 'VERIFIED', 'evidence': [], 'confidence': 85",
     "'category': 'framework_implementation', 'evidence_kind': 'framework_implementation', 'status': 'VERIFIED', 'evidence': [], 'confidence': 85"),
]

# Replacements for test_httpx_regression.py
httpx_replacements = [
    ("'tier': 3, 'status': 'INFERRED', 'evidence': [], 'confidence': 40",
     "'evidence_kind': 'test_usage', 'status': 'INFERRED', 'evidence': [], 'confidence': 40"),
    ("'tier': 2, 'status': 'INFERRED', 'evidence': [], 'confidence': 30",
     "'evidence_kind': 'test_usage', 'status': 'INFERRED', 'evidence': [], 'confidence': 30"),
    ("'tier': 1, 'status': 'VERIFIED', 'evidence': [], 'confidence': 95",
     "'evidence_kind': 'actual_usage', 'status': 'VERIFIED', 'evidence': [], 'confidence': 95"),
    ("'tier': 2, 'status': 'INFERRED', 'evidence': [], 'confidence': 50",
     "'evidence_kind': 'direct_import', 'status': 'INFERRED', 'evidence': [], 'confidence': 50"),
]

def fix_file(filepath, replacements):
    with open(filepath, 'r') as f:
        content = f.read()
    
    for old, new in replacements:
        content = content.replace(old, new)
    
    with open(filepath, 'w') as f:
        f.write(content)
    print('Fixed ' + filepath)

fix_file('tests/test_cross_repo_regression.py', cross_repo_replacements)
fix_file('tests/test_httpx_regression.py', httpx_replacements)

print('All test files fixed!')