import re

with open("apps/web/components/repo/RepoRecoveryPanel.tsx", "r") as f:
    content = f.read()

# Add isPartial to Props
old_props = """type Props = {
  repoId: string;
  repoStatus: string;
  autoHeal?: boolean;
  className?: string;
};"""
new_props = """type Props = {
  repoId: string;
  repoStatus: string;
  isPartial?: boolean;
  autoHeal?: boolean;
  className?: string;
};"""
content = content.replace(old_props, new_props)

# Destructure isPartial
old_destruct = 'export function RepoRecoveryPanel({ repoId, repoStatus, autoHeal = false, className }: Props) {'
new_destruct = 'export function RepoRecoveryPanel({ repoId, repoStatus, isPartial = false, autoHeal = false, className }: Props) {'
content = content.replace(old_destruct, new_destruct)

# Update isFailed logic
old_isfailed = '  const isFailed = repoStatus === "failed";'
new_isfailed = '  const isFailed = repoStatus === "failed";\n  const isDegraded = isFailed || isPartial;'
content = content.replace(old_isfailed, new_isfailed)

# Change styling based on isDegraded
content = content.replace(
    'isFailed ? "border-critical/30" : "border-warning/30"',
    'isFailed ? "border-critical/30" : isPartial ? "border-orange-500/30" : "border-warning/30"'
)

content = content.replace(
    'isFailed ? "bg-critical/5 hover:bg-critical/10" : "bg-warning/5 hover:bg-warning/10"',
    'isFailed ? "bg-critical/5 hover:bg-critical/10" : isPartial ? "bg-orange-500/5 hover:bg-orange-500/10" : "bg-warning/5 hover:bg-warning/10"'
)

content = content.replace(
    'isFailed ? "bg-critical/10 text-critical border-critical/20" : "bg-warning/10 text-warning border-warning/20"',
    'isFailed ? "bg-critical/10 text-critical border-critical/20" : isPartial ? "bg-orange-500/10 text-orange-500 border-orange-500/20" : "bg-warning/10 text-warning border-warning/20"'
)

content = content.replace(
    '{isFailed ? "System Recovery Required" : "System Diagnostics"}',
    '{isFailed ? "System Recovery Required" : isPartial ? "Partial Analysis Available" : "System Diagnostics"}'
)

# Add Checklist rendering
checklist_code = """          <div className="grid gap-8 md:grid-cols-2">
            <div>
              <p className="text-meta font-bold uppercase tracking-widest text-muted mb-3">System Status</p>
              <div className="surface-flat bg-accent/10 px-4 py-1 mb-4">
                <SignalRow label="Indexing" value={signals.indexing_status ?? "unknown"} good={["ready", "indexed"].includes(signals.indexing_status ?? "")} />
                <SignalRow label="Files" value={`${signals.file_count ?? 0}`} good={(signals.file_count ?? 0) > 0} />
                <SignalRow label="Confidence" value={`${Math.round((signals.flow_confidence ?? 0) * 100)}%`} good={(signals.flow_confidence ?? 0) >= 0.6} />
              </div>

              {isPartial && (
                <div className="mt-4">
                  <p className="text-meta font-bold uppercase tracking-widest text-muted mb-2">Analysis Capabilities</p>
                  <ul className="space-y-1.5 text-[12px] font-mono">
                    <li className="flex items-center gap-2 text-success"><CheckCircle2 size={12} /> Repository cloned</li>
                    <li className="flex items-center gap-2 text-success"><CheckCircle2 size={12} /> File scan complete</li>
                    <li className="flex items-center gap-2 text-success"><CheckCircle2 size={12} /> Language detection</li>
                    <li className="flex items-center gap-2 text-success"><CheckCircle2 size={12} /> Framework detection</li>
                    <li className="flex items-center gap-2 text-success"><CheckCircle2 size={12} /> Stack detection</li>
                    <li className="flex items-center gap-2 text-critical"><AlertTriangle size={12} /> Semantic analysis disabled</li>
                    <li className="flex items-center gap-2 text-critical"><AlertTriangle size={12} /> Embeddings disabled</li>
                    <li className="flex items-center gap-2 text-critical"><AlertTriangle size={12} /> Impact graph disabled</li>
                  </ul>
                </div>
              )}
            </div>"""

old_grid = """          <div className="grid gap-8 md:grid-cols-2">
            <div>
              <p className="text-meta font-bold uppercase tracking-widest text-muted mb-3">System Status</p>
              <div className="surface-flat bg-accent/10 px-4 py-1">
                <SignalRow label="Indexing" value={signals.indexing_status ?? "unknown"} good={["ready", "indexed"].includes(signals.indexing_status ?? "")} />
                <SignalRow label="Files" value={`${signals.file_count ?? 0}`} good={(signals.file_count ?? 0) > 0} />
                <SignalRow label="Confidence" value={`${Math.round((signals.flow_confidence ?? 0) * 100)}%`} good={(signals.flow_confidence ?? 0) >= 0.6} />
              </div>
            </div>"""

content = content.replace(old_grid, checklist_code)

with open("apps/web/components/repo/RepoRecoveryPanel.tsx", "w") as f:
    f.write(content)

print("Patched RepoRecoveryPanel.tsx")
