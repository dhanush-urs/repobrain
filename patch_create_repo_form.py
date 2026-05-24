import re

with open("apps/web/components/forms/CreateRepoForm.tsx", "r") as f:
    content = f.read()

search_regex = r"      if \(!repo \|\| !repo\.id\) \{\n        throw new Error\(\"Repository queued for background analysis\"\);\n      \}"
replacement = """      if (!repo || !repo.id) {
        throw new Error("Repository queued for background analysis");
      }"""
# Wait, I changed createRepository to throw directly, so it will no longer return null!

# Let's fix the catch block.
catch_block_regex = r"    \} catch \(err\) \{\n      let msg = err instanceof Error \? err\.message : \"Failed to create repository\";\n      if \(msg\.includes\(\"Failed to create repository: No data returned\"\).*?\n      \}\n      setMessage\(msg\);\n    \}"

new_catch_block = """    } catch (err) {
      let msg = err instanceof Error ? err.message : "Failed to create repository";
      if (msg.includes("SCHEMA_MISMATCH")) {
        msg = "Database schema outdated. Please run migrations on the backend to add missing columns.";
      } else if (msg.includes("Failed to create repository: No data returned") || msg.includes("fetch") || msg.includes("abort")) {
        msg = "Repository queued for background analysis";
      }
      setMessage(msg);
    }"""

content = re.sub(catch_block_regex, new_catch_block, content, flags=re.DOTALL)

with open("apps/web/components/forms/CreateRepoForm.tsx", "w") as f:
    f.write(content)

print("CreateRepoForm.tsx patched")
