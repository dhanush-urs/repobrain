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
