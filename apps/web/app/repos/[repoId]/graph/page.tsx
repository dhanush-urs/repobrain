import { PageHeader } from "@/components/common/PageHeader";
import { RepoSubnav } from "@/components/layout/RepoSubnav";
import { RepoNotReady } from "@/components/repo/RepoNotReady";
import { getKnowledgeGraph, getRepository } from "@/lib/api";
import { GitBranch } from "lucide-react";
import { KnowledgeGraphCanvas } from "@/components/repo/KnowledgeGraphCanvas";
import { getRepoReadiness, isAnalysisReady } from "@/lib/repoReadiness";

type Props = {
  params: Promise<{ repoId: string }>;
  searchParams: Promise<{ view?: string; changed?: string }>;
};

export const dynamic = "force-dynamic";

export default async function RepoGraphPage({ params, searchParams }: Props) {
  const { repoId } = await params;
  const sp = await searchParams;
  const view = (sp.view as "clusters" | "files" | "hotspots" | "impact") || "clusters";
  const changed = sp.changed || "";

  const repo = await getRepository(repoId).catch(() => null);
  const status = repo?.status ?? "unknown";
  const readiness = getRepoReadiness(status);
  const ready = isAnalysisReady(status);

  const graphData = ready ? await getKnowledgeGraph(repoId, {
    view, changed: changed || undefined, max_nodes: 80,
  }).catch(() => ({
    view, repo_id: repoId, nodes: [], edges: [], legend: {},
    total_files: 0, total_resolved_edges: 0, truncated: false,
  } as import("@/lib/types").KnowledgeGraphData)) : null;

  return (
    <div className="space-y-6 pb-8">
      <PageHeader
        title="Knowledge Graph"
        subtitle="Visualize file relationships, module clusters, hotspots, and PR blast radius."
        icon={<GitBranch className="h-5 w-5" />}
        className="mb-0"
      />
      <RepoSubnav repoId={repoId} repoStatus={status} />
      {!ready ? (
        <RepoNotReady repoId={repoId} status={status} readiness={readiness} featureName="Knowledge Graph" />
      ) : (
        <KnowledgeGraphCanvas
          repoId={repoId}
          initialData={graphData!}
          initialView={view}
          initialChanged={changed}
        />
      )}
    </div>
  );
}
