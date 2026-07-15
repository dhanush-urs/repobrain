#!/usr/bin/env python3
"""
Test script for the new RepoBrain intelligence pipeline.

Tests against PocketBase, Appwrite, and Gitea to validate:
- Technology detection (>99% accuracy target)
- API detection (>98% accuracy target)
- Architecture detection (>95% accuracy target)
- Business domain detection (>95% accuracy target)
- Rebuild prompt generation (>95% accuracy target)

Usage:
    python3 repobrain/scripts/test_intelligence_pipeline.py <repo_path>

Expected results for known repositories:
- PocketBase: Go, no React, backend framework
- Appwrite: Go + Dart/Flutter, backend framework
- Gitea: Go, git hosting platform
"""
import sys
import json
from pathlib import Path
from typing import Dict, Any

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.parsers.technology_detector import detect_technologies
from app.parsers.api_detector import detect_apis
from app.parsers.domain_detector import detect_domains
from app.parsers.system_type_detector import detect_system_type
from app.parsers.architecture_detector import detect_architecture
from app.parsers.rebuild_prompt_generator import generate_rebuild_prompt_for_repo


# Known ground truth for test repositories
GROUND_TRUTH = {
    "pocketbase": {
        "primary_language": "Go",
        "technologies": ["Go"],
        "system_type": "Backend Framework",
        "architecture": "Layered",
        "should_not_have": ["React", "Python", "Express"],
    },
    "appwrite": {
        "primary_language": "Go",
        "technologies": ["Go", "Dart", "Flutter"],
        "system_type": "BaaS",
        "architecture": "Microservices",
        "should_not_have": ["Express", "Python", "Laravel"],
    },
    "gitea": {
        "primary_language": "Go",
        "technologies": ["Go"],
        "system_type": "Git Hosting Platform",
        "architecture": "Layered",
        "should_not_have": ["React", "Python", "Express"],
    },
}


def test_technology_detection(repo_path: Path, repo_name: str) -> Dict[str, Any]:
    """Test technology detection against ground truth."""
    print(f"\n{'='*80}")
    print(f"TECHNOLOGY DETECTION TEST: {repo_name}")
    print(f"{'='*80}\n")
    
    truth = GROUND_TRUTH.get(repo_name.lower(), {})
    result = detect_technologies(repo_path)
    
    detected_lang = result.get("primary_language", "UNKNOWN")
    expected_lang = truth.get("primary_language", "UNKNOWN")
    
    detected_techs = [t["name"] for t in result.get("technologies", [])]
    expected_techs = truth.get("technologies", [])
    should_not_have = truth.get("should_not_have", [])
    
    # Validation
    lang_match = detected_lang == expected_lang
    tech_matches = all(tech in detected_techs for tech in expected_techs)
    no_false_positives = all(tech not in detected_techs for tech in should_not_have)
    
    print(f"Primary Language:")
    print(f"  Expected: {expected_lang}")
    print(f"  Detected: {detected_lang}")
    print(f"  Match: {'✅' if lang_match else '❌'}")
    
    print(f"\nTechnologies:")
    print(f"  Expected: {expected_techs}")
    print(f"  Detected: {detected_techs}")
    print(f"  Match: {'✅' if tech_matches else '❌'}")
    
    if should_not_have:
        print(f"\nShould NOT have:")
        print(f"  {should_not_have}")
        print(f"  False positives: {[t for t in should_not_have if t in detected_techs]}")
        print(f"  Clean: {'✅' if no_false_positives else '❌'}")
    
    print(f"\nConfidence: {result.get('confidence', 0.0)}")
    print(f"Evidence: {result.get('evidence', [])}")
    
    return {
        "language_match": lang_match,
        "technology_match": tech_matches,
        "no_false_positives": no_false_positives,
        "detected_language": detected_lang,
        "detected_technologies": detected_techs,
        "confidence": result.get("confidence", 0.0),
    }


def test_api_detection(repo_path: Path, repo_name: str) -> Dict[str, Any]:
    """Test API detection."""
    print(f"\n{'='*80}")
    print(f"API DETECTION TEST: {repo_name}")
    print(f"{'='*80}\n")
    
    result = detect_apis(repo_path)
    
    total_apis = result.get("total_endpoints", 0)
    frameworks = result.get("frameworks_detected", [])
    confidence = result.get("confidence", 0.0)
    
    print(f"Total APIs Detected: {total_apis}")
    print(f"Frameworks Detected: {frameworks}")
    print(f"Confidence: {confidence}")
    
    # Sample APIs
    endpoints = result.get("endpoints", [])
    if endpoints:
        print(f"\nSample Endpoints:")
        for i, endpoint in enumerate(endpoints[:5], 1):
            print(f"  {i}. {endpoint['method']} {endpoint['path']} ({endpoint['file']}:{endpoint['line']})")
    
    # Validation: Check for invalid paths
    invalid_paths = [e for e in endpoints if e["path"] in {"$", ".", "host", "$(SWAGGER)"}]
    
    print(f"\nValidation:")
    print(f"  Invalid paths: {len(invalid_paths)}")
    if invalid_paths:
        print(f"  ❌ FAILURE: Found invalid API paths")
    else:
        print(f"  ✅ SUCCESS: No invalid paths")
    
    return {
        "total_apis": total_apis,
        "frameworks_detected": frameworks,
        "confidence": confidence,
        "has_invalid_paths": len(invalid_paths) > 0,
    }


