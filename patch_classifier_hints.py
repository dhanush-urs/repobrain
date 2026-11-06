import re
with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

content = content.replace(
    'if imports_list:',
    'if hasattr(f, "framework_hints") and f.framework_hints:\n                for h in f.framework_hints.split(","):\n                    if h.strip(): manifest_packages.add(h.strip().lower())\n            if imports_list:'
)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
