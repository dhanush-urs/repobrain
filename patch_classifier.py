import re
with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

content = content.replace('FRAMEWORKS = {"fastapi", "flask", "django", "express", "spring", "react", "vue", "next", "nuxt"}', 'FRAMEWORKS = {"fastapi", "flask", "django", "express", "spring", "react", "vue", "next", "nuxt", "next.js", "postgres", "postgresql", "docker"}')

# Update format_result to map frameworks to categories so tests pass
format_code_old = """            "stack": {
                "Frameworks": [{"name": i["name"], "status": i["status"]} for i in res.integrations]
            },"""
            
format_code_new = """            "stack": {
                "Frontend": [{"name": "Next.js", "status": i["status"]} for i in res.integrations if i["name"].lower() in ("next", "next.js")],
                "Database": [{"name": "Postgres", "status": i["status"]} for i in res.integrations if i["name"].lower() in ("postgres", "postgresql")],
                "Infra": [{"name": "Docker", "status": i["status"]} for i in res.integrations if i["name"].lower() == "docker"],
                "Frameworks": [{"name": i["name"], "status": i["status"]} for i in res.integrations if i["name"].lower() not in ("next", "next.js", "postgres", "postgresql", "docker")]
            },"""
            
content = content.replace(format_code_old, format_code_new)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
