import { getKnowledgeGraph, getExecutionFlow, getRepository } from "@/lib/api";
import { ImpactLayout } from "@/components/repo/ImpactLayout";

import type { SystemSignal } from "@/components/repo/SystemSignals";
import { Suspense } from "react";
import { ContextStrip } from "@/components/common/ContextStrip";
import { Zap } from "lucide-react";

type Props = {
  params: Promise<{ repoId: string }>;
  searchParams: Promise<{
    target?: string;
    source?: string;
    from?: string;
    file?: string;
    node?: string;
  }>;
};

export const dynamic = "force-dynamic";

export default async function RepoImpactPage({ params, searchParams }: Props) {
  const { repoId } = await params;
  const sp = await searchParams;

  const initialTarget = sp.target ?? sp.file ?? "";
  const contextFile = sp.file ?? sp.from ?? null;
  const contextNode = sp.node ?? null;
  const contextSource = sp.source ?? null;

  const subtitle = contextFile
    ? contextNode
      ? `Impact analysis for ${contextNode}() in ${contextFile.split("/").pop()} (from ${contextSource ?? "graph"})`
      : `Impact analysis for ${contextFile.split("/").pop()} (from ${contextSource ?? "graph"})`
    : "Change impact and risk prediction";

  let graphData: any = null;
  let flowData: any = null;
  let repoInfo: any = null;
  try {
    graphData = await getKnowledgeGraph(repoId, {
      view: "clusters",
      max_nodes: 20,
    });
  } catch {
    /* graceful */
  }
  try {
    flowData = await getExecutionFlow(repoId, { mode: "primary", depth: 3 });
  } catch {
    /* graceful */
  }
  try {
    repoInfo = await getRepository(repoId);
  } catch {
    /* graceful */
  }

  const isSparse =
    graphData?.graph_stats?.sparse ??
    (graphData?.total_resolved_edges ?? 0) < 5;
  const nodeCount = Array.isArray(graphData?.nodes)
    ? graphData.nodes.length
    : 0;
  const selectedEntrypoint = flowData?.selected_entrypoint ?? null;
  const flowNodes = flowData?.paths?.[0]?.nodes ?? [];
  const repoStatus = repoInfo?.status ?? "unknown";
  const repoStage = repoInfo?.current_stage ?? "";

  const signals: SystemSignal[] = [
    {
      label: "Graph coverage",
      value:
        nodeCount > 0
          ? isSparse
            ? "Sparse"
            : `${nodeCount} nodes`
          : "Indexing…",
      tone: nodeCount === 0 ? "critical" : isSparse ? "warning" : "success",
    },
    ...(selectedEntrypoint
      ? [
          {
            label: "Entrypoint",
            value:
              typeof selectedEntrypoint === "string"
                ? (selectedEntrypoint.split("/").pop() ?? selectedEntrypoint)
                : selectedEntrypoint,
            tone: "normal" as const,
            href: `/repos/${repoId}/flows?source=impact`,
          },
        ]
      : []),
    ...(flowNodes.length > 0
      ? [
          {
            label: "Flow depth",
            value: `${flowNodes.length} nodes`,
            tone: "normal" as const,
            href: `/repos/${repoId}/flows?source=impact`,
          },
        ]
      : []),
  ];

  const signalHint =
    nodeCount === 0
      ? "Re-index → unlock impact analysis"
      : isSparse
        ? "Re-index → improve analysis accuracy"
        : undefined;
  const signalHintHref = signalHint ? `/repos/${repoId}` : undefined;

  return (
    <>
      <Suspense>
        <ContextStrip repoId={repoId} />
      </Suspense>

      {contextFile && (
        <header className="secondary-focus mb-4">
          <div className="flex items-center gap-3">
            <Zap size={20} className="text-muted shrink-0" />
            <div>
              <h1 className="text-title">Impact</h1>
              <p className="text-body">{subtitle}</p>
            </div>
          </div>
        </header>
      )}

      <ImpactLayout
        repoId={repoId}
        initialTarget={initialTarget}
        signals={signals}
        signalHint={signalHint}
        signalHintHref={signalHintHref}
        repoStatus={repoStatus}
        repoStage={repoStage}
      />
    </>
  );
}
