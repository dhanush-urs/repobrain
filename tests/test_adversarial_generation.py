"""
Dynamic adversarial question generation from REAL repository entities.

Generates plausible but nonexistent questions based on actual symbols,
APIs, and database entities found in the repository.

Each generated question has a deterministic expected outcome: NOT_FOUND / UNKNOWN.
"""
from typing import List
from sqlalchemy.orm import Session
from sqlalchemy import or_

from app.db.models.symbol import Symbol
from app.db.models.file import File


def generate_repo_adversarial(repo_id: str, db: Session, limit: int = 20) -> List[str]:
    """
    Generate plausible but nonexistent questions from real repository entities.
    
    Args:
        repo_id: Repository ID
        db: Database session
        limit: Maximum number of questions to generate
        
    Returns:
        List of adversarial questions that should be refused
    """
    adversarial = []
    
    # 1. From real symbols - generate nonexistent variants
    symbols = db.query(Symbol.name).filter(
        Symbol.repository_id == repo_id,
        Symbol.symbol_type.in_(["function", "method", "class", "async_function"])
    ).limit(10).all()
    
    for (sym,) in symbols:
        # Generate variants that don't exist
        adversarial.extend([
            f"Where is {sym}Teleport() implemented?",
            f"Who calls {sym}TimeTravel()?",
            f"Explain {sym}QuantumAuth()",
            f"Where is {sym}FakeLogin()?",
            f"Show me {sym}WarpDrive()",
            f"What does {sym}FluxCapacitor() do?",
        ])
    
    # 2. From real API-like symbols - generate nonexistent endpoints
    api_symbols = db.query(Symbol.name).filter(
        Symbol.repository_id == repo_id,
        or_(
            Symbol.name.ilike("%route%"),
            Symbol.name.ilike("%mapping%"),
            Symbol.name.ilike("%endpoint%"),
            Symbol.name.ilike("%get%"),
            Symbol.name.ilike("%post%"),
            Symbol.name.ilike("%put%"),
            Symbol.name.ilike("%delete%"),
            Symbol.name.ilike("%patch%"),
        )
    ).limit(5).all()
    
    for (sym,) in api_symbols:
        clean_path = sym.strip('/')
        # Generate nonexistent endpoint variants
        adversarial.extend([
            f"What does POST /quantum-{clean_path} do?",
            f"Where is GET /{clean_path}/time-travel?",
            f"Which handler implements POST /{clean_path}/fake?",
            f"Show me the POST /{clean_path}/teleport endpoint.",
            f"Does POST /{clean_path}/unicorn exist?",
        ])
    
    # 3. From real database-like symbols (models, entities)
    table_symbols = db.query(Symbol.name).filter(
        Symbol.repository_id == repo_id,
        Symbol.name.ilike("%user%") | Symbol.name.ilike("%account%") | 
        Symbol.name.ilike("%data%") | Symbol.name.ilike("%model%") |
        Symbol.name.ilike("%entity%") | Symbol.name.ilike("%table%")
    ).limit(3).all()
    
    for (sym,) in table_symbols:
        adversarial.extend([
            f"Where is the dragons table related to {sym}?",
            f"Which code accesses the unicorns collection for {sym}?",
            f"Show me the time-travel records in {sym}.",
            f"Where is the quantum-entanglement field in {sym}?",
        ])
    
    # 4. From real config-like symbols
    config_symbols = db.query(Symbol.name).filter(
        Symbol.repository_id == repo_id,
        Symbol.name.ilike("%config%") | Symbol.name.ilike("%setting%") |
        Symbol.name.ilike("%env%") | Symbol.name.ilike("%secret%")
    ).limit(2).all()
    
    for (sym,) in config_symbols:
        adversarial.extend([
            f"Where is the warp-drive configuration in {sym}?",
            f"Show me the flux-capacitor settings in {sym}.",
        ])
    
    # 5. From file names - generate plausible but fake files
    files = db.query(File.path).filter(
        File.repository_id == repo_id,
        File.file_kind == 'source'
    ).limit(5).all()
    
    for (path,) in files:
        # Extract base name
        base = path.split('/')[-1].replace('.py', '').replace('.js', '').replace('.ts', '')
        if base:
            adversarial.extend([
                f"Where is {base}_quantum.py implemented?",
                f"Who calls {base}_time_travel()?",
            ])
    
    # Filter to unique, limit
    seen = set()
    unique = []
    for q in adversarial:
        if q not in seen:
            seen.add(q)
            unique.append(q)
        if len(unique) >= limit:
            break
    
    return unique


def generate_adversarial_from_entity(entity_type: str, entity_name: str) -> List[str]:
    """
    Generate adversarial questions from a specific entity.
    
    Args:
        entity_type: "symbol", "api", "table", "config", "file"
        entity_name: Name of the entity
        
    Returns:
        List of adversarial questions
    """
    adversarial = []
    
    if entity_type == "symbol":
        adversarial.extend([
            f"Where is {entity_name}Teleport() implemented?",
            f"Who calls {entity_name}TimeTravel()?",
            f"Explain {entity_name}QuantumAuth()",
        ])
    elif entity_type == "api":
        clean = entity_name.strip('/')
        adversarial.extend([
            f"What does POST /quantum-{clean} do?",
            f"Where is GET /{clean}/time-travel?",
        ])
    elif entity_type == "table":
        adversarial.extend([
            f"Where is the dragons table related to {entity_name}?",
            f"Which code accesses the unicorns collection for {entity_name}?",
        ])
    elif entity_type == "config":
        adversarial.extend([
            f"Where is the warp-drive configuration in {entity_name}?",
        ])
    elif entity_type == "file":
        base = entity_name.replace('.py', '').replace('.js', '').replace('.ts', '')
        if base:
            adversarial.extend([
                f"Where is {base}_quantum.py implemented?",
            ])
    
    return adversarial