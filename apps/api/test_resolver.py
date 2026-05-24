import sys
sys.path.append('.')
from collections import namedtuple
from app.services.graph_service import _build_path_index, _resolve_import_ref

File = namedtuple('File', ['id', 'path', 'language'])
files = [
    File('1', 'apps/api/app/utils.py', 'Python'),
    File('2', 'apps/api/app/auth/router.py', 'Python'),
    File('3', 'apps/web/src/lib/api.ts', 'TypeScript')
]

path_index = _build_path_index(files)
print("Keys mapping to utils.py:")
for k, v in path_index.items():
    if v == '1':
        print("  -", k)

print("\nResolution test for 'from app.utils import helper':")
res = _resolve_import_ref('app.utils.helper', 'app.utils', path_index)
print("Resolved to:", res)

print("\nResolution test for 'from auth.router import login':")
res2 = _resolve_import_ref('auth.router.login', 'auth.router', path_index)
print("Resolved to:", res2)