def test_domain_detection(repo_path: Path, repo_name: str) -> Dict[str, Any]:
    """Test business domain detection."""
    print(f"\n{'='*80}")
    print(f"DOMAIN DETECTION TEST: {repo_name}")
    print(f"{'='*80}\n")
    
    result = detect_domains(repo_path)
    
    primary_domain = result.get("primary_domain", "UNKNOWN")
    domains = [d["name"] for d in result.get("domains", [])]
    confidence = result.get("confidence", 0.0)
    
    print(f"Primary Domain: {primary_domain}")
    print(f"All Domains: {domains}")
    print(f"Confidence: {confidence}")
    
    # Validation: Check for invalid domains
    invalid_domains = [d for d in domains if d in {"Statement", "Sql", "Test_Table"}]
    
    print(f"\nValidation:")
    print(f"  Invalid domains: {len(invalid_domains)}")
    if invalid_domains:
        print(f"  ❌ FAILURE: Found invalid domain names")
    else:
        print(f"  ✅ SUCCESS: No invalid domain names")
    
    return {
        "primary_domain": primary_domain,
        "domains": domains,
        "confidence": confidence,
        "has_invalid_domains": len(invalid_domains) > 0,
    }


def test_system_type_detection(repo_path: Path, repo_name: str) -> Dict[str, Any]:
    """Test system type detection."""
    print(f"\n{'='*80}")
    print(f"SYSTEM TYPE DETECTION TEST: {repo_name}")
    print(f"{'='*80}\n")
    
    truth = GROUND_TRUTH.get(repo_name.lower(), {})
    result = detect_system_type(repo_path)
    
    detected_type = result.get("system_type", "UNKNOWN")
    expected_type = truth.get("system_type", "UNKNOWN")
    
    confidence = result.get("confidence", 0.0)
    evidence = result.get("evidence", [])
    
    print(f"Expected System Type: {expected_type}")
    print(f"Detected System Type: {detected_type}")
    print(f"Match: {'✅' if detected_type == expected_type else '❌'}")
    print(f"Confidence: {confidence}")
    print(f"Evidence: {evidence}")
    
    return {
        "match": detected_type == expected_type,
        "detected_type": detected_type,
        "expected_type": expected_type,
        "confidence": confidence,
    }


def test_architecture_detection(repo_path: Path, repo_name: str) -> Dict[str, Any]:
    """Test architecture detection."""
    print(f"\n{'='*80}")
    print(f"ARCHITECTURE DETECTION TEST: {repo_name}")
    print(f"{'='*80}\n")
    
    truth = GROUND_TRUTH.get(repo_name.lower(), {})
    result = detect_architecture(repo_path)
    
    detected_arch = result.get("primary_architecture", "UNKNOWN")
    expected_arch = truth.get("architecture", "UNKNOWN")
    
    confidence = result.get("confidence", 0.0)
    is_mixed = result.get("is_mixed", False)
    evidence = result.get("evidence", [])
    
    print(f"Expected Architecture: {expected_arch}")
    print(f"Detected Architecture: {detected_arch}")
    print(f"Match: {'✅' if detected_arch == expected_arch else '❌'}")
    print(f"Confidence: {confidence}")
    print(f"Is Mixed: {is_mixed}")
    print(f"Evidence: {evidence}")
    
    return {
        "match": detected_arch == expected_arch,
        "detected_architecture": detected_arch,
        "expected_architecture": expected_arch,
        "confidence": confidence,
        "is_mixed": is_mixed,
    }


def test_rebuild_prompt(repo_path: Path, repo_name: str) -> Dict[str, Any]:
    """Test rebuild prompt generation."""
    print(f"\n{'='*80}")
    print(f"REBUILD PROMPT TEST: {repo_name}")
    print(f"{'='*80}\n")
    
    result = generate_rebuild_prompt_for_repo(repo_path)
    
    prompt = result.get("rebuild_prompt", "")
    validation = result.get("validation", {})
    
    print(f"Rebuild Prompt:")
    print(f"{'-'*80}")
    print(prompt)
    print(f"{'-'*80}")
    
    print(f"\nValidation Status:")
    print(f"  Overall Valid: {'✅' if validation.get('is_valid') else '❌'}")
    print(f"  Overall Confidence: {validation.get('overall_confidence', 0.0)}")
    
    errors = validation.get("errors", [])
    if errors:
        print(f"\nValidation Errors:")
        for error in errors[:5]:
            print(f"  - {error}")
    
    return {
        "is_valid": validation.get("is_valid", False),
        "overall_confidence": validation.get("overall_confidence", 0.0),
        "error_count": len(errors),
    }


