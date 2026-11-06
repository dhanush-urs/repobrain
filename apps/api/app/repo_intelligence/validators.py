from typing import List
from .evidence import Evidence, EvidenceKind, Confidence
from .entities import EntityType

def validate_evidences(evidences: List[Evidence]) -> List[Evidence]:
    """Reject claims that lack meaningful evidence."""
    valid = []
    
    for e in evidences:
        # Reject if entity is internal
        if e.entity_type == EntityType.INTERNAL_MODULE or e.entity_type == EntityType.INTERNAL_SYMBOL:
            # It's okay to record them as internal, but their evidence kind shouldn't be EXTERNAL_FRAMEWORK
            if e.evidence_kind in (EvidenceKind.FRAMEWORK_IMPLEMENTATION, EvidenceKind.RUNTIME_ENTRYPOINT):
                valid.append(e) # Allowed if we are the provider or runtime entrypoint
            continue
            
        # Reject if standard library
        if e.entity_type == EntityType.STANDARD_LIBRARY:
            continue
            
        # Reject if evidence is only documentation
        if e.evidence_kind == EvidenceKind.DOCUMENTATION_REFERENCE and e.confidence != Confidence.VERIFIED:
            continue
            
        valid.append(e)
        
    return valid
