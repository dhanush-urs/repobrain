import sys
import os
import json
import time
import requests
import asyncio
from sqlalchemy import create_engine, select, func, text
from sqlalchemy.orm import sessionmaker

from app.db.session import engine, SessionLocal

db = SessionLocal()

BASE_URL = "http://localhost:8000/api/v1"

def get_repo_id():
    from app.db.models.repository import Repository
    repo = db.query(Repository).filter(Repository.name == "airline_reservation").first()
    return repo.id if repo else None

def group_a_and_b(repo_id):
    print("\n--- GROUP A: INGESTION & GROUP B: EMBEDDINGS ---")
    from app.db.models.file import File
    from app.db.models.embedding_chunk import EmbeddingChunk
    from app.db.models.symbol import Symbol
    from app.db.models.dependency_edge import DependencyEdge

    # Total files
    total_files = db.query(func.count(File.id)).filter(File.repository_id == repo_id).scalar()
    
    # Parse status breakdown
    statuses = db.execute(
        select(File.parse_status, func.count(File.id))
        .where(File.repository_id == repo_id)
        .group_by(File.parse_status)
    ).all()
    
    # Chunks and Embeddings
    total_chunks = db.query(func.count(EmbeddingChunk.id)).filter(EmbeddingChunk.repository_id == repo_id).scalar()
    
    # Check if vectors actually exist and are non-null
    vectors_count = db.execute(
        select(func.count(EmbeddingChunk.id))
        .where(EmbeddingChunk.repository_id == repo_id, EmbeddingChunk.embedding_vector.isnot(None))
    ).scalar()
    
    # Symbols
    total_symbols = db.query(func.count(Symbol.id)).filter(Symbol.repository_id == repo_id).scalar()
    
    # Edges
    total_edges = db.query(func.count(DependencyEdge.id)).filter(DependencyEdge.repository_id == repo_id).scalar()

    print(f"Total Files: {total_files}")
    for status, count in statuses:
        print(f" - {status}: {count}")
    print(f"Total Chunks: {total_chunks}")
    print(f"Chunks with vectors: {vectors_count}")
    print(f"Total Symbols: {total_symbols}")
    print(f"Total Graph Edges: {total_edges}")
    
    # Embedding config (hardcoded for now as it's known)
    print(f"Embedding Model: sentence-transformers/all-MiniLM-L6-v2")
    print(f"Embedding Dimension: 384")

def group_c_code_search(repo_id):
    print("\n--- GROUP C: CODE SEARCH ---")
    queries = [
        "awt", "java.awt", "javax.swing", "JFrame", "JButton",
        "mysql", "JDBC", "Login", "Connect", "BookFlight"
    ]
    for q in queries:
        resp = requests.post(f"{BASE_URL}/repos/{repo_id}/search", json={"query": q, "top_k": 20})
        if resp.status_code == 200:
            data = resp.json()
            items = data.get("items", [])
            print(f"Query: '{q}' -> Results: {len(items)}")
            if items:
                # Group by file path
                files = set(i.get('file_path') for i in items if i.get('file_path'))
                print(f"  Files: {list(files)[:5]}")
        else:
            print(f"Query '{q}' failed with {resp.status_code}: {resp.text}")

def group_d_semantic(repo_id):
    print("\n--- GROUP D: SEMANTIC SEARCH ---")
    queries = [
        "Where is the database connection created?",
        "Where is login implemented?",
        "Where are flights booked?",
        "What GUI framework does this project use?",
        "How does this project connect to MySQL?",
        "What happens when a user books a flight?"
    ]
    for q in queries:
        resp = requests.post(f"{BASE_URL}/repos/{repo_id}/ask", json={"question": q})
        if resp.status_code == 200:
            data = resp.json()
            print(f"Query: '{q}'")
            print(f"  Answer: {data.get('answer')[:100]}...")
            print(f"  Confidence: {data.get('confidence')}")
            print(f"  Mode: {data.get('mode')}")
            ev = data.get("evidence", [])
            print(f"  Evidence count: {len(ev)}")
            files = set(e.get("file") for e in ev)
            print(f"  Files: {files}")
            claims = data.get("claims", [])
            print(f"  Claims count: {len(claims)}")
            for idx, c in enumerate(claims):
                print(f"    Claim {idx+1}: {c.get('text')} (Verified: {c.get('verified')})")
        else:
            print(f"Query '{q}' failed with {resp.status_code}")

def group_e_f_api_followup(repo_id):
    print("\n--- GROUP E & F: API ANALYSIS & FOLLOW-UPS ---")
    history = []
    queries = [
        "How many HTTP APIs are in this project?",
        "Can you manually verify that?",
        "Show me the evidence.",
        "Which files did you inspect?",
        "Are you certain?"
    ]
    for q in queries:
        resp = requests.post(f"{BASE_URL}/repos/{repo_id}/ask", json={"question": q, "history": history})
        if resp.status_code == 200:
            data = resp.json()
            print(f"\nUSER: {q}")
            print(f"ASSISTANT (Mode: {data.get('mode')}): {data.get('answer')}")
            print(f"Evidence count: {len(data.get('evidence', []))}")
            history.append({"role": "user", "content": q})
            history.append({"role": "assistant", "content": data.get("answer")})
        else:
            print(f"\nUSER: {q} -> FAILED with {resp.status_code}")

def group_g_graph(repo_id):
    print("\n--- GROUP G: GRAPH DIRECTIONALITY ---")
    from app.db.models.dependency_edge import DependencyEdge
    from app.db.models.file import File
    from sqlalchemy.orm import aliased
    
    TargetFile = aliased(File)
    
    # Get specific edges for Connect, Login, BookFlight
    edges = db.execute(
        select(DependencyEdge.edge_type, File.path.label("source_path"), DependencyEdge.source_ref, TargetFile.path.label("target_path"), DependencyEdge.target_ref)
        .outerjoin(File, DependencyEdge.source_file_id == File.id)
        .outerjoin(TargetFile, DependencyEdge.target_file_id == TargetFile.id)
        .where(
            DependencyEdge.repository_id == repo_id,
            (File.path.ilike("%Login.java%") | File.path.ilike("%Connect.java%") | File.path.ilike("%BookFlight.java%"))
        )
    ).all()
    
    print(f"Found {len(edges)} related edges.")
    for edge_type, source_path, s_ref, target_path, t_ref in edges:
        print(f"[{edge_type}] {source_path} ({s_ref}) -> {target_path} ({t_ref})")

def group_j_error_recovery(repo_id):
    print("\n--- GROUP J: ERROR RECOVERY ---")
    tests = [
        {"desc": "Empty query", "payload": {"question": ""}},
        {"desc": "Repeated", "payload": {"question": "mysql mysql mysql mysql mysql"}},
        {"desc": "Gibberish", "payload": {"question": "asdfjkl;qweionm"}}
    ]
    for t in tests:
        resp = requests.post(f"{BASE_URL}/repos/{repo_id}/ask", json=t["payload"])
        if resp.status_code == 200:
            data = resp.json()
            print(f"{t['desc']} -> Mode: {data.get('mode')}")
        else:
            print(f"{t['desc']} -> Status: {resp.status_code}")
            
if __name__ == "__main__":
    repo_id = get_repo_id()
    if not repo_id:
        print("Repository 'airline_reservation' not found!")
        sys.exit(1)
        
    print(f"Using Repository ID: {repo_id}")
    group_a_and_b(repo_id)
    group_c_code_search(repo_id)
    group_d_semantic(repo_id)
    group_e_f_api_followup(repo_id)
    group_g_graph(repo_id)
    group_j_error_recovery(repo_id)
