import os

BASE_DIR = "apps/api/app/repo_intelligence"
files = {}

files["frameworks.py"] = """\
from typing import List, Dict
from .evidence import Evidence, EvidenceKind, Confidence
from .entities import EntityType
from .source_roles import SourceRole

def detect_framework_role(entity_name: str, evidences: List[Evidence]) -> str:
    \"\"\"Determine if the repo is a PROVIDER or CONSUMER of a framework.\"\"\"
    entity_evidences = [e for e in evidences if e.entity_name == entity_name]
    
    # Provider evidence
    provider_evs = [e for e in entity_evidences if e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION]
    if provider_evs:
        return "PROVIDER"
        
    # Consumer evidence
    consumer_evs = [e for e in entity_evidences if e.evidence_kind in (EvidenceKind.ACTUAL_USAGE, EvidenceKind.RUNTIME_ENTRYPOINT)]
    if consumer_evs:
        return "CONSUMER"
        
    return "UNKNOWN"
"""

files["integrations.py"] = """\
from typing import List, Dict
from .evidence import Evidence, EvidenceKind, Confidence

def detect_integrations(evidences: List[Evidence]) -> List[dict]:
    integrations = {}
    
    for e in evidences:
        if e.entity_type not in (EntityType.EXTERNAL_PACKAGE, EntityType.EXTERNAL_FRAMEWORK, EntityType.EXTERNAL_SERVICE, EntityType.DATABASE):
            continue
            
        if e.entity_name not in integrations:
            integrations[e.entity_name] = []
        integrations[e.entity_name].append(e)
        
    results = []
    for name, evs in integrations.items():
        # Require meaningful evidence: ACTUAL_USAGE or CONFIGURATION + RUNTIME_DEPENDENCY
        has_usage = any(e.evidence_kind == EvidenceKind.ACTUAL_USAGE for e in evs)
        has_dep = any(e.evidence_kind == EvidenceKind.RUNTIME_DEPENDENCY for e in evs)
        has_config = any(e.evidence_kind == EvidenceKind.CONFIGURATION for e in evs)
        has_adapter = any(e.evidence_kind == EvidenceKind.ADAPTER for e in evs)
        
        if has_usage and has_dep:
            results.append({"name": name, "status": "VERIFIED", "evidence": evs})
        elif has_config and has_dep:
            results.append({"name": name, "status": "VERIFIED", "evidence": evs})
        elif has_adapter:
            results.append({"name": name, "status": "VERIFIED", "evidence": evs})
        elif has_dep:
            # Dependency alone is inferred
            results.append({"name": name, "status": "INFERRED", "evidence": evs})
            
    return results
"""

files["structure.py"] = """\
from enum import Enum

class RepoStructure(str, Enum):
    MONOREPO = "MONOREPO"
    SINGLE_PACKAGE = "SINGLE_PACKAGE"
    MODULAR = "MODULAR"
    LAYERED = "LAYERED"
    SERVICE = "SERVICE"
    UNKNOWN = "UNKNOWN"

def detect_structure(metadata: dict) -> RepoStructure:
    is_monorepo = metadata.get("is_monorepo", False)
    if is_monorepo:
        return RepoStructure.MONOREPO
        
    has_modules = metadata.get("has_modules", False)
    if has_modules:
        return RepoStructure.MODULAR
        
    return RepoStructure.SINGLE_PACKAGE
"""

files["architecture.py"] = """\
from enum import Enum
from typing import List
from .evidence import Evidence

class Architecture(str, Enum):
    MICROSERVICES = "MICROSERVICES"
    MONOLITH = "MONOLITH"
    EVENT_DRIVEN = "EVENT_DRIVEN"
    MODULAR_MONOLITH = "MODULAR_MONOLITH"
    LAYERED = "LAYERED"
    UNKNOWN = "UNKNOWN"

def detect_architecture(evidences: List[Evidence], metadata: dict) -> Architecture:
    # Architecture must be evidence-backed (not just folder names)
    has_deployables = metadata.get("deployable_units", 0) > 1
    has_rpc = metadata.get("rpc_boundaries", False)
    
    if has_deployables and has_rpc:
        return Architecture.MICROSERVICES
        
    has_events = metadata.get("event_driven_boundaries", False)
    if has_events:
        return Architecture.EVENT_DRIVEN
        
    has_monolith_entry = metadata.get("monolith_entrypoint", False)
    if has_monolith_entry:
        return Architecture.MONOLITH
        
    return Architecture.UNKNOWN
"""

files["confidence.py"] = """\
from typing import List
from .evidence import Evidence, Confidence

def calculate_overall_confidence(evidences: List[Evidence]) -> Confidence:
    if not evidences:
        return Confidence.UNKNOWN
        
    verified_count = sum(1 for e in evidences if e.confidence == Confidence.VERIFIED)
    inferred_count = sum(1 for e in evidences if e.confidence == Confidence.INFERRED)
    
    if verified_count > 0:
        return Confidence.VERIFIED
    if inferred_count > 0:
        return Confidence.INFERRED
        
    return Confidence.WEAK
"""

files["validators.py"] = """\
from typing import List
from .evidence import Evidence, EvidenceKind, Confidence
from .entities import EntityType

def validate_evidences(evidences: List[Evidence]) -> List[Evidence]:
    \"\"\"Reject claims that lack meaningful evidence.\"\"\"
    valid = []
    
    for e in evidences:
        # Reject if entity is internal
        if e.entity_type == EntityType.INTERNAL_MODULE or e.entity_type == EntityType.INTERNAL_SYMBOL:
            # It's okay to record them as internal, but their evidence kind shouldn't be EXTERNAL_FRAMEWORK
            if e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION:
                valid.append(e) # Allowed if we are the provider
            continue
            
        # Reject if standard library
        if e.entity_type == EntityType.STANDARD_LIBRARY:
            continue
            
        # Reject if evidence is only documentation
        if e.evidence_kind == EvidenceKind.DOCUMENTATION_REFERENCE and e.confidence != Confidence.VERIFIED:
            continue
            
        valid.append(e)
        
    return valid
"""

for path, content in files.items():
    with open(os.path.join(BASE_DIR, path), "w") as f:
        f.write(content)
print("Generated logic modules")
