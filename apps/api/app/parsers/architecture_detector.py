"""
architecture_detector.py — Architecture detection with confidence.

Infer architecture using evidence:
- Layered
- Hexagonal
- Clean
- DDD
- Microservices
- Modular Monolith
- Event Driven
- CQRS
- Serverless
- Hybrid

Supports mixed architectures. Returns confidence.
"""
from __future__ import annotations

import re
from pathlib import Path
from collections import Counter
from typing import NamedTuple

from app.parsers.noise_filter import scan_repository

logger = __import__("logging").getLogger(__name__)


class Architecture(NamedTuple):
    """A detected architecture pattern with confidence."""
    name: str
    confidence: float
    evidence: list[str]


# Architecture signatures
_LAYERED_SIGNALS = {
    "folder": {
        "controller", "service", "repository", "model", "dao",
        "layer", "tier", "view", "dto", "entity",
    },
    "file": {
        "controller", "service", "repository", "model", "dao",
    },
}


_HEXAGONAL_SIGNALS = {
    "folder": {
        "port", "adapter", "domain", "infrastructure", "application",
        "primary", "secondary", "driving", "driven",
    },
    "file": {
        "port", "adapter", "domain", "infrastructure",
    },
}


_CLEAN_ARCHITECTURE_SIGNALS = {
    "folder": {
        "entity", "usecase", "interface", "adapter", "framework",
        "domain", "application", "infrastructure", "presentation",
    },
    "file": {
        "entity", "usecase", "interface", "adapter",
    },
}


_DDD_SIGNALS = {
    "folder": {
        "domain", "boundedcontext", "context", "aggregate", "valueobject",
        "repository", "service", "application", "infrastructure",
    },
    "file": {
        "domain", "aggregate", "valueobject", "repository",
    },
}


_MICROSERVICES_SIGNALS = {
    "folder": {
        "service", "microservice", "api", "gateway", "discovery",
        "config", "registry", "circuit", "breaker", "resilience",
    },
    "file": {
        "service", "gateway", "discovery", "registry",
    },
}


_MODULAR_MONOLITH_SIGNALS = {
    "folder": {
        "module", "feature", "component", "bounded", "context",
        "domain", "subsystem",
    },
    "file": {
        "module", "feature", "component",
    },
}


_EVENT_DRIVEN_SIGNALS = {
    "folder": {
        "event", "message", "queue", "topic", "subscription",
        "publisher", "subscriber", "consumer", "producer",
        "kafka", "rabbitmq", "sqs", "pubsub",
    },
    "file": {
        "event", "message", "queue", "topic", "publisher",
    },
}


_CQRS_SIGNALS = {
    "folder": {
        "command", "query", "read", "write", "projection",
        "eventstore", "snapshot",
    },
    "file": {
        "command", "query", "read", "write", "projection",
    },
}


_SERVERLESS_SIGNALS = {
    "folder": {
        "function", "lambda", "handler", "trigger", "serverless",
        "cloudformation", "terraform", "sam",
    },
    "file": {
        "function", "lambda", "handler", "trigger",
    },
}


_HYBRID_SIGNALS = {
    "folder": {
        "monolith", "microservice", "service", "module", "component",
    },
    "file": {
        "monolith", "microservice", "service",
    },
}


_ARCHITECTURE_SIGNALS = {
    "Layered": _LAYERED_SIGNALS,
    "Hexagonal": _HEXAGONAL_SIGNALS,
    "Clean Architecture": _CLEAN_ARCHITECTURE_SIGNALS,
    "DDD": _DDD_SIGNALS,
    "Microservices": _MICROSERVICES_SIGNALS,
    "Modular Monolith": _MODULAR_MONOLITH_SIGNALS,
    "Event Driven": _EVENT_DRIVEN_SIGNALS,
    "CQRS": _CQRS_SIGNALS,
    "Serverless": _SERVERLESS_SIGNALS,
    "Hybrid": _HYBRID_SIGNALS,
}


def _scan_repository(repo_root: Path) -> tuple[list[Path], list[Path]]:
    """Scan repository for directories and files."""
    return scan_repository(repo_root, max_depth=6, include_dirs=True, include_files=True)


def _extract_signals(
    dirs: list[Path],
    files: list[Path],
    signals: dict
) -> dict[str, int]:
    """Extract signals for a specific architecture pattern."""
    folder_keywords = signals.get("folder", set())
    file_keywords = signals.get("file", set())
    
    signal_counts = Counter()
    
    # Check folder names
    for dir_path in dirs:
        dir_name = dir_path.name.lower()
        for keyword in folder_keywords:
            if keyword in dir_name:
                signal_counts["folder"] += 1
                break
    
    # Check file names
    for file_path in files:
        file_name = file_path.name.lower()
        for keyword in file_keywords:
            if keyword in file_name:
                signal_counts["file"] += 1
                break
    
    return dict(signal_counts)


def _detect_architectures_from_structure(
    dirs: list[Path],
    files: list[Path]
) -> list[Architecture]:
    """Detect architecture patterns from folder and file structure."""
    arch_scores = Counter()
    arch_evidence = {}
    
    for arch_type, signals in _ARCHITECTURE_SIGNALS.items():
        signal_counts = _extract_signals(dirs, files, signals)
        total_signals = sum(signal_counts.values())
        
        if total_signals > 0:
            arch_scores[arch_type] = total_signals
            arch_evidence[arch_type] = [
                f"{kind} signals: {count}"
                for kind, count in signal_counts.items()
            ]
    
    # Normalize scores
    total_score = sum(arch_scores.values()) if arch_scores else 0
    
    architectures = []
    for arch_type, score in arch_scores.most_common():
        if total_score > 0:
            confidence = min(score / total_score * 1.5, 1.0)
        else:
            confidence = 0.0
        
        # Only include with meaningful confidence
        if confidence >= 0.25:
            architectures.append(Architecture(
                name=arch_type,
                confidence=round(confidence, 2),
                evidence=arch_evidence.get(arch_type, []),
            ))
    
    return architectures


def detect_architecture(repo_root: Path) -> dict:
    """
    Detect architecture patterns from folder structure and file evidence.
    
    Returns:
        {
            "primary_architecture": str | None,
            "confidence": float,
            "evidence": list[str],
            "alternative_architectures": list[dict],
            "is_mixed": bool,
        }
    """
    dirs, files = _scan_repository(repo_root)
    
    architectures = _detect_architectures_from_structure(dirs, files)
    
    primary_arch = None
    overall_confidence = 0.0
    evidence = []
    alternatives = []
    is_mixed = False
    
    if architectures:
        primary_arch = architectures[0].name
        overall_confidence = architectures[0].confidence
        evidence = architectures[0].evidence
        
        # Check if mixed architecture (multiple with significant confidence)
        significant_archs = [a for a in architectures if a.confidence >= 0.5]
        is_mixed = len(significant_archs) > 1
        
        alternatives = [
            {
                "name": a.name,
                "confidence": a.confidence,
                "evidence": a.evidence,
            }
            for a in architectures[1:]
        ]
    
    return {
        "primary_architecture": primary_arch,
        "confidence": overall_confidence,
        "evidence": evidence,
        "alternative_architectures": alternatives,
        "is_mixed": is_mixed,
    }
