from dataclasses import dataclass, field
from typing import Optional, List
from enum import Enum
from .source_roles import SourceRole
from .entities import EntityType

class EvidenceKind(str, Enum):
    FRAMEWORK_IMPLEMENTATION = "FRAMEWORK_IMPLEMENTATION"
    DIRECT_IMPORT = "DIRECT_IMPORT"
    ACTUAL_USAGE = "ACTUAL_USAGE"
    RUNTIME_DEPENDENCY = "RUNTIME_DEPENDENCY"
    OPTIONAL_DEPENDENCY = "OPTIONAL_DEPENDENCY"
    DEV_DEPENDENCY = "DEV_DEPENDENCY"
    TEST_DEPENDENCY = "TEST_DEPENDENCY"
    CONFIGURATION = "CONFIGURATION"
    ADAPTER = "ADAPTER"
    RUNTIME_ENTRYPOINT = "RUNTIME_ENTRYPOINT"
    BUILD_CONFIGURATION = "BUILD_CONFIGURATION"
    DOCUMENTATION_REFERENCE = "DOCUMENTATION_REFERENCE"
    TEST_USAGE = "TEST_USAGE"
    EXAMPLE_USAGE = "EXAMPLE_USAGE"
    TRANSITIVE_DEPENDENCY = "TRANSITIVE_DEPENDENCY"
    INTERNAL_SYMBOL = "INTERNAL_SYMBOL"
    STANDARD_LIBRARY_USAGE = "STANDARD_LIBRARY_USAGE"

class Confidence(str, Enum):
    VERIFIED = "VERIFIED"
    INFERRED = "INFERRED"
    WEAK = "WEAK"
    UNKNOWN = "UNKNOWN"

@dataclass
class Evidence:
    repository_id: str
    file_path: Optional[str]
    line_start: Optional[int]
    line_end: Optional[int]
    source_role: SourceRole
    language: Optional[str]
    entity_name: str
    entity_type: EntityType
    evidence_kind: EvidenceKind
    production_relevance: bool
    confidence: Confidence
    explanation: str

@dataclass
class ClassificationResult:
    repo_category: str
    repo_structure: str
    primary_purpose: str
    primary_framework: Optional[str]
    testing_frameworks: List[str]
    languages: List[str]
    integrations: List[dict]
    architecture: str
    evidence: List[Evidence] = field(default_factory=list)
    confidence: Confidence = Confidence.UNKNOWN
    warnings: List[str] = field(default_factory=list)
