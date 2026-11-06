with open('apps/api/app/repo_intelligence/classifier.py', 'r') as f:
    content = f.read()

content = content.replace('        if print(f"SCORES: {scores}"); if best_score >= 10:\n            return best_fw', '        print(f"SCORES: {scores}")\n        if best_score >= 10:\n            return best_fw')

with open('apps/api/app/repo_intelligence/classifier.py', 'w') as f:
    f.write(content)
