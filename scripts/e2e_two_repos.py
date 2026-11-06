#!/usr/bin/env python3
import json
import time
import urllib.request
import urllib.error
import sys

API_BASE = "http://localhost:8000/api/v1"

REPOS = [
    {
        "id": "05b8ae92-d997-47ce-94a6-cd00c5877f83",
        "name": "typing_extensions",
        "search_term": "def",
        "question": "What does this library provide to Python developers?"
    },
    {
        "id": "abf06229-c0a2-4852-906c-2e8896784f17",
        "name": "markupsafe",
        "search_term": "def",
        "question": "What is the primary role of MarkupSafe in templating and HTML escaping?"
    }
]

def request(method, path, data=None, timeout=120):
    url = f"{API_BASE}{path}"
    headers = {"Content-Type": "application/json"} if data is not None else {}
    body = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            elapsed = time.time() - t0
            raw = resp.read().decode("utf-8")
            try:
                res_json = json.loads(raw)
            except Exception:
                res_json = raw
            return resp.status, elapsed, res_json, None
    except urllib.error.HTTPError as e:
        elapsed = time.time() - t0
        err_msg = e.read().decode("utf-8", errors="replace")
        return e.code, elapsed, None, f"HTTP {e.code}: {err_msg}"
    except Exception as e:
        elapsed = time.time() - t0
        return 0, elapsed, None, str(e)

