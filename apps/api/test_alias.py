import sys
sys.path.append('.')
from collections import namedtuple
from app.services.graph_service import _build_path_index, _resolve_import_ref

File = namedtuple('File', ['id', 'path', 'language'])
files = [
    File('1', 'apps/web/components/ui/button.tsx', 'TypeScript'),
    File('2', 'apps/web/lib/utils.ts', 'TypeScript')
]

path_index = _build_path_index(files)
print("Keys mapping to button.tsx:")
for k, v in path_index.items():
    if v == '1':
        print("  -", k)

print("\nResolution test for 'import { Button } from \"@/components/ui/button\"':")
res = _resolve_import_ref('@/components/ui/button', None, path_index)
print("Resolved to:", res)

print("\nResolution test for 'import { cn } from \"@/lib/utils\"':")
res2 = _resolve_import_ref('@/lib/utils', None, path_index)
print("Resolved to:", res2)
