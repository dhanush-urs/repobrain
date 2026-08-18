import requests
import json
import os

BASE_URL = "http://localhost:8000/api/v1"
REPO_ID = "bde3d802-bd10-4128-bd52-26c8b42f6017" # using the specific testing repo ID

def load_ground_truth():
    with open("scripts/qa/impact_ground_truth.json") as f:
        return json.load(f)

def run_tests():
    truth = load_ground_truth()
    report = ["# IMPACT ANALYSIS QA REPORT\n"]
    
    passed_all = True
    
    for tc in truth:
        target = tc["target"]
        scenario = tc["scenario"]
        print(f"Testing [{scenario}] - Target: {target}")
        
        resp = requests.post(
            f"{BASE_URL}/repos/{REPO_ID}/impact-simulate",
            json={"target": {"type": "file", "value": target}}
        )
        if not resp.ok:
            print(f"Failed to fetch for {target}: {resp.text}")
            passed_all = False
            continue
            
        data = resp.json()
        
        # Validation
        confidence = data.get("confidence", 0)
        impacted = data.get("total_impacted", 0)
        summary = data.get("impact_summary", "")
        blast = data.get("blast_radius", {})
        
        is_resolved = confidence > 0
        
        if is_resolved != tc["expected_resolution"]:
            report.append(f"❌ **FAIL** - {scenario}: Expected resolution={tc['expected_resolution']}, got {is_resolved}")
            passed_all = False
            continue
            
        if impacted < tc["expected_impact_min"]:
            report.append(f"❌ **FAIL** - {scenario}: Expected impacted >= {tc['expected_impact_min']}, got {impacted}")
            passed_all = False
            continue
            
        if tc["expected_summary_substring"] not in summary:
            report.append(f"❌ **FAIL** - {scenario}: Expected '{tc['expected_summary_substring']}' in summary, got '{summary}'")
            passed_all = False
            continue
            
        report.append(f"✅ **PASS** - {scenario}")
        report.append(f"  - Target: {target}")
        report.append(f"  - Impacted: {impacted} components")
        report.append(f"  - Blast Radius: {json.dumps(blast)}")
        report.append(f"  - Confidence: {confidence}")
        report.append("")
        
    with open("scripts/qa/IMPACT_FINAL_REPORT.md", "w") as f:
        f.write("\n".join(report))
        
    if passed_all:
        print("All tests passed!")
    else:
        print("Some tests failed. Check IMPACT_FINAL_REPORT.md")

if __name__ == "__main__":
    run_tests()
