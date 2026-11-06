with open('apps/api/app/repo_intelligence/classifier.py', 'r') as f:
    content = f.read()

import re
content = re.sub(r'# Find the highest scoring framework.*?(?=    def classify)', '# Find the highest scoring framework\n        print(f"SCORES: {scores}")\n        best_fw, best_score = max(scores.items(), key=lambda x: x[1])\n        if best_score >= 10:\n            return best_fw\n        return None\n\n', content, flags=re.DOTALL)
with open('apps/api/app/repo_intelligence/classifier.py', 'w') as f:
    f.write(content)
