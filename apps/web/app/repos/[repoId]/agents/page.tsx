import { getAgents, runAgents, getRepository, getKnowledgeGraph, getExecutionFlow } from "@/lib/api";
import { AgentsPoller } from "@/components/repo/AgentsPoller";
import type { SystemSignal } from "@/components/repo/SystemSignals";
import { EmptyState } from "@/components/common/EmptyState";
import { Bot } from "lucide-react";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function AgentsPage({ params }: Props) {
  const { repoId } = await params;

  const repo = await getRepository(repoId).catch(() => null);
  const status = (repo?.status ?? "unknown").toLowerCase();
  const isIndexing = !["ready", "failed", "error", "embedded"].includes(status);

  let initialResult = await getAgents(repoId).catch(() => null);

  // If agents haven't run yet and repo is ready, trigger a run automatically
  if (
    initialResult &&
    initialResult.status === "idle" &&
    repo &&
    ["ready", "indexed", "embedded"].includes(status)
  ) {
    try {
      await runAgents(repoId);
      // Re-fetch — the background thread may have produced a result immediately
      initialResult = await getAgents(repoId).catch(() => initialResult);
    } catch {
      // If trigger fails, just show the idle state — AgentsLayout handles this
    }
  }

  if (!initialResult) {
    const title = isIndexing ? "Analyzing repository…" : "No agent data yet";
    const description = isIndexing
      ? "AI agents are running architecture, flow, risk, and test diagnostics. Results will appear here automatically."
      : "Agent diagnostics haven't run for this repository yet.";
    return (
      <div className="mx-auto max-w-2xl py-12">
        <EmptyState
          icon={
            <Bot
              size={18}
              className={isIndexing ? "text-blue-400 animate-pulse" : "opacity-40"}
            />
          }
          title={title}
          description={description}
          steps={[
            { text: "Trigger a full analysis from the Overview page", href: `/repos/${repoId}` },
            { text: "Ensure the repository is fully indexed before running agents" },
            { text: "Check refresh logs if analysis has run before", href: `/repos/${repoId}/refresh-jobs` },
          ]}
        />
      </div>
    );
  }

  let graphData: any = null;
  let flowData: any = null;
  try { graphData = await getKnowledgeGraph(repoId, { view: "clusters", max_nodes: 20 }); } catch { /* graceful */ }
  try { flowData = await getExecutionFlow(repoId, { mode: "primary", depth: 3 }); } catch { /* graceful */ }

  const isSparse           = graphData?.graph_stats?.sparse ?? (graphData?.total_resolved_edges ?? 0) < 5;
  const nodeCount          = Array.isArray(graphData?.nodes) ? graphData.nodes.length : 0;
  const selectedEntrypoint = flowData?.selected_entrypoint ?? null;
  const flowNodes          = flowData?.paths?.[0]?.nodes ?? [];

  const signals: SystemSignal[] = [
    { label: "Graph coverage", value: nodeCount > 0 ? (isSparse ? "Sparse" : `${nodeCount} nodes`) : "Indexing…", tone: nodeCount === 0 ? "critical" : isSparse ? "warning" : "success" },
    ...(selectedEntrypoint ? [{ label: "Entrypoint", value: selectedEntrypoint.split("/").pop() ?? selectedEntrypoint, tone: "normal" as const, href: `/repos/${repoId}/flows?source=agents` }] : []),
    ...(flowNodes.length > 0 ? [{ label: "Flow depth", value: `${flowNodes.length} nodes`, tone: "normal" as const, href: `/repos/${repoId}/flows?source=agents` }] : []),
  ];

  const signalHint     = nodeCount === 0 ? "Re-index → unlock agent diagnostics" : isSparse ? "Re-index → improve analysis coverage" : undefined;
  const signalHintHref = signalHint ? `/repos/${repoId}` : undefined;

  return (
    <AgentsPoller
      repoId={repoId}
      initialData={initialResult}
      signals={signals}
      signalHint={signalHint}
      signalHintHref={signalHintHref}
    />
  );
}
