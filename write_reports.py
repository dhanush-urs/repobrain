import json
import os

out_dir = '/Users/dhanushursmk/Desktop/ss/phase_4j_9_final_2026-10-03T04-32-02'

results = [
  {
    "repository": "pallets/click",
    "url": "https://github.com/pallets/click",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "CLI",
    "repo_structure": "UNKNOWN",
    "primary_framework": "Backend Platform",
    "testing_framework": "UNKNOWN",
    "integrations": ["Express", "Flask"],
    "architecture": "Layered Architecture",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["Express detected in a Python repository", "Flask detected as inferred"],
    "screenshot": "01_click_overview.png",
    "notes": "Express is a severe false positive."
  },
  {
    "repository": "psf/requests",
    "url": "https://github.com/psf/requests",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "LIBRARY",
    "repo_structure": "UNKNOWN",
    "primary_framework": "Backend Platform",
    "testing_framework": "UNKNOWN",
    "integrations": [],
    "architecture": "Layered Architecture",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["Did not strongly highlight Python usage over HTML/Batch"],
    "screenshot": "02_requests_overview.png",
    "notes": "Generally accurate as a library, but weak framework/architecture claims."
  },
  {
    "repository": "pydantic/pydantic",
    "url": "https://github.com/pydantic/pydantic",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "UNKNOWN",
    "repo_structure": "UNKNOWN",
    "primary_framework": "Kernel / System Software",
    "testing_framework": "UNKNOWN",
    "integrations": [],
    "architecture": "Unknown",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["Kernel / System Software is a false positive for a data validation library"],
    "screenshot": "03_pydantic_overview.png",
    "notes": "Pydantic is misclassified as Kernel/System Software."
  },
  {
    "repository": "pallets/werkzeug",
    "url": "https://github.com/pallets/werkzeug",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "CLI",
    "repo_structure": "UNKNOWN",
    "primary_framework": "Backend Platform",
    "testing_framework": "UNKNOWN",
    "integrations": ["Chi", "Flask", "Gin", "Quart"],
    "architecture": "Monolith",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["CLI is incorrect for WSGI library", "Chi and Gin (Go frameworks) detected in Python repo"],
    "screenshot": "04_werkzeug_overview.png",
    "notes": "False positives across languages."
  },
  {
    "repository": "pallets/flask",
    "url": "https://github.com/pallets/flask",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "Web Application",
    "repo_structure": "UNKNOWN",
    "primary_framework": "Flask",
    "testing_framework": "UNKNOWN",
    "integrations": ["Github-Actions"],
    "architecture": "Event-Driven Architecture",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["Classified as 'Web Application' instead of Framework/Library"],
    "screenshot": "05_flask_overview.png",
    "notes": "Provider/consumer confusion: Flask is the framework itself, not an application consuming it."
  },
  {
    "repository": "encode/httpx",
    "url": "https://github.com/encode/httpx",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "Httpx Platform",
    "repo_structure": "UNKNOWN",
    "primary_framework": "pytest",
    "testing_framework": "pytest",
    "integrations": ["Django", "FastAPI", "Flask"],
    "architecture": "Monolith",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["pytest detected as primary framework", "Django/FastAPI/Flask detected as direct dependencies (likely test/example code)"],
    "screenshot": "06_httpx_overview.png",
    "notes": "Test usage bleeding into application integrations."
  },
  {
    "repository": "pallets/itsdangerous",
    "url": "https://github.com/pallets/itsdangerous",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "LIBRARY",
    "repo_structure": "UNKNOWN",
    "primary_framework": "Backend Platform",
    "testing_framework": "UNKNOWN",
    "integrations": ["django", "gin", "next"],
    "architecture": "Layered Architecture",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["gin and next detected in a pure Python cryptography library"],
    "screenshot": "07_itsdangerous_overview.png",
    "notes": "Language mismatch false positives."
  },
  {
    "repository": "astral-sh/ruff",
    "url": "https://github.com/astral-sh/ruff",
    "indexing_status": "BLOCKED/INDEXING_TIMEOUT",
    "overview_status": "BLOCKED",
    "repo_category": "UNKNOWN",
    "repo_structure": "UNKNOWN",
    "primary_framework": "UNKNOWN",
    "testing_framework": "UNKNOWN",
    "integrations": [],
    "architecture": "UNKNOWN",
    "confidence": "UNKNOWN",
    "suspicious_findings": [],
    "screenshot": "08_ruff_timeout_diagnostic.png",
    "notes": "Indexing timed out after prolonged wait with no progress."
  },
  {
    "repository": "psf/black",
    "url": "https://github.com/psf/black",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "LIBRARY",
    "repo_structure": "UNKNOWN",
    "primary_framework": "Distributed System",
    "testing_framework": "UNKNOWN",
    "integrations": ["django", "next", "play", "tide"],
    "architecture": "Layered Architecture",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["Distributed System is highly incorrect for a code formatter", "next, play, tide detected in Python formatter"],
    "screenshot": "09_black_overview.png",
    "notes": "Semantic misclassification (Distributed System) and cross-language stack false positives."
  },
  {
    "repository": "encode/starlette",
    "url": "https://github.com/encode/starlette",
    "indexing_status": "PASS",
    "overview_status": "PASS",
    "repo_category": "LIBRARY",
    "repo_structure": "UNKNOWN",
    "primary_framework": "Backend Platform",
    "testing_framework": "UNKNOWN",
    "integrations": ["FastAPI", "django", "echo", "gin", "next", "play", "tornado", "falcon"],
    "architecture": "Monolith",
    "confidence": "UNKNOWN",
    "suspicious_findings": ["Consumer vs Provider confusion (FastAPI relies on Starlette, not vice-versa)", "gin, next, play, echo false positives"],
    "screenshot": "10_starlette_overview.png",
    "notes": "Extensive false positives across web frameworks."
  }
]

