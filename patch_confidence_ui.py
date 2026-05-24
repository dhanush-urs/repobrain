import re

with open("apps/web/components/repo/RepoRecoveryPanel.tsx", "r") as f:
    content = f.read()

# Change confidence to show 70% Available in partial mode
old_conf = '<SignalRow label="Confidence" value={`${Math.round((signals.flow_confidence ?? 0) * 100)}%`} good={(signals.flow_confidence ?? 0) >= 0.6} />'
new_conf = '<SignalRow label="Confidence" value={isPartial ? "70% Available" : `${Math.round((signals.flow_confidence ?? 0) * 100)}%`} good={isPartial ? false : (signals.flow_confidence ?? 0) >= 0.6} />'

content = content.replace(old_conf, new_conf)

with open("apps/web/components/repo/RepoRecoveryPanel.tsx", "w") as f:
    f.write(content)

print("Patched RepoRecoveryPanel.tsx for confidence score")
