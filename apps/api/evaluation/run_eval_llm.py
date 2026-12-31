import sys
import os
import json
import time
import subprocess
import argparse
import shutil
from pathlib import Path
import traceback

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["LLM_PROVIDER"] = "ollama"
os.environ["OLLAMA_BASE_URL"] = "http://localhost:11434"
os.environ["OLLAMA_MODEL"] = "gemma3:4b"

sys.path.insert(0, str(Path.cwd() / "apps" / "api"))

from app.db.session import engine, SessionLocal
from app.db.base import Base
from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.services.symbol_graph import build_symbol_graph
from app.parsers.python_parser import PythonParser
from app.parsers.javascript_parser import JavaScriptParser
from app.parsers.java_parser import JavaParser
try:
    from app.parsers.go_parser import GoParser
except ImportError:
    GoParser = None

def setup_orchestrator(mode):
    target = Path("apps/api/app/intelligence/repository_intelligence_orchestrator.py")
    source = Path(f"apps/api/app/intelligence/orchestrator_{mode}.py")
    shutil.copy(source, target)
    print(f"Swapped orchestrator to {mode} mode.")

def count_edge_resolution(db, repo_id, edge_type):
    total = db.query(DependencyEdge).filter_by(repository_id=repo_id, edge_type=edge_type).count()
    resolved = db.query(DependencyEdge).filter(
        DependencyEdge.repository_id == repo_id,
        DependencyEdge.edge_type == edge_type,
        DependencyEdge.status == "RESOLVED"
    ).count()
    return total, resolved

def index_repo_manually(db, repo_name, repo_dir):
    repo = Repository(
        id=repo_name,
        name=repo_name,
        full_name=repo_name,
        repo_url=f"https://github.com/{repo_name}",
        default_branch="main",
        status="completed",
    )
    db.add(repo)
    db.commit()
    db.refresh(repo)

    python_parser = PythonParser()
    js_parser = JavaScriptParser()
    java_parser = JavaParser()

    for root, _, files in os.walk(repo_dir):
        for file in files:
            full_path = Path(root) / file
            rel_path = full_path.relative_to(repo_dir)
            
            ext = full_path.suffix.lower()
            if ext == ".py":
                parser = python_parser
                lang = "python"
            elif ext in [".js", ".jsx", ".ts", ".tsx"]:
                parser = js_parser
                lang = "javascript"
            elif ext == ".java":
                parser = java_parser
                lang = "java"
            elif ext == ".go" and GoParser:
                parser = GoParser()
                lang = "go"
            else:
                continue

            try:
                content = full_path.read_text(encoding="utf-8")
            except Exception:
                continue

            file_record = File(
                repository_id=repo.id,
                path=str(rel_path),
                language=lang,
                file_kind="source",
                line_count=len(content.splitlines()),
                content=content,
            )
            db.add(file_record)
            db.commit()
            db.refresh(file_record)

            try:
                parse_result = parser.parse(full_path)
            except Exception as e:
                print(f"Parser error {full_path}: {e}")
                continue

            for sym in parse_result.get("symbols", []):
                symbol = Symbol(
                    repository_id=repo.id,
                    file_id=file_record.id,
                    name=sym.get("name", ""),
                    qualified_name=sym.get("qualified_name"),
                    symbol_type=sym.get("symbol_type", "unknown"),
                    signature=sym.get("signature"),
                    start_line=sym.get("start_line", 1),
                    end_line=sym.get("end_line", 1),
                )
                db.add(symbol)
            
            for dep in parse_result.get("dependencies", []):
                dep_edge = DependencyEdge(
                    repository_id=repo.id,
                    source_file_id=file_record.id,
                    target_file_id=file_record.id,
                    edge_type=dep.get("edge_type", "CALLS"),
                    source_ref=dep.get("source_ref"),
                    target_ref=dep.get("target_ref"),
                    target_qualified=dep.get("target_qualified"),
                    source_symbol=dep.get("source_symbol"),
                    target_symbol=dep.get("target_symbol"),
                    line_start=dep.get("line_start", 1),
                    source_line=dep.get("source_line", 1),
                    status=dep.get("status", "UNRESOLVED"),
                    basis=dep.get("basis"),
                )
                db.add(dep_edge)
            db.commit()

    build_symbol_graph(db, repo.id)
    return repo.id

