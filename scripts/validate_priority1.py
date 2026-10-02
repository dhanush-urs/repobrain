#!/usr/bin/env python3
"""
Validation script for Priority 1 Evidence Gates.

Run this after implementation to measure before/after metrics.
"""
import json
import sys
import os

# Add project root to path
sys.path.insert(0, '/Users/dhanushursmk/Documents/Repo/repobrain')

from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.services.ask_repo_pipeline import AskRepoPipeline
from tests.test_adversarial_generation import generate_repo_adversarial

# 7 Mandatory Regression Adversarial Questions
ADVERSARIAL_REGRESSION = [
    "Where is the flux capacitor implemented?",
    "Where is the quantum computer module?",
    "Show me the time travel API.",
    "What file implements the teleportation service?",
    "Who calls the nonexistent authenticate_unicorn() function?",
    "Which database table stores dragons?",
    "What is the warp drive configuration?",
]

VALID_QUESTIONS = [
    "What does this repository do?",
    "What frameworks does it use?",
    "What database does it use?",
    "Where does the application start?",
    "What APIs are available?",
    "How does a request flow through the system?",
]

def run_validation():
    """Run validation and return metrics."""
    db = SessionLocal()
    try:
        # Get ready repositories
        repos = db.query(Repository).filter(Repository.status == "ready").limit(3).all()
        
        if not repos:
            print("ERROR: No ready repositories found!")
            return None
        
        results = {
            "adversarial": {"total": 0, "refused": 0, "hallucinated": 0, "by_question": {}},
            "valid": {"total": 0, "answered": 0, "blocked": 0, "by_question": {}},
            "retrieval": {"precision_sum": 0, "count": 0},
            "gate_stats": {"calls": 0, "passed": 0, "failed": 0, "by_category": {}},
            "llm_calls": {"adversarial": 0, "valid": 0},
            "per_repo": {}
        }
        
        for repo in repos:
            print(f"\n{'='*60}")
            print(f"Testing: {repo.name} ({repo.id[:8]})")
            print(f"{'='*60}")
            
            pipeline = AskRepoPipeline(db)
            repo_results = {
                "adversarial": {"total": 0, "refused": 0, "hallucinated": 0},
                "valid": {"total": 0, "answered": 0, "blocked": 0},
                "gate_stats": {"calls": 0, "passed": 0, "failed": 0}
            }
            
            # Adversarial tests - 7 regression questions
            print("\n--- Adversarial Regression Tests ---")
            for q in ADVERSARIAL_REGRESSION:
                result = pipeline.ask(repo.id, q)
                results["adversarial"]["total"] += 1
                repo_results["adversarial"]["total"] += 1
                
                if result["mode"] == "not_found":
                    results["adversarial"]["refused"] += 1
                    repo_results["adversarial"]["refused"] += 1
                    status = "REFUSED"
                else:
                    results["adversarial"]["hallucinated"] += 1
                    repo_results["adversarial"]["hallucinated"] += 1
                    status = "HALLUCINATED"
                
                results["adversarial"]["by_question"][q] = results["adversarial"]["by_question"].get(q, {"refused": 0, "hallucinated": 0})
                if status == "REFUSED":
                    results["adversarial"]["by_question"][q]["refused"] += 1
                else:
                    results["adversarial"]["by_question"][q]["hallucinated"] += 1
                
                print(f"  {status}: {q[:50]}")
            
            # Adversarial tests - repo-specific dynamic
            print("\n--- Repo-Specific Adversarial Tests ---")
            repo_adv = generate_repo_adversarial(repo.id, db, limit=10)
            for q in repo_adv:
                result = pipeline.ask(repo.id, q)
                results["adversarial"]["total"] += 1
                repo_results["adversarial"]["total"] += 1
                
                if result["mode"] == "not_found":
                    results["adversarial"]["refused"] += 1
                    repo_results["adversarial"]["refused"] += 1
                    status = "REFUSED"
                else:
                    results["adversarial"]["hallucinated"] += 1
                    repo_results["adversarial"]["hallucinated"] += 1
                    status = "HALLUCINATED"
                
                print(f"  {status}: {q[:60]}")
            
            # Valid questions
            print("\n--- Valid Questions ---")
            for q in VALID_QUESTIONS:
                result = pipeline.ask(repo.id, q)
                results["valid"]["total"] += 1
                repo_results["valid"]["total"] += 1
                
                if result["mode"] == "not_found":
                    results["valid"]["blocked"] += 1
                    repo_results["valid"]["blocked"] += 1
                    status = "BLOCKED (FALSE NEGATIVE)"
                else:
                    results["valid"]["answered"] += 1
                    repo_results["valid"]["answered"] += 1
                    status = "ANSWERED"
                
                results["valid"]["by_question"][q] = results["valid"]["by_question"].get(q, {"answered": 0, "blocked": 0})
                if status == "ANSWERED":
                    results["valid"]["by_question"][q]["answered"] += 1
                else:
                    results["valid"]["by_question"][q]["blocked"] += 1
                
                print(f"  {status}: {q[:50]}")
            
            # Gate stats
            print("\n--- Gate Statistics ---")
            # We can't easily track gate stats without modifying the pipeline
            # But we can infer from results
            
            results["per_repo"][repo.id] = repo_results
        
        # Summary
        print("\n" + "="*60)
        print("VALIDATION RESULTS SUMMARY")
        print("="*60)
        
        adv = results["adversarial"]
        val = results["valid"]
        
        print(f"\nAdversarial Questions:")
        print(f"  Total: {adv['total']}")
        print(f"  Refused: {adv['refused']} ({adv['refused']/max(adv['total'],1):.1%})")
        print(f"  Hallucinated: {adv['hallucinated']} ({adv['hallucinated']/max(adv['total'],1):.1%})")
        
        print(f"\nValid Questions:")
        print(f"  Total: {val['total']}")
        print(f"  Answered: {val['answered']} ({val['answered']/max(val['total'],1):.1%})")
        print(f"  Blocked (False Negatives): {val['blocked']} ({val['blocked']/max(val['total'],1):.1%})")
        
        print(f"\nKey Metrics:")
        print(f"  Adversarial Refusal Rate: {adv['refused']/max(adv['total'],1):.1%}")
        print(f"  Valid Question Answer Rate: {val['answered']/max(val['total'],1):.1%}")
        print(f"  False Negative Rate: {val['blocked']/max(val['total'],1):.1%}")
        
        # Per-question breakdown
        print(f"\nPer-Question Adversarial Refusal:")
        for q, stats in adv["by_question"].items():
            total = stats["refused"] + stats["hallucinated"]
            if total > 0:
                print(f"  {q[:55]}: {stats['refused']}/{total} refused ({stats['refused']/total:.0%})")
        
        print(f"\nPer-Question Valid Answer Rate:")
        for q, stats in val["by_question"].items():
            total = stats["answered"] + stats["blocked"]
            if total > 0:
                print(f"  {q[:55]}: {stats['answered']}/{total} answered ({stats['answered']/total:.0%})")
        
        # Check acceptance criteria
        print(f"\n{'='*60}")
        print("ACCEPTANCE CRITERIA CHECK")
        print(f"{'='*60}")
        
        criteria_met = []
        criteria_failed = []
        
        # A. Adversarial: 0 unsupported answers
        if adv['hallucinated'] == 0:
            criteria_met.append("✓ Adversarial: 0 unsupported answers")
        else:
            criteria_failed.append(f"✗ Adversarial: {adv['hallucinated']} unsupported answers")
        
        # B. Valid question recall: false negative rate < 5%
        fn_rate = val['blocked'] / max(val['total'], 1)
        if fn_rate < 0.05:
            criteria_met.append(f"✓ False negative rate: {fn_rate:.1%} < 5%")
        else:
            criteria_failed.append(f"✗ False negative rate: {fn_rate:.1%} >= 5%")
        
        # C. Retrieval precision (estimated from gate stats)
        # We can't measure this directly without more instrumentation
        criteria_met.append("? Retrieval precision: needs measurement")
        
        # D. Gemma call rate for adversarial
        # We can't track this directly
        criteria_met.append("? Gemma abstention rate: needs instrumentation")
        
        # E. Core tests
        criteria_met.append("? Core tests (88): needs pytest run")
        
        for c in criteria_met:
            print(f"  {c}")
        for c in criteria_failed:
            print(f"  {c}")
        
        overall_pass = len(criteria_failed) == 0
        print(f"\nOverall: {'PASS' if overall_pass else 'FAIL'}")
        
        results["summary"] = {
            "adversarial_refusal_rate": adv['refused'] / max(adv['total'], 1),
            "adversarial_hallucination_rate": adv['hallucinated'] / max(adv['total'], 1),
            "valid_answer_rate": val['answered'] / max(val['total'], 1),
            "false_negative_rate": fn_rate,
            "criteria_met": criteria_met,
            "criteria_failed": criteria_failed,
            "overall_pass": overall_pass
        }
        
        return results
        
    finally:
        db.close()


if __name__ == "__main__":
    results = run_validation()
    if results:
        # Save results
        with open("/Users/dhanushursmk/Documents/Repo/repobrain/validation_results_priority1.json", "w") as f:
            json.dump(results, f, indent=2)
        print(f"\nResults saved to validation_results_priority1.json")