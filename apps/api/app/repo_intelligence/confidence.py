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
