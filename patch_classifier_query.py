import re
with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

content = content.replace(
    'select(File.path, File.language, File.file_kind, File.content, File.node_count, File.is_generated, File.is_vendor, File.imports_list)',
    'select(File.path, File.language, File.file_kind, File.content, File.node_count, File.is_generated, File.is_vendor, File.imports_list, File.framework_hints)'
)

content = content.replace(
    'for path, _, _, content, _, _, _, imports_list in files:',
    'for path, _, _, content, _, _, _, imports_list, framework_hints in files:'
)

content = content.replace(
    'if hasattr(db_file, "framework_hints") and db_file.framework_hints:',
    'if framework_hints:'
)

content = content.replace(
    'for h in db_file.framework_hints.split(","):',
    'for h in framework_hints.split(","):',
)

content = content.replace(
    'for path, lang, file_kind, content, _, is_gen, is_vendor, imports in files:',
    'for path, lang, file_kind, content, _, is_gen, is_vendor, imports, _ in files:'
)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
