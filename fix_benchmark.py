with open("apps/api/evaluation/run_benchmark.py", "r") as f:
    lines = f.readlines()

new_lines = []
skip = False
for line in lines:
    if "storage = KnowledgeStorage(db)" in line:
        skip = True
        new_lines.append("            res = orchestrator.index_repository(repo['name'], repo_dir)\\n")
    if skip and "indexing_time =" in line:
        skip = False
    
    if not skip:
        new_lines.append(line)

with open("apps/api/evaluation/run_benchmark.py", "w") as f:
    f.writelines(new_lines)
