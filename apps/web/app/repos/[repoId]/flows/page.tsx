import { getKnowledgeGraph, getExecutionFlow } from "@/lib/api";
import { FlowCanvas } from "@/components/repo/FlowCanvas";

import { SystemSignals } from "@/components/repo/SystemSignals";
import type { SystemSignal } from "@/components/repo/SystemSignals";
import { Workflow } from "lucide-react";
import { Suspense } from "react";
import { ContextStrip } from "@/components/common/ContextStrip";

type Props = {
  params: Promise<{ repoId: string }>;
  searchParams: Promise<{ mode?: string; query?: string; changed?: string; source?: string; from?: string; file?: string; node?: string }>;
};

export const dynamic = "force-dynamic";

export default async function FlowsPage({ params, searchParams }: Props) {
  const { repoId } = await params;
  const sp = await searchParams;

  const contextFile   = sp.file ?? sp.from ?? null;
  const contextNode   = sp.node ?? null;
  const contextSource = sp.source ?? null;

  const subtitle = contextFile
    ? contextNode
      ? `Tracing execution from ${contextNode}() in ${contextFile.split("/").pop()}`
      : `Tracing execution paths through ${contextFile.split("/").pop()}`
    : "Infer and visualize likely execution paths through the repository.";




  let graphData: any = null;
  let flowData: any = null;
  try { graphData = await getKnowledgeGraph(repoId, { view: "clusters", max_nodes: 20 }); } catch { /* graceful */ }
  try { flowData = await getExecutionFlow(repoId, { mode: "primary", depth: 3 }); } catch { /* graceful */ }

  const isSparse           = graphData?.graph_stats?.sparse ?? (graphData?.total_resolved_edges ?? 0) < 5;
  const nodeCount          = Array.isArray(graphData?.nodes) ? graphData.nodes.length : 0;
  const selectedEntrypoint = flowData?.selected_entrypoint ?? null;
  const flowNodes          = flowData?.paths?.[0]?.nodes ?? [];
  const flowConfidence     = flowData?.summary?.estimated_confidence ?? 0;

  const signals: SystemSignal[] = [
    { label: "Graph coverage", value: nodeCount > 0 ? (isSparse ? "Sparse" : `${nodeCount} nodes`) : "Indexing…", tone: nodeCount === 0 ? "critical" : isSparse ? "warning" : "success" },
    ...(selectedEntrypoint ? [{ label: "Entrypoint", value: selectedEntrypoint.split("/").pop() ?? selectedEntrypoint, tone: "normal" as const }] : []),
    ...(flowNodes.length > 0 ? [{ label: "Flow depth", value: flowConfidence > 0 ? `${flowNodes.length} nodes (${Math.round(flowConfidence * 100)}% confidence)` : `${flowNodes.length} nodes`, tone: "normal" as const }] : []),
  ];

  const signalHint     = nodeCount === 0 ? "Re-index → unlock execution paths" : isSparse ? "Re-index → improve flow coverage" : undefined;
  const signalHintHref = signalHint ? `/repos/${repoId}` : undefined;

  return (
    <div className="space-y-6 pb-8">
      <Suspense><ContextStrip repoId={repoId} /></Suspense>

      <header className="secondary-focus">
        <div className="flex items-center gap-3">
          <Workflow size={20} className="text-muted shrink-0" />
          <div>
            <h1 className="text-title">Execution Map</h1>
            <p className="text-body">{subtitle}</p>
          </div>
        </div>
      </header>

      <SystemSignals signals={signals} hint={signalHint} hintHref={signalHintHref} />

      <FlowCanvas
        repoId={repoId}
        initialMode={(sp.mode as any) || "primary"}
        initialQuery={sp.query || ""}
        initialChanged={sp.changed || ""}
      />
    </div>
  );
}
