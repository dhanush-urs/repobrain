import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

# Make sure we didn't miss it
content = content.replace("if f\"class {fw.title()}\" in content or f\"def {fw.title()}C\" in content:", "if f\"class {fw.title()}\" in content or f\"def {fw.title()}C\" in content:") # do nothing

content = content.replace(
    'if role == SourceRole.PRODUCTION_SOURCE:\n                for fw in FRAMEWORKS:\n                    if f"class {fw.title()}" in content or f"def {fw.title()}(" in content:',
    'if role == SourceRole.PRODUCTION_SOURCE and content:\n                for fw in FRAMEWORKS:\n                    if f"class {fw.title()}" in content or f"def {fw.title()}(" in content:'
)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
