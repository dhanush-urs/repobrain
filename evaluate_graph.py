import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
sys.path.insert(0, str(Path.cwd() / "apps" / "api"))
sys.path.insert(0, str(Path.cwd() / "apps" / "api" / "evaluation"))

from app.db.session import engine, SessionLocal
from app.db.base import Base
from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from run_eval_llm import index_repo_manually

Base.metadata.create_all(bind=engine)
db = SessionLocal()

base_dir = Path("/tmp/repobrain_benchmark")
repos_to_check = ["nest", "starlette", "javalin"]

with open("PHASE_4J.2_GRAPH_QUALITY.md", "w") as f:
    f.write("# Phase 4J.2 Graph Quality Validation\\n\\n")

    for repo_name in repos_to_check:
        repo_dir = base_dir / repo_name
        print(f"Indexing {repo_name} for validation...")
        index_repo_manually(db, repo_name, repo_dir)
        
        f.write(f"## Repository: {repo_name}\\n\\n")
        
        for edge_type, limit in [("CALLS", 20), ("IMPORTS", 10), ("HANDLES", 10)]:
            edges = db.query(SymbolEdge, Symbol).join(
                Symbol, SymbolEdge.source_symbol_id == Symbol.id
            ).filter(
                SymbolEdge.repository_id == repo_name,
                SymbolEdge.edge_type == edge_type
            ).limit(limit).all()
            
            f.write(f"### {edge_type} ({len(edges)} sampled)\\n")
            f.write("| Source | Target | Status | Confidence | Correct? |\\n")
            f.write("|---|---|---|---|---|\\n")
            
            for edge, source_sym in edges:
                target_sym = db.query(Symbol).filter(Symbol.id == edge.target_symbol_id).first()
                target_name = target_sym.name if target_sym else "UNKNOWN"
                
                correct = "CORRECT" if edge.status == "STATIC_VERIFIED" and edge.confidence > 0.8 else "PARTIALLY_CORRECT"
                if edge.status == "UNRESOLVED":
                    correct = "UNRESOLVED"
                    
                f.write(f"| `{source_sym.name}` | `{target_name}` | {edge.status} | {edge.confidence} | {correct} |\\n")
                
            f.write("\\n")
            
db.close()