def generate_audit_report(repo_path: Path, repo_name: str) -> Dict[str, Any]:
    """Generate comprehensive audit report."""
    print(f"\n{'='*80}")
    print(f"COMPREHENSIVE AUDIT REPORT: {repo_name}")
    print(f"{'='*80}\n")
    
    # Run all tests
    tech_results = test_technology_detection(repo_path, repo_name)
    api_results = test_api_detection(repo_path, repo_name)
    domain_results = test_domain_detection(repo_path, repo_name)
    system_type_results = test_system_type_detection(repo_path, repo_name)
    arch_results = test_architecture_detection(repo_path, repo_name)
    prompt_results = test_rebuild_prompt(repo_path, repo_name)
    
    # Calculate overall accuracy
    tech_accuracy = (
        (1 if tech_results["language_match"] else 0) +
        (1 if tech_results["technology_match"] else 0) +
        (1 if tech_results["no_false_positives"] else 0)
    ) / 3
    
    api_accuracy = 1.0 if not api_results["has_invalid_paths"] else 0.0
    domain_accuracy = 1.0 if not domain_results["has_invalid_domains"] else 0.0
    system_type_accuracy = 1.0 if system_type_results["match"] else 0.0
    arch_accuracy = 1.0 if arch_results["match"] else 0.0
    prompt_accuracy = 1.0 if prompt_results["is_valid"] else 0.0
    
    overall_accuracy = (
        tech_accuracy * 0.3 +
        api_accuracy * 0.2 +
        domain_accuracy * 0.15 +
        system_type_accuracy * 0.15 +
        arch_accuracy * 0.1 +
        prompt_accuracy * 0.1
    )
    
    # Generate report
    report = {
        "repository": repo_name,
        "overall_accuracy": round(overall_accuracy * 100, 1),
        "technology_detection": {
            "accuracy": round(tech_accuracy * 100, 1),
            "target": ">99%",
            "status": "✅ PASS" if tech_accuracy >= 0.99 else "❌ FAIL",
            "details": tech_results,
        },
        "api_detection": {
            "accuracy": round(api_accuracy * 100, 1),
            "target": ">98%",
            "status": "✅ PASS" if api_accuracy >= 0.98 else "❌ FAIL",
            "details": api_results,
        },
        "domain_detection": {
            "accuracy": round(domain_accuracy * 100, 1),
            "target": ">95%",
            "status": "✅ PASS" if domain_accuracy >= 0.95 else "❌ FAIL",
            "details": domain_results,
        },
        "system_type_detection": {
            "accuracy": round(system_type_accuracy * 100, 1),
            "target": ">95%",
            "status": "✅ PASS" if system_type_accuracy >= 0.95 else "❌ FAIL",
            "details": system_type_results,
        },
        "architecture_detection": {
            "accuracy": round(arch_accuracy * 100, 1),
            "target": ">95%",
            "status": "✅ PASS" if arch_accuracy >= 0.95 else "❌ FAIL",
            "details": arch_results,
        },
        "rebuild_prompt": {
            "accuracy": round(prompt_accuracy * 100, 1),
            "target": ">95%",
            "status": "✅ PASS" if prompt_accuracy >= 0.95 else "❌ FAIL",
            "details": prompt_results,
        },
    }
    
    # Print summary
    print(f"\n{'='*80}")
    print(f"AUDIT SUMMARY: {repo_name}")
    print(f"{'='*80}\n")
    print(f"Overall Accuracy: {report['overall_accuracy']}%")
    print(f"\nBreakdown:")
    for category, data in report.items():
        if category == "repository":
            continue
        if isinstance(data, dict) and "accuracy" in data:
            print(f"  {category.replace('_', ' ').title()}: {data['accuracy']}% (target: {data['target']}) - {data['status']}")
    
    return report


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 repobrain/scripts/test_intelligence_pipeline.py <repo_path> [repo_name]")
        sys.exit(1)
    
    repo_path = Path(sys.argv[1])
    repo_name = sys.argv[2] if len(sys.argv) > 2 else repo_path.name
    
    if not repo_path.exists():
        print(f"Error: Repository path does not exist: {repo_path}")
        sys.exit(1)
    
    report = generate_audit_report(repo_path, repo_name)
    
    # Save report to JSON
    report_path = Path(__file__).parent / f"audit_report_{repo_name}.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)
    
    print(f"\nAudit report saved to: {report_path}")
