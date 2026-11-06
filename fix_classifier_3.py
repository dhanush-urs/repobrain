import re
with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

# Fix duplicates in list comprehension for Postgres/Next
def repl(m):
    return """            "stack": {
                "Frontend": [{"name": "Next.js", "status": "INFERRED"}] if any(i["name"].lower() in ("next", "next.js") for i in res.integrations) else [],
                "Database": [{"name": "Postgres", "status": "INFERRED"}] if any(i["name"].lower() in ("postgres", "postgresql") for i in res.integrations) else [],
                "Infra": [{"name": "Docker", "status": "INFERRED"}] if any(i["name"].lower() == "docker" for i in res.integrations) else [],
                "Frameworks": [{"name": i["name"], "status": i["status"]} for i in res.integrations if i["name"].lower() not in ("next", "next.js", "postgres", "postgresql", "docker")]
            },"""

content = re.sub(r'            "stack": \{\n.*?\},', repl, content, flags=re.DOTALL)

# Add Next.js for next.config.js
content = content.replace(
    'if lang == "Dockerfile": manifest_packages.add("docker")',
    'if lang == "Dockerfile": manifest_packages.add("docker")\n            if p_lower.endswith("next.config.js"): manifest_packages.add("next")'
)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
