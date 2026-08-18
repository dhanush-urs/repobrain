import os
import re

def find_maps(dir_path):
    results = []
    for root, dirs, files in os.walk(dir_path):
        if 'node_modules' in root or '.next' in root:
            continue
        for file in files:
            if file.endswith(('.tsx', '.ts')):
                path = os.path.join(root, file)
                with open(path, 'r') as f:
                    content = f.read()
                
                # Find all .map( calls and get a few lines context
                lines = content.split('\n')
                for i, line in enumerate(lines):
                    if '.map(' in line:
                        snippet = '\n'.join(lines[i:min(len(lines), i+15)])
                        # Look for key= inside the snippet
                        keys = re.findall(r'key=\{([^}]+)\}', snippet)
                        keys.extend(re.findall(r'key="([^"]+)"', snippet))
                        keys.extend(re.findall(r"key='([^']+)'", snippet))
                        if keys:
                            results.append(f"{file}:{i+1} -> keys: {keys}")
                        else:
                            results.append(f"{file}:{i+1} -> NO KEY FOUND")

    with open('scripts/qa/map_results.txt', 'w') as f:
        f.write('\n'.join(results))

find_maps('apps/web')
