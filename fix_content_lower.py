with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()
content = content.replace('if t_fw in content.lower():', 'if content and t_fw in content.lower():')
with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
