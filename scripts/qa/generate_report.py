import json
import os

def generate_report():
    print("Generating QA Final Report...")
    if not os.path.exists("scripts/qa/qa_matrix_results.json"):
        print("Missing qa_matrix_results.json. Please run run_matrix.py first.")
        return
        
    with open("scripts/qa/qa_matrix_results.json", "r") as f:
        results = json.load(f)
        
    report = [
        "# QA Final Report",
        "",
        "## Summary",
        "This report contains the results of the 10-repository ground truth matrix and adversarial testing.",
        "",
        "## Results by Repository"
    ]
    
    total_tests = 0
    passed_tests = 0
    
    for repo_res in results:
        repo_name = repo_res["repo"]
        report.append(f"### {repo_name}")
        for t in repo_res["tests"]:
            total_tests += 1
            status = t["result"]["status"]
            if status == "PASS":
                passed_tests += 1
            report.append(f"- **{t['type']}** ({t['question']}): {status}")
            
    accuracy = (passed_tests / total_tests) * 100 if total_tests > 0 else 0
    
    report.insert(5, f"**Overall Accuracy:** {accuracy:.2f}% ({passed_tests}/{total_tests})")
    
    with open("QA_FINAL_REPORT.md", "w") as f:
        f.write("\n".join(report))
        
    print(f"Report generated: QA_FINAL_REPORT.md (Accuracy: {accuracy:.2f}%)")

if __name__ == "__main__":
    generate_report()
