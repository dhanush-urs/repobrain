import re
file_path = "apps/web/components/repo/RepoSummaryGrid.tsx"
with open(file_path, "r") as f:
    content = f.read()

old_framework = """  // Framework: prefer insights (filtered), fallback to raw repo field
  const framework =
    overviewInsights?.primaryFramework != null
      ? overviewInsights.primaryFramework
      : sanitizeFramework(repo.framework);"""

new_framework = """  // Framework: prefer insights (filtered), fallback to raw repo field
  // Prevent early guesses during indexing
  const framework = isIndexing
    ? null
    : (overviewInsights?.primaryFramework != null
      ? overviewInsights.primaryFramework
      : sanitizeFramework(repo.framework));"""

old_arch = """        {/* Architecture Mode — available after analysis */}
        <StatCard
          label="Architecture"
          value={overviewInsights?.architectureMode ? overviewInsights.architectureMode.replace("_", " ").replace(/\\b\\w/g, c => c.toUpperCase()) : null}
          isIndexing={isIndexing}
          indexingLabel="Analyzing..."
        />"""

new_arch = """        {/* Architecture Mode — available after analysis */}
        <StatCard
          label="Architecture"
          value={!isIndexing && overviewInsights?.architectureMode ? overviewInsights.architectureMode.replace("_", " ").replace(/\\b\\w/g, c => c.toUpperCase()) : null}
          isIndexing={isIndexing}
          indexingLabel="Analyzing..."
        />"""

if old_framework in content and old_arch in content:
    content = content.replace(old_framework, new_framework)
    content = content.replace(old_arch, new_arch)
    with open(file_path, "w") as f:
        f.write(content)
    print("Done patching Grid")
else:
    print("Could not patch Grid")
