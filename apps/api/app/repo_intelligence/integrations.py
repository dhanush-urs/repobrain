from typing import List, Dict
from .evidence import Evidence, EvidenceKind, Confidence
from .entities import EntityType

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
