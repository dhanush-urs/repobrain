import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

content = content.replace('FRAMEWORKS = {"fastapi",', 'FRAMEWORKS = {"click", "typer", "commander", "cobra", "clap", "fastapi",')

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