def run_e2e_for_repo(repo_meta):
    repo_id = repo_meta["id"]
    name = repo_meta["name"]
    print(f"\n=======================================================")
    print(f"🚀 RUNNING E2E TEST FOR: {name} ({repo_id})")
    print(f"=======================================================")
    
    results = {}

    # Stage 1: Repo Detail & Status
    print(f"\n[1/7] Testing Repository Details (GET /repos/{repo_id})...")
    status, dur, data, err = request("GET", f"/repos/{repo_id}")
    if status == 200 and data.get("status") == "ready":
        total_files = data.get("total_files")
        print(f"  ✅ PASS ({dur:.2f}s) - Repo Status: {data.get('status')}, Files: {total_files}, Branch: {data.get('default_branch')}")
        results["detail"] = {"pass": True, "dur": dur, "info": f"Files: {total_files}, Branch: {data.get('default_branch')}"}
    else:
        print(f"  ❌ FAIL ({dur:.2f}s) - {err or data}")
        results["detail"] = {"pass": False, "dur": dur, "error": err or str(data)}

    # Stage 2: Overview & Classification Insights
    print(f"\n[2/7] Testing Overview Insights (GET /repos/{repo_id}/overview-insights)...")
    status, dur, data, err = request("GET", f"/repos/{repo_id}/overview-insights")
    if status == 200:
        repo_type = data.get("repoType")
        arch = data.get("architecturePattern")
        langs = [l.get("name") for l in data.get("languages", [])]
        lang_str = ", ".join(langs[:3])
        print(f"  ✅ PASS ({dur:.2f}s) - Languages: [{lang_str}], Type: {repo_type}, Arch: {arch}")
        results["overview"] = {"pass": True, "dur": dur, "info": f"Type: {repo_type}, Arch: {arch}, Langs: [{lang_str}]"}
    else:
        print(f"  ❌ FAIL ({dur:.2f}s) - {err or data}")
        results["overview"] = {"pass": False, "dur": dur, "error": err or str(data)}

    # Stage 3: Code Search
    search_q = repo_meta["search_term"]
    print(f"\n[3/7] Testing Code Search (POST /repos/{repo_id}/search query='{search_q}')...")
    status, dur, data, err = request("POST", f"/repos/{repo_id}/search", {"query": search_q, "top_k": 5})
    if status == 200:
        items = data.get("items", [])
        print(f"  ✅ PASS ({dur:.2f}s) - Matches returned: {len(items)}")
        if items:
            print(f"       Top match: {items[0].get('file_path')} (score: {items[0].get('score')})")
        results["search"] = {"pass": True, "dur": dur, "info": f"{len(items)} results returned"}
    else:
        print(f"  ❌ FAIL ({dur:.2f}s) - {err or data}")
        results["search"] = {"pass": False, "dur": dur, "error": err or str(data)}

    # Stage 4: File Navigation
    print(f"\n[4/7] Testing File Navigation (GET /repos/{repo_id}/files)...")
    status, dur, data, err = request("GET", f"/repos/{repo_id}/files")
    if status == 200:
        files = data.get("items", []) if isinstance(data, dict) else data
        if files:
            file_id = files[0].get("id")
            first_path = files[0].get("path")
            print(f"  ✅ File list returned {len(files)} files ({dur:.2f}s). Fetching content for: {first_path}...")
            f_status, f_dur, f_data, f_err = request("GET", f"/repos/{repo_id}/files/{file_id}")
            if f_status == 200 and f_data.get("content") is not None:
                content_len = len(f_data.get("content"))
                print(f"  ✅ PASS ({f_dur:.2f}s) - Retrieved file content length: {content_len} chars")
                results["files"] = {"pass": True, "dur": dur + f_dur, "info": f"Sample: {first_path} ({content_len} bytes)"}
            else:
                print(f"  ❌ FAIL fetching file content ({f_dur:.2f}s) - {f_err or f_data}")
                results["files"] = {"pass": False, "dur": dur + f_dur, "error": f_err or str(f_data)}
        else:
            print(f"  ⚠️ No files returned in list.")
            results["files"] = {"pass": False, "dur": dur, "error": "No files found"}
    else:
        print(f"  ❌ FAIL ({dur:.2f}s) - {err or data}")
        results["files"] = {"pass": False, "dur": dur, "error": err or str(data)}

    # Stage 5: Blueprint Generation & Retrieval
    print(f"\n[5/7] Testing Blueprint Retrieval & Generation (GET & POST /repos/{repo_id}/blueprint)...")
    g_status, g_dur, g_data, g_err = request("GET", f"/repos/{repo_id}/blueprint")
    if g_status != 200:
        print(f"  Blueprint not cached yet, generating via POST...")
        g_status, g_dur, g_data, g_err = request("POST", f"/repos/{repo_id}/blueprint/generate", timeout=120)
    
    if g_status == 200:
        model = g_data.get("llm_model")
        has_prompt = bool(g_data.get("coding_prompt") or g_data.get("rebuild_prompt"))
        desc = g_data.get("repository_overview", {}).get("description", "")
        preview = (desc[:80] + "...") if len(desc) > 80 else desc
        print(f"  ✅ PASS ({g_dur:.2f}s) - LLM: {model}, Prompt generated: {has_prompt}")
        print(f"       Overview: {preview}")
        results["blueprint"] = {"pass": True, "dur": g_dur, "info": f"Model: {model}, Generated: {has_prompt}"}
    else:
        print(f"  ❌ FAIL blueprint ({g_dur:.2f}s) - {g_err or g_data}")
        results["blueprint"] = {"pass": False, "dur": g_dur, "error": g_err or str(g_data)}

    # Stage 6: Multi-Agent Analysis
    print(f"\n[6/7] Testing Multi-Agent Analysis (GET /repos/{repo_id}/agents)...")
    status, dur, data, err = request("GET", f"/repos/{repo_id}/agents")
    if status == 200:
        agent_status = data.get("status")
        findings = len(data.get("findings", []))
        print(f"  ✅ PASS ({dur:.2f}s) - Agent Status: {agent_status}, Findings: {findings}")
        results["agents"] = {"pass": True, "dur": dur, "info": f"Status: {agent_status}, Findings: {findings}"}
    else:
        print(f"  ❌ FAIL ({dur:.2f}s) - {err or data}")
        results["agents"] = {"pass": False, "dur": dur, "error": err or str(data)}

    # Stage 7: Ask Repo (AI Synthesis & Grounded Q&A)
    question = repo_meta["question"]
    print(f"\n[7/7] Testing Ask Repo V2 (POST /repos/{repo_id}/ask-v2)...")
    print(f"  Question: '{question}'")
    status, dur, data, err = request("POST", f"/repos/{repo_id}/ask-v2", {"question": question, "top_k": 5}, timeout=120)
    if status == 200 and data.get("answer"):
        ans = data.get("answer", "")
        conf = data.get("confidence", 0)
        mode = data.get("mode", "")
        preview = (ans[:120] + "...").replace("\n", " ") if len(ans) > 120 else ans.replace("\n", " ")
        print(f"  ✅ PASS ({dur:.2f}s)")
        print(f"       Mode: {mode}, Confidence: {conf}")
        print(f"       Answer preview: {preview}")
        results["ask_repo"] = {"pass": True, "dur": dur, "info": f"Mode: {mode}, Conf: {conf}"}
    else:
        print(f"  ❌ FAIL ({dur:.2f}s) - {err or data}")
        results["ask_repo"] = {"pass": False, "dur": dur, "error": err or str(data)}

    return results

def main():
    overall_summary = {}
    total_start = time.time()
    for repo in REPOS:
        res = run_e2e_for_repo(repo)
        overall_summary[repo["name"]] = res

    total_time = time.time() - total_start
    print("\n" + "="*70)
    print("                E2E TEST SUMMARY RESULTS")
    print("="*70)
    all_passed = True
    for repo_name, stages in overall_summary.items():
        print(f"\n📦 Repository: {repo_name}")
        for stage, outcome in stages.items():
            status_icon = "✅ PASS" if outcome["pass"] else "❌ FAIL"
            if not outcome["pass"]:
                all_passed = False
            details = outcome.get("info") or outcome.get("error")
            print(f"  - {stage.ljust(12)}: {status_icon} ({outcome['dur']:.2f}s) -> {details}")
    
    print("\n" + "="*70)
    print(f"Total Duration: {total_time:.2f}s | Overall Verdict: {'ALL PASSED 🎉' if all_passed else 'SOME FAILED ⚠️'}")
    print("="*70)

if __name__ == "__main__":
    main()
