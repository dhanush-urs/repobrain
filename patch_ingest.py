import re
file_path = "apps/api/app/workers/tasks_ingest.py"
with open(file_path, "r") as f:
    content = f.read()

# Clamp parsed_count
old_parsed = 'parsed_count = embed_result.get("processed_files", 0)'
new_parsed = 'parsed_count = min(embed_result.get("processed_files", 0), total_files)'

if old_parsed in content:
    content = content.replace(old_parsed, new_parsed)
    with open(file_path, "w") as f:
        f.write(content)
    print("Done patching tasks_ingest")
else:
    print("Could not patch tasks_ingest")
