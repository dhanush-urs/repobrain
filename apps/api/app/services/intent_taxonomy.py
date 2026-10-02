"""
Canonical Intent Taxonomy for RepoBrain.

Provides a centralized, reusable intent classification system that normalizes
various intent string representations into a canonical enum.
"""
from enum import Enum
from typing import List


class Intent(str, Enum):
    REPOSITORY_OVERVIEW = "REPOSITORY_OVERVIEW"
    ARCHITECTURE = "ARCHITECTURE"
    DATABASE = "DATABASE"
    API = "API"
    FRAMEWORK = "FRAMEWORK"
    FLOW = "FLOW"
    DEPENDENCY = "DEPENDENCY"
    SYMBOL = "SYMBOL"
    IMPACT = "IMPACT"
    LOCATION = "LOCATION"
    CONFIG = "CONFIG"
    TESTING = "TESTING"
    DEPLOYMENT = "DEPLOYMENT"
    SECURITY = "SECURITY"
    SEMANTIC = "SEMANTIC"
    GENERAL = "GENERAL"
    TECHNOLOGY = "TECHNOLOGY"
    DOMAIN = "DOMAIN"
    CONFIGURATION = "CONFIGURATION"
    README = "README"


# Normalization mapping from existing intent strings to canonical taxonomy
INTENT_NORMALIZATION = {
    Intent.REPOSITORY_OVERVIEW: [
        "REPOSITORY_OVERVIEW",
        "repo_summary",
        "what does this repo do",
        "what is this project",
        "repository overview",
    ],
    Intent.ARCHITECTURE: [
        "ARCHITECTURE",
        "architecture",
        "structure",
        "components",
        "how does it work",
        "modules",
        "classes",
        "architecture pattern",
    ],
    Intent.DATABASE: [
        "DATABASE",
        "database",
        "db",
        "sql",
        "postgres",
        "mysql",
        "mongo",
        "redis",
        "schema",
        "tables",
        "jdbc",
    ],
    Intent.API: [
        "API",
        "api",
        "endpoints",
        "routes",
        "rest",
        "graphql",
        "http",
        "controller",
        "endpoint",
    ],
    Intent.FRAMEWORK: [
        "FRAMEWORK",
        "framework",
        "library",
        "react",
        "fastapi",
        "spring",
        "django",
        "express",
        "vue",
        "angular",
        "gui",
        "swing",
        "awt",
        "javafx",
        "tkinter",
        "qt",
        "gtk",
    ],
    Intent.FLOW: [
        "FLOW",
        "flow",
        "trace",
        "execution",
        "request flow",
        "data flow",
        "workflow",
        "call chain",
        "trace the flow",
        "execution flow",
        "how does this work",
        "what happens after",
        "what calls this",
        "trace login",
        "trace api",
        "show execution path",
        "trace the execution",
        "follow the flow",
        "call graph",
        "execution path",
        "flow from",
        "trace from",
    ],
    Intent.DEPENDENCY: [
        "DEPENDENCY",
        "dependency",
        "depend",
        "call",
        "who calls",
        "what calls",
        "impact",
        "caller",
        "callee",
    ],
    Intent.SYMBOL: [
        "SYMBOL",
        "symbol",
        "function",
        "class",
        "method",
        "where is",
        "implemented",
        "defined",
        "definition",
    ],
    Intent.IMPACT: [
        "what if",
        "change",
        "modify",
        "affect",
        "blast radius",
        "what breaks",
        "what depends on",
        "who depends on",
        "what calls",
        "blast",
        "dependency impact",
        "breaking change",
        "downstream",
        "upstream",
    ],
    Intent.LOCATION: [
        "LOCATION",
        "location",
        "where",
        "find",
        "path",
    ],
    Intent.CONFIG: [
        "CONFIG",
        "config",
        "configuration",
        "environment",
        "env",
        "settings",
    ],
    Intent.TESTING: [
        "TESTING",
        "test",
        "testing",
        "pytest",
        "jest",
        "unit test",
    ],
    Intent.DEPLOYMENT: [
        "DEPLOYMENT",
        "deploy",
        "deployment",
        "docker",
        "kubernetes",
        "k8s",
        "ci/cd",
    ],
    Intent.SECURITY: [
        "SECURITY",
        "security",
        "auth",
        "login",
        "jwt",
        "password",
        "token",
        "encryption",
        "cors",
    ],
    Intent.SEMANTIC: [
        "SEMANTIC",
        "explain",
        "what is",
        "how",
        "why",
        "describe",
        "understand",
        "explanation",
    ],
    Intent.GENERAL: [
        "GENERAL",
        "general",
        "unknown",
    ],
    Intent.TECHNOLOGY: [
        "TECHNOLOGY",
        "technology",
        "tech stack",
        "stack",
        "languages",
        "frameworks",
        "libraries",
        "what technologies",
        "what tech",
    ],
    Intent.DOMAIN: [
        "DOMAIN",
        "domain",
        "domains",
        "modules",
        "business domains",
        "what modules",
    ],
    Intent.CONFIGURATION: [
        "CONFIGURATION",
        "configuration",
        "config",
        "settings",
        "environment variables",
        "env vars",
        "docker",
        "kubernetes",
        "k8s",
        "deployment config",
    ],
    Intent.DEPENDENCY: [
        "DEPENDENCY",
        "dependency",
        "dependencies",
        "depends on",
        "what depends on",
        "who calls",
        "what calls",
        "impact",
        "imports",
        "packages",
        "libraries",
    ],
    Intent.README: [
        "README",
        "readme",
        "read me",
        "documentation",
        "docs",
    ],
}


