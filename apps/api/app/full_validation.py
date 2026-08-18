"""
REPOBRAIN — FINAL FUNCTIONAL VALIDATION
Tests Q1–Q15, Code Search, Graph, Follow-up conversation, and Re-ingestion.
Outputs raw results for use in POST_REPAIR_VALIDATION.md.
"""
import json
import time
import requests
import sys

BASE = "http://localhost:8000/api/v1"
REPO_ID = "3887cef1-29a8-4bc5-875f-2e078d15ef25"

SEP = "\n" + "="*60 + "\n"
THIN = "\n" + "-"*40 + "\n"

def ask(question, session_id=None):
    """Call the ask_repo endpoint."""
    payload = {"question": question}
    if session_id:
        payload["session_id"] = session_id
    r = requests.post(f"{BASE}/repos/{REPO_ID}/ask", json=payload, timeout=90)
    return r.status_code, r.json() if r.status_code < 300 else {"error": r.text}

def search(q):
    """Code search."""
    r = requests.get(f"{BASE}/repos/{REPO_ID}/search", params={"q": q, "limit": 20}, timeout=30)
    return r.status_code, r.json() if r.status_code < 300 else {"error": r.text}

def graph(query):
    """Graph query."""
    r = requests.get(f"{BASE}/repos/{REPO_ID}/graph", params={"query": query, "limit": 30}, timeout=30)
    return r.status_code, r.json() if r.status_code < 300 else {"error": r.text}

def print_ask(label, q, status, resp, expected_keywords=None):
    print(f"\n### {label}")
    print(f"QUESTION: {q}")
    print(f"STATUS:   {status}")
    if isinstance(resp, dict) and "error" not in resp:
        mode = resp.get("mode") or resp.get("answer_mode", "?")
        answer = resp.get("answer", "")
        evidence = resp.get("evidence", [])
        confidence = resp.get("confidence", "?")
        claims = resp.get("claims", [])
        print(f"MODE:       {mode}")
        print(f"CONFIDENCE: {confidence}")
        print(f"ANSWER:     {answer[:500]}")
        print(f"EVIDENCE COUNT: {len(evidence)}")
        print(f"EVIDENCE FILES: {[e.get('file_path','?') for e in evidence]}")
        print(f"CLAIMS: {[c.get('claim','') for c in claims]}")
        if expected_keywords:
            found = [k for k in expected_keywords if k.lower() in (answer or "").lower()]
            missing = [k for k in expected_keywords if k.lower() not in (answer or "").lower()]
            print(f"EXPECTED KEYWORDS FOUND:   {found}")
            print(f"EXPECTED KEYWORDS MISSING: {missing}")
    else:
        print(f"RESPONSE: {json.dumps(resp)[:400]}")

# ─────────────────────────────────────────────────────
print(SEP + "SECTION 1: SINGLE-TURN QUESTIONS (Q1–Q10)" + SEP)

questions = [
    ("Q1",  "What database does this project use?",           ["mysql", "MySQL"]),
    ("Q2",  "Where is the database connection created?",      ["Connect", "Connect.java"]),
    ("Q3",  "What GUI framework does this project use?",      ["Swing", "javax.swing"]),
    ("Q4",  "Where is login implemented?",                    ["Login", "Login.java"]),
    ("Q5",  "Where is flight booking implemented?",           ["BookFlight", "BookFlight.java"]),
    ("Q6",  "How many HTTP APIs are present in this project?",["0", "no", "none", "No HTTP"]),
    ("Q7",  "Show the evidence for the API count.",           ["evidence", "file", "inspect"]),
    ("Q8",  "Can you manually verify that?",                  []),
    ("Q9",  "Which files did you inspect?",                   ["Login", "Connect", "BookFlight"]),
    ("Q10", "What happens when a user books a flight?",       ["reservation", "PNR", "insert", "BookFlight"]),
]

for label, q, keywords in questions:
    s, r = ask(q)
    print_ask(label, q, s, r, keywords)
    time.sleep(2)

# ─────────────────────────────────────────────────────
print(SEP + "SECTION 2: CODE SEARCH (Q11–Q12 and extras)" + SEP)

search_queries = [
    "awt", "java.awt", "javax.swing",
    "JFrame", "JButton", "mysql", "JDBC",
    "Login", "Connect", "BookFlight"
]