def main(mode):
    setup_orchestrator(mode)
    
    # Needs to be imported AFTER setup_orchestrator changes the file
    from app.intelligence.repository_intelligence_orchestrator import RepositoryIntelligenceOrchestrator
    Base.metadata.create_all(bind=engine)

    repos_file = Path(__file__).resolve().with_name("PHASE_4J_UNSEEN_REPOSITORIES.json")
    with open(repos_file) as f:
        repos = json.load(f)
        
    results = {
        "mode": mode,
        "repositories": [],
        "queries": [],
        "metrics": {}
    }
    
    base_dir = Path("/tmp/repobrain_benchmark")
    base_dir.mkdir(parents=True, exist_ok=True)
    
    queries = [
        {"q": "Explain the architecture of this repository.", "cat": "Architecture"},
        {"q": "Where are the API routes defined?", "cat": "API/routes"},
        {"q": "What databases or ORMs are used?", "cat": "Database/ORM"},
        {"q": "How does the main execution flow work?", "cat": "Workflow/execution"},
        {"q": "Where is the payment service?", "cat": "Adversarial"},
    ]
    
    for repo in repos:

        print(f"\\n--- Benchmarking {repo['name']} [{mode}] ---")
        repo_dir = base_dir / repo['name']
        if not repo_dir.exists():
            subprocess.run(["git", "clone", "--depth", "1", repo["url"], str(repo_dir)], check=True)
            
        db = SessionLocal()
        try:
            t0 = time.time()
            repo_id = index_repo_manually(db, repo['name'], repo_dir)
            
            orchestrator = RepositoryIntelligenceOrchestrator(db)
            res = orchestrator.index_repository(repo['name'], repo_dir)
            t1 = time.time()
            indexing_time = t1 - t0
            
            files = db.query(File).filter_by(repository_id=repo['name']).count()
            symbols = db.query(Symbol).filter_by(repository_id=repo['name']).count()
            
            # Record actual GraphRAG evidence size instead of DB tables, which proves usage
            if orchestrator.symbol_graph:
                sg_nodes = len(orchestrator.symbol_graph.nodes)
                sg_edges = len(orchestrator.symbol_graph.edges)
            else:
                sg_nodes = 0
                sg_edges = 0
                
            repo_result = {
                "name": repo['name'],
                "indexing_time": indexing_time,
                "db_files": files,
                "db_symbols": symbols,
                "graph_nodes": sg_nodes,
                "graph_edges": sg_edges
            }
            results["repositories"].append(repo_result)
            print(f"Metrics: {repo_result}")
            
            for q in queries:
                print(f"  Q: {q['q']}")
                qt0 = time.time()
                
                try:
                    q_res = orchestrator.query(repo['name'], q['q'])
                    answer = q_res.answer if hasattr(q_res, 'answer') else getattr(q_res, 'content', 'UNKNOWN')
                    status = "SUCCESS"
                    
                    evidence_count = 0
                    if hasattr(q_res, 'evidence_set') and q_res.evidence_set:
                        evidence_count = q_res.evidence_set.total_evidence_count
                        
                    retrieval_method = "UNKNOWN"
                    if hasattr(q_res, 'retrieval_result') and q_res.retrieval_result:
                        retrieval_method = q_res.retrieval_result.retrieval_method
                        
                except Exception as e:
                    print(f"Error querying: {e}")
                    traceback.print_exc()
                    answer = str(e)
                    status = "ERROR"
                    evidence_count = 0
                    retrieval_method = "ERROR"
                    
                qt1 = time.time()
                
                results["queries"].append({
                    "repository": repo['name'],
                    "category": q['cat'],
                    "question": q['q'],
                    "answer": answer,
                    "evidence_count": evidence_count,
                    "retrieval_method": retrieval_method,
                    "status": status,
                    "latency": qt1 - qt0
                })
                
        finally:
            db.close()
            
        with open(f"PHASE_4J_OLLAMA_{mode.upper()}.json", "w") as f:
            json.dump(results, f, indent=2)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["baseline", "postfix"], required=True)
    args = parser.parse_args()
    main(args.mode)
