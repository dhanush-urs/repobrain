import { OverviewContent } from "@/components/repo/OverviewContent";
import { getRepository, getKnowledgeGraph, getExecutionFlow, getOverviewInsights } from "@/lib/api";
import { Github } from "lucide-react";
import { notFound } from "next/navigation";
import type { SystemSignal } from "@/components/repo/SystemSignals";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";
export const revalidate = 0;

export default async function RepoOverviewPage({ params }: Props) {
  const { repoId } = await params;

  let repo = null;
  try {
    repo = await getRepository(repoId);
  } catch (err) {
    console.error(`[Page] Error loading repo ${repoId}:`, err);
  }

  if (!repo) return notFound();

  const repoName = repo.repo_url?.split("/").pop()?.replace(".git", "") || "Unknown Repository";
  const status = (repo.status ?? "unknown").toLowerCase();
  const isReady = status === "ready";

  // Only fetch enrichment data server-side when already ready.
  // When still indexing the client OverviewContent will poll and hydrate.
  let graphData = null;
  let flowData = null;
  if (isReady) {
    try { graphData = await getKnowledgeGraph(repoId, { view: "clusters", max_nodes: 20 }); } catch { /* graceful */ }
    try { flowData = await getExecutionFlow(repoId, { mode: "primary", depth: 3 }); } catch { /* graceful */ }
  }

  const isSparse = graphData?.graph_stats?.sparse ?? (graphData?.total_resolved_edges ?? 0) < 5;
  const selectedEntrypoint = flowData?.selected_entrypoint;
  const flowNodes = flowData?.paths?.[0]?.nodes?.slice(0, 5) ?? [];
  const flowConfidence = flowData?.summary?.estimated_confidence ?? 0;

  const initialSignals: SystemSignal[] = [
    ...(selectedEntrypoint ? [{
      label: "Entrypoint",
      value: selectedEntrypoint.split("/").pop() ?? selectedEntrypoint,
      tone: "normal" as const,
      href: `/repos/${repoId}/flows?source=overview`,
    }] : []),
    ...(flowNodes.length > 0 ? [{
      label: "Dependency depth",
      value: flowConfidence > 0
        ? `${flowNodes.length} nodes (${Math.round(flowConfidence * 100)}%)`
        : `${flowNodes.length} nodes`,
      tone: "normal" as const,
      href: `/repos/${repoId}/flows?source=overview`,
    }] : []),
  ];

  const initialHint = isSparse && isReady ? "Re-index → unlock full dependency graph" : undefined;
  const initialHintHref = initialHint ? `/repos/${repoId}` : undefined;

  // Best-effort server-side insights fetch — may be null while indexing
  let initialInsights = null;
  try {
    const raw = await getOverviewInsights(repoId);
    if (raw && typeof raw === "object") {
      initialInsights = {
        totalFiles: typeof raw.totalFiles === "number" ? raw.totalFiles : 0,
        primaryFramework: typeof raw.primaryFramework === "string" ? raw.primaryFramework : null,
        architectureMode: typeof raw.architectureMode === "string" ? raw.architectureMode : null,
        languages: Array.isArray(raw.languages) ? raw.languages : [],
        stack:
          raw.stack && typeof raw.stack === "object" && !Array.isArray(raw.stack)
            ? raw.stack
            : {},
        // analysisState must be string | undefined (not null) per OverviewInsights type
        analysisState: typeof raw.analysisState === "string" ? raw.analysisState : undefined,
        analysisComplete: typeof raw.analysisComplete === "boolean" ? raw.analysisComplete : false,
        analysisConfidence: typeof raw.analysisConfidence === "string" ? raw.analysisConfidence as "HIGH" | "MEDIUM" | "LOW" : null,
        intelligenceCompleteness: typeof raw.intelligenceCompleteness === "string" ? raw.intelligenceCompleteness : null,
        repoMode: typeof raw.repoMode === "string" ? raw.repoMode : null,
        framework_state: raw.framework_state ?? null,
        // v11 classification fields
        repoType: raw.repoType ?? null,
        repoTypeConfidence: raw.repoTypeConfidence ?? null,
        domainModules: Array.isArray(raw.domainModules) ? raw.domainModules : [],
        architecturePattern: raw.architecturePattern ?? null,
        architecturePatternConfidence: raw.architecturePatternConfidence ?? null,
        architectureEvidence: Array.isArray(raw.architectureEvidence) ? raw.architectureEvidence : [],
        circularDeps: Array.isArray(raw.circularDeps) ? raw.circularDeps : [],
        godModules: Array.isArray(raw.godModules) ? raw.godModules : [],
      };
    }
  } catch { /* graceful — client will fetch */ }

  return (
    <div className="flex justify-center">
      <div className="w-full max-w-5xl space-y-6 panel-entry">
        {/* Permanent header shell — repo name/URL only. Badge lives in OverviewContent
            so it reflects live polled status rather than stale SSR state. */}
        <header>
          <div className="flex items-center gap-4 min-w-0">
            <div className="h-10 w-10 rounded-[4px] bg-white/[0.03] flex items-center justify-center text-foreground border border-border shrink-0">
              <Github size={20} />
            </div>
            <div className="min-w-0 flex-1">
              <h1 className="text-title truncate">{repoName}</h1>
              <p className="text-meta text-muted font-mono truncate mt-0.5">
                {repo.repo_url || repoName}
              </p>
            </div>
          </div>
        </header>

        {/* Client component handles polling + progressive hydration + live badge */}
        <OverviewContent
          repoId={repoId}
          initialRepo={repo}
          initialInsights={initialInsights}
          initialSignals={initialSignals}
          initialHint={initialHint}
          initialHintHref={initialHintHref}
        />
      </div>
    </div>
  );
}
