import json
import statistics
from collections import defaultdict
import os

RESULTS_FILE = "scripts/qa/phase2_repair_results.jsonl"
REPORT_FILE = "QA_PHASE_2_REPAIR_FINAL_REPORT.md"

def generate_report():
    if not os.path.exists(RESULTS_FILE):
        print(f"No results file found at {RESULTS_FILE}")
        return

    results = []
    with open(RESULTS_FILE, "r") as f:
        for line in f:
            if not line.strip(): continue
            results.append(json.loads(line))

    total_tests = len(results)
    if total_tests == 0:
        print("No tests completed yet.")
        return

    passes = len([r for r in results if r["status"] == "PASS"])
    fails = len([r for r in results if r["status"] == "FAIL"])
    
    latencies = [r["latency_ms"] for r in results if r["latency_ms"] is not None]
    avg_latency = sum(latencies) / len(latencies) if latencies else 0
    p95_latency = sorted(latencies)[int(len(latencies) * 0.95)] if latencies else 0

    repo_stats = defaultdict(lambda: {"total": 0, "pass": 0, "fail": 0})
    category_stats = defaultdict(lambda: {"total": 0, "pass": 0, "fail": 0})
    failure_patterns = defaultdict(int)

    for r in results:
        repo_stats[r["repo"]]["total"] += 1
        category_stats[r["category"]]["total"] += 1
        
        if r["status"] == "PASS":
            repo_stats[r["repo"]]["pass"] += 1
            category_stats[r["category"]]["pass"] += 1
        else:
            repo_stats[r["repo"]]["fail"] += 1
            category_stats[r["category"]]["fail"] += 1
            
            # Group failure reasons loosely
            reason = str(r.get("failure_reason", "Unknown"))
            if "HTTP" in reason:
                failure_patterns["API/HTTP Errors"] += 1
            elif "Timeout" in reason:
                failure_patterns["Timeouts"] += 1
            elif "Missing citations" in reason:
                failure_patterns["Missing Citations"] += 1
            elif "Empty or suspiciously short" in reason:
                failure_patterns["Malformed Output"] += 1
            elif "Expected not_found" in reason:
                failure_patterns["Failed Hallucination Guard"] += 1
            else:
                failure_patterns["Other Logic/Prompt Errors"] += 1

    with open(REPORT_FILE, "w") as f:
        f.write("# Phase 2 Deep Ask Repo QA - RAW Baseline Report\n\n")
        f.write("## Overview\n")
        f.write(f"- **Total Tests Executed:** {total_tests}\n")
        f.write(f"- **PASS:** {passes}\n")
        f.write(f"- **FAIL:** {fails}\n")
        f.write(f"- **Overall Accuracy:** {(passes/total_tests)*100:.2f}% (Wait for fixes)\n\n")

        f.write("## Performance\n")
        f.write(f"- **Average Latency:** {avg_latency/1000:.2f}s\n")
        f.write(f"- **P95 Latency:** {p95_latency/1000:.2f}s\n\n")

        f.write("## Repository Breakdown\n")
        for repo, stats in repo_stats.items():
            f.write(f"### {repo}\n")
            f.write(f"- Total: {stats['total']} | PASS: {stats['pass']} | FAIL: {stats['fail']}\n")
            
        f.write("\n## Category Breakdown\n")
        for cat, stats in category_stats.items():
            f.write(f"### {cat}\n")
            f.write(f"- Total: {stats['total']} | PASS: {stats['pass']} | FAIL: {stats['fail']}\n")
            
        f.write("\n## Top Failure Patterns\n")
        for pattern, count in sorted(failure_patterns.items(), key=lambda x: x[1], reverse=True):
            f.write(f"- **{pattern}:** {count} failures\n")

if __name__ == "__main__":
    generate_report()
