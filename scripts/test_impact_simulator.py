#!/usr/bin/env python3
"""
Test script for the Change Impact Simulation Engine.

Usage:
    python3 repobrain/scripts/test_impact_simulator.py <repo_id> [file_path]

Examples:
    python3 repobrain/scripts/test_impact_simulator.py abc123
    python3 repobrain/scripts/test_impact_simulator.py abc123 backend/auth.py
"""
import sys
import json
import requests
from pathlib import Path

API_BASE = "http://localhost:8000/api/v1"


def post(repo_id: str, target: dict) -> dict | None:
    try:
        resp = requests.post(
            f"{API_BASE}/repos/{repo_id}/impact-simulate",
            json={"target": target},
            timeout=30,
        )
        if resp.status_code != 200:
            print(f"  ❌ HTTP {resp.status_code}: {resp.text[:300]}")
            return None
        return resp.json()
    except Exception as e:
        print(f"  ❌ Request failed: {e}")
        return None


def check(label: str, condition: bool, warn: bool = False) -> bool:
    icon = "✅" if condition else ("⚠️ " if warn else "❌")
    print(f"    {icon} {label}")
    return condition


def print_section(title: str, items: list[dict], limit: int = 3) -> None:
    if not items:
        print(f"    (none)")
        return
    for i, item in enumerate(items[:limit], 1):
        fn   = item.get("function") or ""
        line = f":{item['line']}" if item.get("line") else ""
        risk = item.get("risk_score", 0)
        verified = "✓" if item.get("verified") else "⚠"
        print(f"    {i}. [{verified}] {item['file']}{line}  {fn}  risk={risk}  ({item.get('reason','')})")
    if len(items) > limit:
        print(f"    ... and {len(items) - limit} more")


def run_test(name: str, repo_id: str, target: dict, expect_empty: bool = False) -> bool:
    print(f"\n{'─'*65}")
    print(f"TEST: {name}")
    print(f"  target = {target}")

    result = post(repo_id, target)
    if result is None:
        return False

    total   = result.get("total_impacted", 0)
    high    = result.get("high_impact", [])
    medium  = result.get("medium_impact", [])
    low     = result.get("low_impact", [])
    evidence = result.get("evidence", [])
    steps   = result.get("next_steps", [])
    breaks  = result.get("likely_breakages", [])
    graph   = result.get("graph", {})
    warning = result.get("warning", "")

    print(f"  summary  : {result.get('summary')}")
    print(f"  total    : {total}  (high={len(high)} medium={len(medium)} low={len(low)})")
    if warning:
        print(f"  ⚠ warning: {warning}")

    ok = True

    # Schema checks (always required)
    ok &= check("response has 'summary'",         "summary"          in result)
    ok &= check("response has 'high_impact'",     "high_impact"      in result)
    ok &= check("response has 'medium_impact'",   "medium_impact"    in result)
    ok &= check("response has 'low_impact'",      "low_impact"       in result)
    ok &= check("response has 'evidence'",        "evidence"         in result)
    ok &= check("response has 'next_steps'",      "next_steps"       in result)
    ok &= check("response has 'likely_breakages'","likely_breakages" in result)
    ok &= check("response has 'graph'",           "graph"            in result)
    ok &= check("graph has 'nodes'",              "nodes"            in graph)
    ok &= check("graph has 'edges'",              "edges"            in graph)
    ok &= check("graph has 'impact_level'",       "impact_level"     in graph)

    if expect_empty:
        ok &= check("empty result is safe (no crash)", total == 0, warn=True)
        ok &= check("next_steps present even when empty", len(steps) > 0)
    else:
        ok &= check("found at least 1 impacted component", total > 0, warn=True)
        if evidence:
            e0 = evidence[0]
            ok &= check("evidence[0] has 'file'",     "file"     in e0)
            ok &= check("evidence[0] has 'reason'",   "reason"   in e0)
            ok &= check("evidence[0] has 'verified'", "verified" in e0)

    # Print details
    if high:
        print(f"\n  HIGH IMPACT ({len(high)}):")
        print_section("", high)
    if medium:
        print(f"\n  MEDIUM IMPACT ({len(medium)}):")
        print_section("", medium)
    if low:
        print(f"\n  LOW IMPACT ({len(low)}):")
        print_section("", low, limit=2)

    if steps:
        print(f"\n  NEXT STEPS:")
        for s in steps[:4]:
            print(f"    → {s}")

    if breaks:
        print(f"\n  LIKELY BREAKAGES:")
        for b in breaks[:3]:
            print(f"    ⚡ {b}")

    print(f"\n  GRAPH: {len(graph.get('nodes',[]))} nodes, {len(graph.get('edges',[]))} edges, level={graph.get('impact_level')}")

    status = "✅ PASSED" if ok else "❌ FAILED"
    print(f"\n  {status}")
    return ok


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_impact_simulator.py <repo_id> [file_path]")
        sys.exit(1)

    repo_id    = sys.argv[1]
    file_path  = sys.argv[2] if len(sys.argv) > 2 else None

    print(f"\n{'='*65}")
    print("CHANGE IMPACT SIMULATION ENGINE — TEST SUITE")
    print(f"{'='*65}")
    print(f"Repository: {repo_id}")

    results: dict[str, bool] = {}

    # Test 1: valid file target
    target_file = file_path or "auth.py"
    results["file target"] = run_test(
        f"File target: {target_file}",
        repo_id,
        {"type": "file", "value": target_file},
    )

    # Test 2: unknown file → safe empty response
    results["unknown file"] = run_test(
        "Unknown file (safe empty response)",
        repo_id,
        {"type": "file", "value": "__nonexistent_file_xyz__.py"},
        expect_empty=True,
    )

    # Test 3: function target
    results["function target"] = run_test(
        "Function target: login",
        repo_id,
        {"type": "function", "value": "login"},
    )

    # Test 4: api target
    results["api target"] = run_test(
        "API target: /login",
        repo_id,
        {"type": "api", "value": "/login"},
    )

    # Summary
    print(f"\n{'='*65}")
    print("RESULTS")
    print(f"{'='*65}")
    passed = sum(1 for v in results.values() if v)
    for name, ok in results.items():
        print(f"  {'✅' if ok else '❌'} {name}")
    print(f"\n  {passed}/{len(results)} tests passed")

    if passed == len(results):
        print("\n✅ ALL TESTS PASSED — Impact Simulator is working end-to-end")
    else:
        print("\n⚠️  Some tests failed.")
        print("   Tips:")
        print("   - Run graph sync first: POST /api/v1/repos/{repo_id}/graph/sync")
        print("   - Verify the repository is indexed")
        print("   - Check that DependencyEdge rows exist for this repo")


if __name__ == "__main__":
    main()
