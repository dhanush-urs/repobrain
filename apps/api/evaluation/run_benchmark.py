import sys
import os
import json
import time
import subprocess
from pathlib import Path
import traceback

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ENABLE_GEMINI"] = "true"
os.environ["LLM_PROVIDER"] = "gemini"

try:
    with open(".env") as f:
        for line in f:
            if line.startswith("GEMINI_API_KEY="):
                os.environ["GEMINI_API_KEY"] = line.strip().split("=")[1]
                break
except Exception:
    pass

sys.path.insert(0, str(Path.cwd() / "apps" / "api"))

from app.db.session import engine, SessionLocal
from app.db.base import Base
from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.services.symbol_graph import build_symbol_graph
from app.intelligence.repository_intelligence_orchestrator import RepositoryIntelligenceOrchestrator
from app.parsers.python_parser import PythonParser
from app.parsers.javascript_parser import JavaScriptParser
from app.parsers.java_parser import JavaParser

try:
    from app.parsers.go_parser import GoParser
except ImportError:
    GoParser = None

Base.metadata.create_all(bind=engine)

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

def main():
    repos_file = Path(__file__).resolve().with_name("PHASE_4J_UNSEEN_REPOSITORIES.json")
    with open(repos_file) as f:
        repos = json.load(f)
        
    results = {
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
        # Skip GO for now
        if repo['language'] == 'Go':
            continue

        print(f"\\n--- Benchmarking {repo['name']} ---")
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
            
            calls_tot, calls_res = count_edge_resolution(db, repo['name'], 'CALLS')
            imports_tot, imports_res = count_edge_resolution(db, repo['name'], 'IMPORTS')
            handles_tot, handles_res = count_edge_resolution(db, repo['name'], 'HANDLES')
            
            repo_result = {
                "name": repo['name'],
                "indexing_time": indexing_time,
                "files": files,
                "symbols": symbols,
                "edges": {
                    "CALLS": {"total": calls_tot, "resolved": calls_res},
                    "IMPORTS": {"total": imports_tot, "resolved": imports_res},
                    "HANDLES": {"total": handles_tot, "resolved": handles_res}
                }
            }
            results["repositories"].append(repo_result)
            print(f"Metrics: {repo_result}")
            
            for q in queries:
                qt0 = time.time()
                try:
                    q_res = orchestrator.query(repo['name'], q['q'])
                    answer = q_res.answer if hasattr(q_res, 'answer') else getattr(q_res, 'content', 'UNKNOWN')
                    status = "SUCCESS"
                except Exception as e:
                    answer = str(e)
                    status = "ERROR"
                    
                qt1 = time.time()
                
                results["queries"].append({
                    "repository": repo['name'],
                    "category": q['cat'],
                    "question": q['q'],
                    "answer": answer,
                    "status": status,
                    "latency": qt1 - qt0
                })
                
        finally:
            db.close()
            
        with open("PHASE_4J_EVALUATION_RESULTS.json", "w") as f:
            json.dump(results, f, indent=2)

if __name__ == "__main__":
    main()
