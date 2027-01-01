import { Suspense } from "react";
import { getKnowledgeGraph, getRepository } from "@/lib/api";
import { GraphClientShell } from "@/components/repo/GraphClientShell";
import { RepoStatusBadge } from "@/components/repo/RepoStatusBadge";
import { SystemSignals } from "@/components/repo/SystemSignals";
import type { SystemSignal } from "@/components/repo/SystemSignals";
import { GitBranch, Loader2 } from "lucide-react";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function RepoGraphPage({ params }: Props) {
  const { repoId } = await params;

  return (
    <Suspense fallback={<GraphSkeleton />}>
      <GraphDataLoader repoId={repoId} />
    </Suspense>
  );
}

function GraphSkeleton() {
  return (
    <div className="flex flex-col items-center justify-center h-full min-h-[420px] gap-5 py-24 text-center select-none">
      <div className="relative">
        <div className="h-14 w-14 rounded-[4px] bg-white/[0.03] border border-border flex items-center justify-center">
          <GitBranch size={22} className="text-muted/40" />
        </div>
        <span className="absolute -top-1 -right-1 flex h-3 w-3">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-indigo-400 opacity-50" />
          <span className="relative inline-flex rounded-full h-3 w-3 bg-indigo-400" />
        </span>
      </div>
      <div className="space-y-2 max-w-xs">
        <p className="text-section font-semibold text-foreground flex items-center justify-center gap-2">
          <Loader2 className="h-4 w-4 animate-spin text-muted" />
          Loading knowledge graph…
        </p>
        <p className="text-body text-muted leading-relaxed">
          Retrieving repository graph topology...
        </p>
      </div>
    </div>
  );
}

async function GraphDataLoader({ repoId }: { repoId: string }) {
  const repo = await getRepository(repoId).catch(() => null);
  const status = (repo?.status ?? "unknown").toLowerCase();

  // Always attempt to fetch graph data — graceful null when unavailable
  const graphData = await getKnowledgeGraph(repoId, {
    view: "files",
    max_nodes: 300,
  }).catch(() => null);

  // No graph data yet — inline progressive state, never redirect
  if (!graphData) {
    const isIndexing = !["ready", "failed", "error"].includes(status);
    return (
      <div className="flex flex-col items-center justify-center h-full min-h-[420px] gap-5 py-24 text-center select-none">
        <div className="relative">
          <div className="h-14 w-14 rounded-[4px] bg-white/[0.03] border border-border flex items-center justify-center">
            <GitBranch size={22} className="text-muted/60" />
          </div>
          {isIndexing && (
            <span className="absolute -top-1 -right-1 flex h-3 w-3">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-50" />
              <span className="relative inline-flex rounded-full h-3 w-3 bg-blue-400" />
            </span>
          )}
        </div>
        <div className="space-y-2 max-w-xs">
          <p className="text-section font-semibold text-foreground">
            {isIndexing
              ? "Building dependency graph…"
              : "No graph data available"}
          </p>
          <p className="text-body text-muted leading-relaxed">
            {isIndexing
              ? "Resolving imports, mapping module boundaries, and identifying high-connectivity nodes. The graph will appear here automatically."
              : "The knowledge graph hasn't been built for this repository yet."}
          </p>
        </div>
        <RepoStatusBadge status={status} />
        {isIndexing && (
          <div className="flex gap-1 mt-1">
            <span
              className="h-1 w-1 rounded-full bg-blue-400/60 animate-pulse"
              style={{ animationDelay: "0ms" }}
            />
            <span
              className="h-1 w-1 rounded-full bg-blue-400/60 animate-pulse"
              style={{ animationDelay: "200ms" }}
            />
            <span
              className="h-1 w-1 rounded-full bg-blue-400/60 animate-pulse"
              style={{ animationDelay: "400ms" }}
            />
          </div>
        )}
      </div>
    );
  }

  const hasNodes =
    Array.isArray(graphData?.nodes) && graphData.nodes.length > 0;
  const safeGraphData = hasNodes
    ? graphData
    : {
        ...graphData,
        nodes: [
          {
            id: "placeholder",
            path: "placeholder",
            label: "No graph data",
            node_type: "placeholder",
            inbound_count: 0,
            outbound_count: 0,
            is_entrypoint: false,
          },
        ],
        edges: [],
      };

  const totalResolved = graphData?.total_resolved_edges ?? 0;
  const isSparse = graphData?.graph_stats?.sparse ?? totalResolved < 5;
  const nodeCount = Array.isArray(graphData?.nodes)
    ? graphData.nodes.length
    : 0;
  const edgeCount = Array.isArray(graphData?.edges)
    ? graphData.edges.length
    : 0;

  const signals: SystemSignal[] = [
    {
      label: "Graph coverage",
      value: isSparse ? "Sparse" : `${nodeCount} nodes`,
      tone: isSparse ? "warning" : "success",
    },
    {
      label: "Edges",
      value: String(edgeCount),
      tone: edgeCount > 0 ? ("muted" as const) : ("warning" as const),
    },
  ];

  const hint = isSparse ? "Re-index → unlock full dependency graph" : undefined;
  const hintHref = isSparse ? `/repos/${repoId}` : undefined;

  return (
    <div className="flex flex-col h-full gap-0">
      <div className="px-4 pt-4 pb-2">
        <SystemSignals signals={signals} hint={hint} hintHref={hintHref} />
      </div>
      <GraphClientShell repoId={repoId} initialData={safeGraphData} />
    </div>
  );
}
