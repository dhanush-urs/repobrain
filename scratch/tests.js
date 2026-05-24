const assert = require("assert");

function normalizeAnalysisState(rawStatus, metrics) {
  // QUEUED → CLONING → SCANNING → ANALYZING → FINALIZING → READY
  const status = rawStatus.toLowerCase();
  
  if (status === "failed" || status === "error") return "ERROR";
  if (status === "ready") return "READY";
  
  // Base stage from string
  let stageIndex = 0;
  if (status === "cloning") stageIndex = 1;
  else if (status === "scanning" || status === "indexing") stageIndex = 2;
  else if (status === "parsing" || status === "embedding" || status === "running") stageIndex = 3;
  else if (status === "embedded" || status === "finalizing") stageIndex = 4;
  
  // Promote based on metrics
  if (metrics.embeddings > 0) stageIndex = Math.max(stageIndex, 3); // Must be at least ANALYZING
  else if (metrics.scannedFiles > 0) stageIndex = Math.max(stageIndex, 2); // Must be at least SCANNING
  
  const STAGES = ["QUEUED", "CLONING", "SCANNING", "ANALYZING", "FINALIZING", "READY"];
  return STAGES[stageIndex];
}
console.log("Ready");
