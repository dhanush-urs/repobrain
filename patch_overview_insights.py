import re

with open('apps/api/app/services/overview_insights_service.py', 'r') as f:
    content = f.read()

# Remove _build_stack call
content = re.sub(r'        # 3\. Stack Detection & Classification\n        stack, primary_framework, architecture_mode = self\._build_stack\(repository_id, repo\)\n', '        # 3. Stack Detection & Classification\n        stack = {}\n        primary_framework = None\n        architecture_mode = "unknown"\n', content)

# Remove the merge stack logic
merge_logic = r"        # Merge stack from RepoClassifier which has Evidence Support.*?if not primary_framework:\n            primary_framework = classification.get\(\"primary_framework\"\)"
replacement = """        # Use stack strictly from new classifier
        stack = classification.get("stack", {})
        primary_framework = classification.get("primary_framework")
        arch_mode = classification.get("architecture_pattern", "UNKNOWN")
        if arch_mode:
            arch_mode = arch_mode.lower()
"""
content = re.sub(merge_logic, replacement, content, flags=re.DOTALL)

with open('apps/api/app/services/overview_insights_service.py', 'w') as f:
    f.write(content)
