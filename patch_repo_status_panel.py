import re

with open("apps/web/components/repo/RepoStatusPanel.tsx", "r") as f:
    content = f.read()

# Add isPartial
old_sync = '  const isError = repo.status === "failed";'
new_sync = '  const isError = repo.status === "failed";\n  const isPartial = repo.indexing_mode === "partial";'
content = content.replace(old_sync, new_sync)

# Update statusText
old_text = """  const statusText = isSyncing
    ? "Indexing in progress. The pipeline is actively processing your repository."
    : isError
    ? "Indexing failed. Review the refresh logs for error details."
    : repo.status === "embedded"
    ? "Indexing complete. The codebase is fully mapped and ready for AI analysis."
    : "Ready. Monitoring repository for changes.";"""

new_text = """  const statusText = isSyncing
    ? "Indexing in progress. The pipeline is actively processing your repository."
    : isError
    ? "Indexing failed. Review the refresh logs for error details."
    : isPartial
    ? "Partial Analysis Available. Semantic features are disabled due to initialization failures."
    : repo.status === "embedded"
    ? "Indexing complete. The codebase is fully mapped and ready for AI analysis."
    : "Ready. Monitoring repository for changes.";"""
content = content.replace(old_text, new_text)

# Update colors
old_colors = """      <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border transition-colors ${
        isSyncing ? "bg-amber-500/5 text-amber-500/80 border-amber-500/20" :
        isError ? "bg-rose-500/5 text-rose-500/80 border-rose-500/20" :
        "bg-emerald-500/5 text-emerald-500/80 border-emerald-500/20"
      }`}>
        {isSyncing ? <Activity size={18} /> : isError ? <ShieldAlert size={18} /> : <CheckCircle2 size={18} />}
      </div>"""

new_colors = """      <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border transition-colors ${
        isSyncing ? "bg-amber-500/5 text-amber-500/80 border-amber-500/20" :
        isError ? "bg-rose-500/5 text-rose-500/80 border-rose-500/20" :
        isPartial ? "bg-orange-500/5 text-orange-500/80 border-orange-500/20" :
        "bg-emerald-500/5 text-emerald-500/80 border-emerald-500/20"
      }`}>
        {isSyncing ? <Activity size={18} /> : isError ? <ShieldAlert size={18} /> : isPartial ? <Activity size={18} /> : <CheckCircle2 size={18} />}
      </div>"""
content = content.replace(old_colors, new_colors)

# Update title badge
old_badge = """            <span className={cn(
              "text-[10px] font-bold uppercase tracking-wider",
              isSyncing ? "text-amber-500" : isError ? "text-rose-500" : "text-emerald-500"
            )}>
              {repo.status || "Unknown"}
            </span>"""

new_badge = """            <span className={cn(
              "text-[10px] font-bold uppercase tracking-wider",
              isSyncing ? "text-amber-500" : isError ? "text-rose-500" : isPartial ? "text-orange-500" : "text-emerald-500"
            )}>
              {isPartial ? "PARTIAL" : repo.status || "Unknown"}
            </span>"""
content = content.replace(old_badge, new_badge)

with open("apps/web/components/repo/RepoStatusPanel.tsx", "w") as f:
    f.write(content)

print("Patched RepoStatusPanel.tsx")
