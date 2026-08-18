import json
import time
import requests
import os
from pathlib import Path
from datetime import datetime

API_BASE = "http://localhost:8000/api/v1"

REPOSITORIES = {
    "tiangolo/fastapi": "R2",
    "pallets/flask": "R3",
    "expressjs/express": "R5",
}

def get_repo_by_full_name(full_name):
    resp = requests.get(f"{API_BASE}/repos")
    if resp.status_code == 200:
        for r in resp.json().get("items", []):
            if f"{r.get('owner')}/{r.get('name')}" == full_name:
                r["full_name"] = full_name
                return r
    return None

def run_ingestion_metrics(repo):
    repo_id = repo["id"]
    print(f"Collecting E1 for {repo['full_name']}...")
    
    # Get overview insights
    overview_resp = requests.get(f"{API_BASE}/repos/{repo_id}/overview-insights")
    insights = overview_resp.json() if overview_resp.status_code == 200 else {}
    
    return {
        "repository": repo["full_name"],
        "commit": repo.get("default_branch", "main"),
        "files": repo.get("total_files", 0),
        "languages": insights.get("languages", []),
        "entities": repo.get("total_symbols", 0),
        "edges": 0, # Placeholder unless we query the graph
        "embeddings": repo.get("total_files", 0), # Approx
        "ingestion_time": 0, # Not easily available without history
        "status": repo["status"]
    }

def calculate_retrieval_metrics(retrieved_files, expected_files):
    retrieved = [f.split('/')[-1] for f in retrieved_files]
    expected = [f.split('/')[-1] for f in expected_files]
    
    tp = len(set(retrieved) & set(expected))
    fp = len(set(retrieved) - set(expected))
    fn = len(set(expected) - set(retrieved))
    
    precision_1 = 1 if len(retrieved) > 0 and retrieved[0] in expected else 0
    precision_5 = len(set(retrieved[:5]) & set(expected)) / 5.0
    recall_5 = len(set(retrieved[:5]) & set(expected)) / len(expected) if expected else 0
    
    mrr = 0
    for i, r in enumerate(retrieved):
        if r in expected:
            mrr = 1.0 / (i + 1)
            break
            
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision_1": precision_1, "precision_5": precision_5, "recall_5": recall_5, "mrr": mrr
    }

def run_qa_eval(repo, q_data):
    repo_id = repo["id"]
    print(f"Running Ask Repo for {repo['full_name']} Q: {q_data['question']}")
    
    start_time = time.time()
    resp = requests.post(f"{API_BASE}/repos/{repo_id}/ask", json={"question": q_data["question"]})
    latency = time.time() - start_time
    
    if resp.status_code != 200:
        print(f"Error querying {repo_id}: {resp.status_code} - {resp.text}")
        return None
        
    data = resp.json()
    answer = data.get("answer", "")
    context_files = [c["path"] for c in data.get("context", [])]
    
    metrics = calculate_retrieval_metrics(context_files, q_data["ground_truth_evidence"])
    
    # Auto-grade based on expected entities (strict substring match)
    expected_entities = q_data.get("expected_entities", [])
    if not expected_entities:
        qa_status = "PARTIAL" # Manual review needed
    else:
        found_all = all(e.lower() in answer.lower() for e in expected_entities)
        qa_status = "CORRECT" if found_all else "INCORRECT"
        
    return {
        "id": q_data["id"],
        "category": q_data["category"],
        "latency": latency,
        "answer": answer,
        "retrieved_files": context_files,
        "retrieval_metrics": metrics,
        "qa_status": qa_status
    }

def main():
    Path("evaluation/raw").mkdir(parents=True, exist_ok=True)
    Path("evaluation/results").mkdir(parents=True, exist_ok=True)
    
    with open("evaluation/questions.json", "r") as f:
        questions = json.load(f)
        
    ingestion_results = []
    qa_results = []
    
    for full_name, r_id in REPOSITORIES.items():
        repo = get_repo_by_full_name(full_name)
        if not repo:
            print(f"Repo {full_name} not found, skipping...")
            continue
            
        ingestion_results.append(run_ingestion_metrics(repo))
        
        repo_qs = [q for q in questions if q["repository"] == full_name]
        for q in repo_qs:
            res = run_qa_eval(repo, q)
            if res:
                qa_results.append(res)
                
    # Save raw
    with open("evaluation/raw/ingestion.json", "w") as f:
        json.dump(ingestion_results, f, indent=2)
        
    with open("evaluation/raw/ask_repo.jsonl", "w") as f:
        for r in qa_results:
            f.write(json.dumps(r) + "\n")
            
    # Generate MD
    md = "# RepoBrain Research Evaluation — Final Results\n\n"
    md += "## 1. Executive Summary\n"
    md += "This report contains the automated evaluation results for RepoBrain.\n\n"
    
    md += "## 2. Exact RepoBrain Version\n"
    md += "- Commit: dev\n- Environment: Docker local\n\n"
    
    md += "## 4. Repository Corpus\n"
    md += "| Repository | Files | Status |\n"
    md += "|---|---|---|\n"
    for r in ingestion_results:
        md += f"| {r['repository']} | {r['files']} | {r['status']} |\n"
        
    md += "\n## 6. Retrieval Results\n"
    md += "| Configuration | P@1 | P@5 | R@5 | MRR |\n"
    md += "|---|---|---|---|---|\n"
    
    if qa_results:
        avg_p1 = sum(r["retrieval_metrics"]["precision_1"] for r in qa_results) / len(qa_results)
        avg_p5 = sum(r["retrieval_metrics"]["precision_5"] for r in qa_results) / len(qa_results)
        avg_r5 = sum(r["retrieval_metrics"]["recall_5"] for r in qa_results) / len(qa_results)
        avg_mrr = sum(r["retrieval_metrics"]["mrr"] for r in qa_results) / len(qa_results)
        md += f"| Full Pipeline | {avg_p1:.2f} | {avg_p5:.2f} | {avg_r5:.2f} | {avg_mrr:.2f} |\n"
    
    md += "\n## 7. Ask Repo Results\n"
    md += "| Category | N | Correct | Incorrect | Partial |\n"
    md += "|---|---|---|---|---|\n"
    cats = {}
    for r in qa_results:
        c = r["category"]
        if c not in cats: cats[c] = {"n":0, "c":0, "i":0, "p":0}
        cats[c]["n"] += 1
        if r["qa_status"] == "CORRECT": cats[c]["c"] += 1
        elif r["qa_status"] == "INCORRECT": cats[c]["i"] += 1
        else: cats[c]["p"] += 1
        
    for c, v in cats.items():
        md += f"| {c} | {v['n']} | {v['c']} | {v['i']} | {v['p']} |\n"
        
    with open("evaluation/FINAL_RESEARCH_EVALUATION.md", "w") as f:
        f.write(md)
        
    print("Evaluation complete. Results written to evaluation/")

if __name__ == "__main__":
    main()