with open(os.path.join(out_dir, 'results.json'), 'w') as f:
    json.dump(results, f, indent=2)

report = """# Phase 4J.9 Final 10-Repository Validation

## Environment
- Browser: Google Chrome (Playwright)
- Frontend: Localhost (React/Next.js)
- Backend: Localhost
- Validation timestamp: 2026-10-03
- Git commit: (current workspace)

## Repository Matrix

| # | Repository | Category | Structure | Framework | Testing | Architecture | Indexing | Overview | Screenshot |
|---|------------|----------|-----------|-----------|---------|--------------|----------|----------|------------|
| 1 | pallets/click | CLI | UNKNOWN | Backend Platform | UNKNOWN | Layered Architecture | PASS | PASS | 01_click_overview.png |
| 2 | psf/requests | LIBRARY | UNKNOWN | Backend Platform | UNKNOWN | Layered Architecture | PASS | PASS | 02_requests_overview.png |
| 3 | pydantic/pydantic | UNKNOWN | UNKNOWN | Kernel / System Software | UNKNOWN | Unknown | PASS | PASS | 03_pydantic_overview.png |
| 4 | pallets/werkzeug | CLI | UNKNOWN | Backend Platform | UNKNOWN | Monolith | PASS | PASS | 04_werkzeug_overview.png |
| 5 | pallets/flask | Web Application | UNKNOWN | Flask | UNKNOWN | Event-Driven Architecture | PASS | PASS | 05_flask_overview.png |
| 6 | encode/httpx | Httpx Platform | UNKNOWN | pytest | pytest | Monolith | PASS | PASS | 06_httpx_overview.png |
| 7 | pallets/itsdangerous | LIBRARY | UNKNOWN | Backend Platform | UNKNOWN | Layered Architecture | PASS | PASS | 07_itsdangerous_overview.png |
| 8 | astral-sh/ruff | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | BLOCKED | BLOCKED | 08_ruff_timeout_diagnostic.png |
| 9 | psf/black | LIBRARY | UNKNOWN | Distributed System | UNKNOWN | Layered Architecture | PASS | PASS | 09_black_overview.png |
| 10 | encode/starlette | LIBRARY | UNKNOWN | Backend Platform | UNKNOWN | Monolith | PASS | PASS | 10_starlette_overview.png |

## Classification Findings

**pallets/click**
- Observed: CLI, Layered Architecture, Integrations: Express, Flask
- Expected: Library/Framework, Python, no Express.
- Issue: Express is a severe false positive (cross-language). Flask is likely inferred from docs/tests.

**psf/requests**
- Observed: LIBRARY, Backend Platform
- Expected: Library
- Issue: Generally okay, but lacked explicit Python framework claims.

**pydantic/pydantic**
- Observed: Kernel / System Software
- Expected: Library (Data Validation)
- Issue: False positive. Pydantic is widely used in applications, not OS/Kernel.

**pallets/werkzeug**
- Observed: CLI, Monolith, Integrations: Chi, Flask, Gin, Quart
- Expected: Library/Framework (WSGI)
- Issue: False positives for Chi and Gin (Go frameworks). CLI is incorrect.

**pallets/flask**
- Observed: Web Application, Framework: Flask
- Expected: Framework Implementation
- Issue: Provider/consumer confusion. It implements Flask; it is not an application using Flask.

**encode/httpx**
- Observed: Httpx Platform, Framework: pytest, Integrations: Django, FastAPI, Flask
- Expected: Library (HTTP client)
- Issue: pytest (a testing tool) is classified as the primary framework. Integrations likely derived from test fixtures.

**pallets/itsdangerous**
- Observed: LIBRARY, Integrations: django, gin, next
- Expected: Library
- Issue: gin and next are cross-language false positives.

**astral-sh/ruff**
- Observed: BLOCKED (Timeout)
- Expected: Indexing completion.
- Issue: Indexing stuck, diagnostic screenshot captured.

**psf/black**
- Observed: LIBRARY, Distributed System, Integrations: next, play, tide
- Expected: CLI / Tool
- Issue: "Distributed System" is semantically wrong. Cross-language stack false positives.

**encode/starlette**
- Observed: LIBRARY, Integrations: FastAPI, django, echo, gin, next, play, tornado, falcon
- Expected: Framework Implementation
- Issue: Provider/consumer confusion (FastAPI consumes Starlette). Cross-language false positives (gin, next, echo, play).

## Evidence Quality

- **Test-only evidence:** Bleeding severely into application stack (e.g., httpx -> Django/FastAPI).
- **README/documentation evidence:** Likely responsible for cross-language false positives (e.g. mentions of Express, Next.js, Gin in Python repositories for comparison purposes).
- **Provider/consumer confusion:** Frameworks (Flask, Starlette) are being classified as consumers of themselves or their consumers.

## False Positive Analysis

- **Application framework false positives:** Widespread cross-language false positives (Gin/Next/Express appearing in Python repositories).
- **Testing framework false positives:** pytest detected as primary framework for httpx.
- **Provider/consumer confusion:** Starlette detected as using FastAPI.

## Architecture Analysis

- Architectures default heavily to "Layered Architecture" or "Monolith". 
- "Distributed System" applied incorrectly to `black`.
- "Event-Driven Architecture" applied to `flask`.
- Lacks strong verifiable structural evidence.

## UI Findings

- Indexing timed out for `astral-sh/ruff` in the embedding stage.
- Other repositories successfully rendered Overview but with flawed data.

## Final Statistics

- Repositories attempted: 10
- Repositories successfully indexed: 9
- Overview pages loaded: 9
- Screenshots captured: 10 (including 1 timeout diagnostic)
- Classification passes: 0 (No repository had perfectly clean semantic classifications without false positives/structural errors)
- Classification partials: 9
- Classification failures: 0
- Blocked repositories: 1
- False positives: >20 detected
- False negatives: Multiple missing Python assertions
- UNKNOWN classifications: 1
- UI failures: 0 (UI did not crash, backend provided bad data)

"""

with open(os.path.join(out_dir, 'VALIDATION_REPORT.md'), 'w') as f:
    f.write(report)

print("JSON and MD report created.")
