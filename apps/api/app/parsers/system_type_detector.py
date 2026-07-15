"""
system_type_detector.py — System type detection from evidence.

Determines system type from:
- folder structure
- routing
- database
- services
- framework
- frontend presence

Possible outputs:
- Git Hosting Platform
- Backend Framework
- Developer Platform
- BaaS
- Workflow Automation
- CMS
- ERP
- CRM
- Database Platform
- AI Platform
- Developer Tool

Never defaults to generic "Full Stack Application."
"""
from __future__ import annotations

import re
from pathlib import Path
from collections import Counter
from typing import NamedTuple

from app.parsers.noise_filter import scan_repository

logger = __import__("logging").getLogger(__name__)


class SystemType(NamedTuple):
    """A detected system type with confidence."""
    name: str
    confidence: float
    evidence: list[str]


# System type signatures
_GIT_HOSTING_SIGNALS = {
    "folder": {
        "git", "repository", "repo", "commit", "branch", "pull", "push",
        "clone", "fork", "merge", "diff", "patch", "webhook",
    },
    "file": {
        "git", "commit", "branch", "repository", "webhook",
    },
}


_BACKEND_FRAMEWORK_SIGNALS = {
    "folder": {
        "api", "controller", "service", "model", "middleware", "route",
        "handler", "endpoint", "rest", "graphql",
    },
    "file": {
        "controller", "service", "model", "route", "handler",
    },
}


_DEVELOPER_PLATFORM_SIGNALS = {
    "folder": {
        "developer", "user", "team", "organization", "project", "workspace",
        "integration", "plugin", "extension", "api", "sdk",
    },
    "file": {
        "developer", "integration", "plugin", "extension", "sdk",
    },
}


_BAAS_SIGNALS = {
    "folder": {
        "storage", "database", "auth", "function", "hosting", "realtime",
        "analytics", "push", "notification",
    },
    "file": {
        "storage", "database", "auth", "function", "hosting",
    },
}


_WORKFLOW_AUTOMATION_SIGNALS = {
    "folder": {
        "workflow", "pipeline", "job", "task", "trigger", "action",
        "automation", "process", "step", "stage",
    },
    "file": {
        "workflow", "pipeline", "job", "task", "trigger", "action",
    },
}


_CMS_SIGNALS = {
    "folder": {
        "content", "page", "post", "article", "media", "category",
        "tag", "comment", "editor", "admin",
    },
    "file": {
        "content", "page", "post", "article", "media",
    },
}


_ERP_SIGNALS = {
    "folder": {
        "inventory", "order", "invoice", "accounting", "finance",
        "hr", "payroll", "manufacturing", "supply", "chain",
    },
    "file": {
        "inventory", "order", "invoice", "accounting", "finance",
    },
}


_CRM_SIGNALS = {
    "folder": {
        "customer", "lead", "deal", "contact", "opportunity",
        "sales", "marketing", "campaign",
    },
    "file": {
        "customer", "lead", "deal", "contact", "opportunity",
    },
}


_DATABASE_PLATFORM_SIGNALS = {
    "folder": {
        "database", "db", "query", "sql", "schema", "migration",
        "cluster", "shard", "replica",
    },
    "file": {
        "database", "query", "sql", "schema", "migration",
    },
}


_AI_PLATFORM_SIGNALS = {
    "folder": {
        "ai", "ml", "model", "training", "inference", "embedding",
        "vector", "llm", "neural", "deep",
    },
    "file": {
        "ai", "ml", "model", "training", "inference", "embedding",
    },
}


_DEVELOPER_TOOL_SIGNALS = {
    "folder": {
        "cli", "tool", "command", "parser", "generator", "linter",
        "formatter", "builder", "compiler",
    },
    "file": {
        "cli", "tool", "command", "parser", "generator",
    },
}


_SYSTEM_TYPE_SIGNALS = {
    "Git Hosting Platform": _GIT_HOSTING_SIGNALS,
    "Backend Framework": _BACKEND_FRAMEWORK_SIGNALS,
    "Developer Platform": _DEVELOPER_PLATFORM_SIGNALS,
    "BaaS": _BAAS_SIGNALS,
    "Workflow Automation": _WORKFLOW_AUTOMATION_SIGNALS,
    "CMS": _CMS_SIGNALS,
    "ERP": _ERP_SIGNALS,
    "CRM": _CRM_SIGNALS,
    "Database Platform": _DATABASE_PLATFORM_SIGNALS,
    "AI Platform": _AI_PLATFORM_SIGNALS,
    "Developer Tool": _DEVELOPER_TOOL_SIGNALS,
}


def _scan_repository(repo_root: Path) -> tuple[list[Path], list[Path]]:
    """Scan repository for directories and files."""
    return scan_repository(repo_root, max_depth=6, include_dirs=True, include_files=True)


def _extract_signals(
    dirs: list[Path],
    files: list[Path],
    signals: dict
) -> dict[str, int]:
    """Extract signals for a specific system type."""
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


def _detect_system_type_from_structure(
    dirs: list[Path],
    files: list[Path]
) -> list[SystemType]:
    """Detect system type from folder and file structure."""
    system_scores = Counter()
    system_evidence = {}
    
    for system_type, signals in _SYSTEM_TYPE_SIGNALS.items():
        signal_counts = _extract_signals(dirs, files, signals)
        total_signals = sum(signal_counts.values())
        
        if total_signals > 0:
            system_scores[system_type] = total_signals
            system_evidence[system_type] = [
                f"{kind} signals: {count}"
                for kind, count in signal_counts.items()
            ]
    
    # Normalize scores
    total_score = sum(system_scores.values()) if system_scores else 0
    
    system_types = []
    for system_type, score in system_scores.most_common():
        if total_score > 0:
            confidence = min(score / total_score * 1.5, 1.0)
        else:
            confidence = 0.0
        
        # Only include with meaningful confidence
        if confidence >= 0.3:
            system_types.append(SystemType(
                name=system_type,
                confidence=round(confidence, 2),
                evidence=system_evidence.get(system_type, []),
            ))
    
    return system_types


def detect_system_type(repo_root: Path) -> dict:
    """
    Detect system type from folder structure and file evidence.
    
    Returns:
        {
            "system_type": str | None,
            "confidence": float,
            "evidence": list[str],
            "alternative_types": list[dict],
        }
    """
    dirs, files = _scan_repository(repo_root)
    
    system_types = _detect_system_type_from_structure(dirs, files)
    
    primary_type = None
    overall_confidence = 0.0
    evidence = []
    alternatives = []
    
    if system_types:
        primary_type = system_types[0].name
        overall_confidence = system_types[0].confidence
        evidence = system_types[0].evidence
        
        alternatives = [
            {
                "name": st.name,
                "confidence": st.confidence,
                "evidence": st.evidence,
            }
            for st in system_types[1:]
        ]
    
    return {
        "system_type": primary_type,
        "confidence": overall_confidence,
        "evidence": evidence,
        "alternative_types": alternatives,
    }
