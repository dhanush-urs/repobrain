import re

with open("apps/web/lib/api.ts", "r") as f:
    content = f.read()

# Replace createRepository
search_regex = r"export async function createRepository.*?return data \? normalizeRepository\(data\) : null;\n\}"
replacement = """export async function createRepository(payload: {
  repo_url: string;
  branch: string;
}): Promise<Repository> {
  const url = `${API_BASE_URL}/repos`;
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
    body: JSON.stringify(payload),
  });
  
  if (!res.ok) {
    let errorMessage = `API Error ${res.status}`;
    try {
      const errorData = await res.json();
      if (errorData && errorData.detail) {
        if (typeof errorData.detail === "object" && errorData.detail.error_type === "schema_mismatch") {
          throw new Error("SCHEMA_MISMATCH: " + errorData.detail.message);
        }
        errorMessage = typeof errorData.detail === 'string' ? errorData.detail : JSON.stringify(errorData.detail);
      }
    } catch (e) {
      if (e instanceof Error && e.message.startsWith("SCHEMA_MISMATCH")) throw e;
    }
    throw new Error(errorMessage);
  }
  
  const data = await res.json();
  return normalizeRepository(data);
}"""

content = re.sub(search_regex, replacement, content, flags=re.DOTALL)

with open("apps/web/lib/api.ts", "w") as f:
    f.write(content)

print("api.ts patched")
