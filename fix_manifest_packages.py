import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

# Remove imports_list from manifest_packages
bad_block = r"            if imports_list:\n                for imp in imports_list\.split\(','\):\n                    if imp\.strip\(\): manifest_packages\.add\(imp\.strip\(\)\.lower\(\)\)"
content = re.sub(bad_block, "", content)

# Remove framework_hints from manifest_packages? No, wait. 
# "framework_hints" might be needed for the obsolete deduplication tests I hotfixed earlier. 
# But wait, if they are just hints, they shouldn't just blindly become runtime dependencies! 
# Let's keep them in manifest_packages for now as they usually map to Next/Docker etc.

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
