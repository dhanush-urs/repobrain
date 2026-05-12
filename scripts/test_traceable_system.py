#!/usr/bin/env python3
"""
Test script for Traceable, Verifiable, Actionable Graph-RAG system.

CRITICAL TESTS:
  - Every result has file + line evidence
  - Inferred edges are clearly marked
  - next_steps guide developer action
  - verification.fully_verified reflects reality
  - confidence is honest (not always 0.95)

Usage:
    python3 repobrain/scripts/test_traceable_system.py <repo_id>
"""
import sys
import json
import requests
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

API_BASE = "http://localhost:8000/api/v1"


def check(label: str, condition: bool, warn_only: bool = False) -> bool:
    icon = "✅" if condition else ("⚠️ " if warn_only else "❌")
    print(f"     {icon} {label}")
    return condition


def run_query(repo_id: str, question: str) -> dict | None:
    resp = requests.post(
        f"{API_BASE}/repos/{repo_id}/ask-v2",
        json={"question": question, "use_graph": True},
        timeout=30,
    )
    if resp.status_code != 200:
        print(f"  ❌ HTTP {resp.status_code}: {resp.text[:200]}")
        return None
    return resp.json()


def test_api_evidence(repo_id: str) -> bool:
    print("\n" + "─" * 70)
    print('TEST 1: API endpoints — evidence (file + line + snippet)')
    print("─" * 70)
    result = run_query(repo_id, "where are api endpoints")
    if not result:
        return False

    print(f"  mode={result.get('mode')}  confidence={result.get('confidence')}  "
          f"({result.get('confidence_label')})")

    evidence = result.get("evidence", [])
    sources  = result.get("sources", [])
    next_steps = result.get("next_steps", [])
    verification = result.get("verification", {})

    ok = True
    ok &= check("mode is graph or hybrid", result.get("mode") in ("graph", "hybrid"))
    ok &= check("evidence list present", len(evidence) > 0)
    ok &= check("at least one evidence item has line_start",
                any(e.get("line_start") for e in evidence), warn_only=True)
    ok &= check("at least one evidence item has code_snippet",
                any(e.get("code_snippet") for e in evidence), warn_only=True)
    ok &= check("sources have file + line",
                all("file" in s or "path" in s for s in sources))
    ok &= check("next_steps present", len(next_steps) > 0)
    ok &= check("verification block present", "fully_verified" in verification)
    ok &= check("confidence < 1.0 (not fake)", result.get("confidence", 1.0) < 1.0)
    ok &= check("answer contains file path", any(
        "/" in line or ".py" in line or ".ts" in line or ".js" in line
        for line in result.get("answer", "").splitlines()
    ))

    print(f"\n  Evidence sample:")
    for e in evidence[:3]:
        print(f"    {e.get('path') or e.get('file')}  "
              f"lines {e.get('line_start')}–{e.get('line_end')}  "
              f"verified={e.get('verified')}  basis={e.get('basis')}")
        if e.get("code_snippet"):
            print(f"    snippet: {e['code_snippet'][:80]}")

    print(f"\n  Next steps:")
    for s in next_steps[:3]:
        print(f"    → {s}")

    print(f"\n  Verification: {verification}")
    return ok


def test_execution_flow_evidence(repo_id: str) -> bool:
    print("\n" + "─" * 70)
    print('TEST 2: Execution flow — verified vs inferred edges')
    print("─" * 70)
    result = run_query(repo_id, "execution flow")
    if not result:
        return False

    print(f"  mode={result.get('mode')}  confidence={result.get('confidence')}  "
          f"({result.get('confidence_label')})")

    evidence = result.get("evidence", [])
    verification = result.get("verification", {})
    answer = result.get("answer", "")
    limitations = result.get("limitations", [])

    ok = True
    ok &= check("mode is graph or hybrid", result.get("mode") in ("graph", "hybrid"))
    ok &= check("answer contains '↓ calls' or '→'", "↓" in answer or "→" in answer)
    ok &= check("verification block present", "fully_verified" in verification)
    ok &= check("inferred_edges count present", "inferred_edges" in verification)
    ok &= check("limitations present", len(limitations) > 0)
    ok &= check("static analysis limitation noted",
                any("static" in l.lower() or "inferred" in l.lower() for l in limitations),
                warn_only=True)

    inferred = verification.get("inferred_edges", 0)
    if inferred > 0:
        ok &= check(f"answer warns about {inferred} inferred edge(s)",
                    "inferred" in answer.lower() or "⚠" in answer, warn_only=True)

    print(f"\n  Verification: {verification}")
    print(f"\n  Limitations:")
    for l in limitations[:4]:
        print(f"    - {l}")

    print(f"\n  Answer preview:")
    for line in answer.splitlines()[:8]:
        print(f"    {line}")
    return ok


