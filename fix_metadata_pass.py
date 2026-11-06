import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

replacement = """        for k, v in metadata.items():
            classifier.set_metadata(k, v)
            
        result = classifier.classify()"""

content = re.sub(r'        classifier\.set_metadata\("languages", metadata\["languages"\]\)\n        result = classifier\.classify\(\)', replacement, content)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
