import re

for filename in ["apps/api/app/workers/tasks_parse.py", "apps/api/app/workers/tasks_embed.py"]:
    with open(filename, "r") as f:
        content = f.read()
    
    fn_name = "parse_repository_semantics" if "tasks_parse" in filename else "embed_repository"
    old_def = f"def {fn_name}(repository_id: str, job_id: str, **kwargs) -> dict:"
    new_def = f"""def {fn_name}(repository_id: str, job_id: str, **kwargs) -> dict:
    from app.contracts.ingestion import IngestRequest
    from pydantic import ValidationError
    try:
        payload = IngestRequest(repository_id=repository_id, job_id=job_id, **kwargs)
    except ValidationError as e:
        return {{"status": "failed", "error": f"Contract Validation Failed: {{e}}"}}
"""
    
    if old_def in content:
        content = content.replace(old_def, new_def)
        with open(filename, "w") as f:
            f.write(content)
        print(f"Updated {filename}")
