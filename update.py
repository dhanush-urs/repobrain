import re

content = open("apps/api/app/parsers/framework_detector.py").read()

if '"Express":' not in content:
    express_rule = """    "Express": {
        "deps": ["express"],
        "patterns": [r"require\(['"']express['"']\)", r"import express from", r"app\.listen\(", r"express\.Router\("],
        "files": ["server.js", "app.js", "index.js"]
    },
"""
    content = content.replace('"Django": {', express_rule + '    "Django": {')

content = content.replace('INFRA_FRAMEWORKS = {"Postgres", "Redis", "Neo4j", "Celery", "Docker", "Kubernetes"}', 'INFRA_FRAMEWORKS = {"Postgres", "Redis", "Neo4j", "Celery", "Docker", "Kubernetes"}\nSYSTEM_FRAMEWORKS = {"Static HTML/CSS/JavaScript"}')

# add heuristic to skip static HTML fallback if systems code
if "is_system_heavy" not in content:
    new_fallback = """
    system_code_exts = {".c", ".cpp", ".h", ".hpp", ".rs", ".go"}
    sys_file_count = sum(1 for ext in extensions if ext in system_code_exts)
    web_file_count = sum(1 for ext in extensions if ext in {".html", ".css", ".js"})
    
    is_system_heavy = sys_file_count > web_file_count and sys_file_count > 0

    new_state = {}
    if best_candidate:
        new_state = {
            "candidate": best_candidate,
            "confidence": max_confidence,
            "evidence_sources": evidence,
            "locked": max_confidence >= 0.8
        }
    elif not res and not is_system_heavy and any(ext in extensions for ext in {".html", ".css", ".js"}):"""
    content = content.replace("""
    new_state = {}
    if best_candidate:
        new_state = {
            "candidate": best_candidate,
            "confidence": max_confidence,
            "evidence_sources": evidence,
            "locked": max_confidence >= 0.8
        }
    elif not res and any(ext in extensions for ext in {".html", ".css", ".js"}):""", new_fallback)

open("apps/api/app/parsers/framework_detector.py", "w").write(content)
