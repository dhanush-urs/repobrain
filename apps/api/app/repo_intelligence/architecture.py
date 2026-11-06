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
        
    if metadata.get("is_layered", False):
        return Architecture.LAYERED

    has_monolith_entry = metadata.get("monolith_entrypoint", False)
    if has_monolith_entry:
        return Architecture.MONOLITH
        
    return Architecture.UNKNOWN