for sq in search_queries:
    s, r = search(sq)
    print(THIN + f"SEARCH: '{sq}'  →  status={s}")
    if isinstance(r, list):
        print(f"  RESULTS: {len(r)}")
        for item in r[:5]:
            fp = item.get("file_path","")
            snippet = item.get("snippet","")[:80] if "snippet" in item else item.get("matched_content","")[:80]
            print(f"    - {fp}: {snippet!r}")
    elif isinstance(r, dict) and "results" in r:
        results = r["results"]
        print(f"  RESULTS: {len(results)}")
        for item in results[:5]:
            fp = item.get("file_path","")
            snippet = item.get("snippet","")[:80] if "snippet" in item else item.get("matched_content","")[:80]
            print(f"    - {fp}: {snippet!r}")
    else:
        print(f"  RAW: {json.dumps(r)[:200]}")

# ─────────────────────────────────────────────────────
print(SEP + "SECTION 3: CLASS AND DEPENDENCY QUERIES (Q13–Q15)" + SEP)

class_dep = [
    ("Q13", "What classes are present in this repository?",
             ["Login", "Connect", "BookFlight", "Home", "AddCustomer"]),
    ("Q14", "What files depend on Connect.java?",
             ["Login.java", "BookFlight.java"]),
    ("Q15", "What calls are made from Login.java?",
             ["Connect", "Home", "actionPerformed"]),
]

for label, q, keywords in class_dep:
    s, r = ask(q)
    print_ask(label, q, s, r, keywords)
    time.sleep(2)

# ─────────────────────────────────────────────────────
print(SEP + "SECTION 4: GRAPH VALIDATION" + SEP)

graph_queries = [
    "BookFlight",
    "Login",
    "Connect",
]

for gq in graph_queries:
    s, r = graph(gq)
    print(THIN + f"GRAPH for '{gq}'  →  status={s}")
    if isinstance(r, dict):
        nodes = r.get("nodes", [])
        edges = r.get("edges", [])
        print(f"  NODES: {len(nodes)}")
        print(f"  EDGES: {len(edges)}")
        for e in edges[:10]:
            src = e.get("source") or e.get("source_file") or e.get("from")
            tgt = e.get("target") or e.get("target_file") or e.get("to")
            etype = e.get("edge_type") or e.get("type") or e.get("relationship")
            src_ref = e.get("source_ref","")
            tgt_ref = e.get("target_ref","")
            print(f"    [{etype}] {src} ({src_ref}) -> {tgt} ({tgt_ref})")
    else:
        print(f"  RAW: {json.dumps(r)[:300]}")

# ─────────────────────────────────────────────────────
print(SEP + "SECTION 5: FOLLOW-UP CONTEXT CONVERSATION" + SEP)

conversation = [
    ("Turn1", "How many HTTP APIs are present in this project?",   ["0","no","none","No HTTP"]),
    ("Turn2", "Can you manually verify that?",                     []),
    ("Turn3", "Show me the evidence.",                             []),
    ("Turn4", "Which files did you inspect?",                      ["Login", "Connect", "BookFlight"]),
    ("Turn5", "Are you certain?",                                  []),
]

# Start fresh conversation by getting new session or using conversational endpoint
session_id = None
for label, q, keywords in conversation:
    s, r = ask(q, session_id=session_id)
    if isinstance(r, dict):
        session_id = r.get("session_id") or session_id
    print_ask(label, q, s, r, keywords)
    time.sleep(2)

# ─────────────────────────────────────────────────────
print(SEP + "SECTION 6: DB RECORD COUNTS (RE-INGESTION IDEMPOTENCY)" + SEP)

r = requests.get(f"{BASE}/repos/{REPO_ID}", timeout=10)
print("Repo status:", r.json().get("status"))
print("Total files:", r.json().get("total_files"))

# Check embeddings
from app.db.session import SessionLocal
from sqlalchemy import func
from app.db.models.file import File
from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge

db = SessionLocal()
files = db.query(func.count(File.id)).filter(File.repository_id == REPO_ID).scalar()
chunks = db.query(func.count(EmbeddingChunk.id)).filter(EmbeddingChunk.repository_id == REPO_ID).scalar()
symbols = db.query(func.count(Symbol.id)).filter(Symbol.repository_id == REPO_ID).scalar()
edges = db.query(func.count(DependencyEdge.id)).filter(DependencyEdge.repository_id == REPO_ID).scalar()

# vectors
from app.db.models.embedding_chunk import EmbeddingChunk as EC
with_vec = db.query(func.count(EC.id)).filter(
    EC.repository_id == REPO_ID,
    EC.embedding_vector.isnot(None)
).scalar()

print(f"DB Files:   {files}")
print(f"DB Chunks:  {chunks}")
print(f"  - with vector: {with_vec}")
print(f"DB Symbols: {symbols}")
print(f"DB Edges:   {edges}")

db.close()

print(SEP + "VALIDATION COMPLETE" + SEP)
