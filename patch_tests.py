import re

with open('apps/api/tests/test_adversarial_overview.py', 'r') as f:
    content = f.read()

# Update test_adversarial_massive_repo_stress
content = content.replace('item["name"] == "FastAPI"', 'item["name"] == "fastapi"')
content = content.replace('FastAPI not found', 'fastapi not found')

# Update test_adversarial_false_positives
content = content.replace('insights["primaryFramework"] == "FastAPI"', 'insights["primaryFramework"] == "fastapi"')

with open('apps/api/tests/test_adversarial_overview.py', 'w') as f:
    f.write(content)
