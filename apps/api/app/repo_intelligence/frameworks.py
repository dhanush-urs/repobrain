from typing import List, Dict
from .evidence import Evidence, EvidenceKind, Confidence
from .entities import EntityType
from .source_roles import SourceRole

def detect_framework_role(entity_name: str, evidences: List[Evidence]) -> str:
    """Determine if the repo is a PROVIDER or CONSUMER of a framework."""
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
