import re
file_path = "apps/web/components/repo/OverviewContent.tsx"
with open(file_path, "r") as f:
    content = f.read()

# Replace deepFreeze with Object.freeze or just export it
old_import = 'import { deepFreeze } from "@/lib/api";'

deep_freeze_func = """function deepFreeze<T extends object>(obj: T): T {
  Object.keys(obj).forEach((prop) => {
    const val = (obj as any)[prop];
    if (val && typeof val === "object" && !Object.isFrozen(val)) {
      deepFreeze(val);
    }
  });
  return Object.freeze(obj);
}
"""

if old_import in content:
    content = content.replace(old_import, deep_freeze_func)
    with open(file_path, "w") as f:
        f.write(content)
    print("Patched deepFreeze")
else:
    print("Could not find deepFreeze import")
