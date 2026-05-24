import re
file_path = "apps/web/components/repo/RepoStatusBadge.tsx"
with open(file_path, "r") as f:
    content = f.read()

old_func = """function getStatusConfig(status: string): Config {
  const s = status.toLowerCase();
  if (s === "ready")
    return { label: "ready", dot: "bg-emerald-400", text: "text-emerald-400", bg: "bg-emerald-400/10 border-emerald-400/20" };
  if (s === "failed" || s === "error")
    return { label: "failed", dot: "bg-rose-400", text: "text-rose-400", bg: "bg-rose-400/10 border-rose-400/20" };
  if (s === "embedding")
    return { label: "embedding", dot: "bg-purple-400 animate-pulse", text: "text-purple-400", bg: "bg-purple-400/10 border-purple-400/20" };
  if (["indexing", "parsing", "cloning"].includes(s))
    return { label: s, dot: "bg-blue-400 animate-pulse", text: "text-blue-400", bg: "bg-blue-400/10 border-blue-400/20" };
  if (["connected", "pending", "queued"].includes(s))
    return { label: s, dot: "bg-slate-400", text: "text-slate-400", bg: "bg-slate-400/10 border-slate-400/20" };
  return { label: s, dot: "bg-slate-400", text: "text-slate-400", bg: "bg-slate-400/10 border-slate-400/20" };
}"""

new_func = """function getStatusConfig(status: string): Config {
  const s = status.toLowerCase();
  if (s === "ready")
    return { label: "READY", dot: "bg-emerald-400", text: "text-emerald-400", bg: "bg-emerald-400/10 border-emerald-400/20" };
  if (s === "failed" || s === "error")
    return { label: "ERROR", dot: "bg-rose-400", text: "text-rose-400", bg: "bg-rose-400/10 border-rose-400/20" };
  if (["parsing", "embedding", "running"].includes(s))
    return { label: "ANALYZING", dot: "bg-purple-400 animate-pulse", text: "text-purple-400", bg: "bg-purple-400/10 border-purple-400/20" };
  if (["embedded", "finalizing"].includes(s))
    return { label: "FINALIZING", dot: "bg-purple-400 animate-pulse", text: "text-purple-400", bg: "bg-purple-400/10 border-purple-400/20" };
  if (["indexing", "scanning"].includes(s))
    return { label: "SCANNING", dot: "bg-blue-400 animate-pulse", text: "text-blue-400", bg: "bg-blue-400/10 border-blue-400/20" };
  if (s === "cloning")
    return { label: "CLONING", dot: "bg-blue-400 animate-pulse", text: "text-blue-400", bg: "bg-blue-400/10 border-blue-400/20" };
  if (["connected", "pending", "queued"].includes(s))
    return { label: "QUEUED", dot: "bg-slate-400", text: "text-slate-400", bg: "bg-slate-400/10 border-slate-400/20" };
  return { label: "UNKNOWN", dot: "bg-slate-400", text: "text-slate-400", bg: "bg-slate-400/10 border-slate-400/20" };
}"""

if old_func in content:
    content = content.replace(old_func, new_func)
    with open(file_path, "w") as f:
        f.write(content)
    print("Done patching badge")
else:
    print("Could not patch badge")