# Reverse lookup for fast normalization
_INTENT_LOOKUP = {}
for canonical, variants in INTENT_NORMALIZATION.items():
    for variant in variants:
        _INTENT_LOOKUP[variant.lower().strip()] = canonical


def normalize_intent(raw_intent: str) -> Intent:
    """Normalize any intent string to canonical taxonomy."""
    if not raw_intent:
        return Intent.GENERAL
    normalized = raw_intent.lower().strip()
    return _INTENT_LOOKUP.get(normalized, Intent.GENERAL)


def normalize_intents(raw_intents: List[str]) -> List[Intent]:
    """Normalize a list of intent strings to canonical taxonomy."""
    return [normalize_intent(i) for i in raw_intents]


def is_structural_intent(intent: Intent) -> bool:
    """Check if intent requires structural evidence (API, FLOW, DEPENDENCY, etc.)."""
    return intent in {
        Intent.API,
        Intent.FLOW,
        Intent.DEPENDENCY,
        Intent.ARCHITECTURE,
        Intent.REPOSITORY_OVERVIEW,
        Intent.DATABASE,
        Intent.FRAMEWORK,
        Intent.IMPACT,
    }


def requires_api_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires API evidence."""
    return intent in {Intent.API, Intent.IMPACT}


def requires_flow_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires flow/call graph evidence."""
    return intent in {Intent.FLOW, Intent.IMPACT}


def requires_repo_metadata(intent: Intent) -> bool:
    """Check if intent specifically requires repository metadata."""
    return intent == Intent.REPOSITORY_OVERVIEW


def requires_symbol_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires symbol-level evidence."""
    return intent in {Intent.SYMBOL, Intent.LOCATION, Intent.DEPENDENCY, Intent.IMPACT}


def requires_technology_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires technology evidence."""
    return intent in {Intent.TECHNOLOGY, Intent.FRAMEWORK}


def requires_database_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires database evidence."""
    return intent in {Intent.DATABASE}


def requires_architecture_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires architecture evidence."""
    return intent in {Intent.ARCHITECTURE}


def requires_domain_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires domain evidence."""
    return intent in {Intent.DOMAIN}


def requires_dependency_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires dependency evidence."""
    return intent in {Intent.DEPENDENCY, Intent.IMPACT}


def requires_configuration_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires configuration evidence."""
    return intent in {Intent.CONFIGURATION, Intent.DEPLOYMENT}


def requires_readme_evidence(intent: Intent) -> bool:
    """Check if intent specifically requires README evidence."""
    return intent in {Intent.README}