import re
with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

content = content.replace(
    'if is_gen or is_vendor or not content: continue',
    'if lang == "Dockerfile": manifest_packages.add("docker")\n            if is_gen or is_vendor or not content: continue'
)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