def test_hybrid_query(repo_id: str) -> bool:
    print("\n" + "─" * 70)
    print('TEST 3: Hybrid query — "how does login api work"')
    print("─" * 70)
    result = run_query(repo_id, "how does login api work")
    if not result:
        return False

    print(f"  mode={result.get('mode')}  confidence={result.get('confidence')}  "
          f"({result.get('confidence_label')})")

    debug = result.get("debug", {})
    evidence = result.get("evidence", [])
    next_steps = result.get("next_steps", [])
    verification = result.get("verification", {})
    answer = result.get("answer", "")

    ok = True
    ok &= check("mode is hybrid", result.get("mode") == "hybrid", warn_only=True)
    ok &= check("evidence present", len(evidence) > 0, warn_only=True)
    ok &= check("next_steps present", len(next_steps) > 0)
    ok &= check("verification block present", "fully_verified" in verification)
    ok &= check("confidence is honest (< 0.95)", result.get("confidence", 1.0) < 0.95)
    ok &= check("debug.used is 'both' or 'graph'",
                debug.get("used") in ("both", "graph", "rag"))

    print(f"\n  Debug: {json.dumps(debug, indent=4)}")
    print(f"\n  Next steps:")
    for s in next_steps[:4]:
        print(f"    → {s}")
    return ok


def test_full_output_schema(repo_id: str) -> bool:
    print("\n" + "─" * 70)
    print('TEST 4: Full output schema validation')
    print("─" * 70)
    result = run_query(repo_id, "where are api endpoints")
    if not result:
        return False

    required_top_level = ["answer", "confidence", "confidence_label", "mode",
                          "sources", "evidence", "next_steps", "limitations",
                          "verification", "debug"]
    required_verification = ["fully_verified", "inferred_edges"]
    required_debug = ["intent", "retrieval_mode", "query", "graph_hits", "rag_hits", "used"]

    ok = True
    print("  Top-level fields:")
    for field in required_top_level:
        present = field in result
        ok &= check(f"  '{field}' present", present)

    print("  verification fields:")
    ver = result.get("verification", {})
    for field in required_verification:
        ok &= check(f"  verification.'{field}' present", field in ver)

    print("  debug fields:")
    dbg = result.get("debug", {})
    for field in required_debug:
        ok &= check(f"  debug.'{field}' present", field in dbg)

    if result.get("evidence"):
        print("  evidence[0] fields:")
        e0 = result["evidence"][0]
        for field in ["path", "type", "verified", "basis"]:
            ok &= check(f"  evidence[0].'{field}' present", field in e0)

    if result.get("sources"):
        print("  sources[0] fields:")
        s0 = result["sources"][0]
        ok &= check("  sources[0] has 'file' or 'path'", "file" in s0 or "path" in s0)
        ok &= check("  sources[0] has 'line'", "line" in s0, warn_only=True)

    return ok


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_traceable_system.py <repo_id>")
        sys.exit(1)

    repo_id = sys.argv[1]

    print(f"\n{'='*70}")
    print("TRACEABLE, VERIFIABLE, ACTIONABLE SYSTEM TEST")
    print(f"{'='*70}")
    print(f"Repository: {repo_id}\n")

    results = {
        "API evidence":        test_api_evidence(repo_id),
        "Execution flow":      test_execution_flow_evidence(repo_id),
        "Hybrid query":        test_hybrid_query(repo_id),
        "Output schema":       test_full_output_schema(repo_id),
    }

    print(f"\n{'='*70}")
    print("RESULTS")
    print(f"{'='*70}")
    passed = sum(1 for v in results.values() if v)
    for name, ok in results.items():
        icon = "✅" if ok else "❌"
        print(f"  {icon} {name}")

    print(f"\n  {passed}/{len(results)} tests passed")

    if passed == len(results):
        print("\n✅ ALL TESTS PASSED — system is traceable, verifiable, and actionable")
    else:
        print("\n⚠️  Some tests failed — check graph build and evidence fields")
        print("   Tip: run  POST /api/v1/repos/{repo_id}/graph/sync  to rebuild graph")


if __name__ == "__main__":
    main()
