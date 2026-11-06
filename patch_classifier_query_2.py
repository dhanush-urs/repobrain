import re
with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

content = content.replace(
    'select(File.path, File.language, File.file_kind, File.content, File.line_count,\n                   File.is_generated, File.is_vendor, File.imports_list)',
    'select(File.path, File.language, File.file_kind, File.content, File.line_count,\n                   File.is_generated, File.is_vendor, File.imports_list, File.framework_hints)'
)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
