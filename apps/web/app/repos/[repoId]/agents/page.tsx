import { getAgents, runAgents, getRepository, getOverviewInsights } from "@/lib/api";
import { AgentsCommandCenter } from "@/components/repo/AgentsCommandCenter";
import { EmptyState } from "@/components/common/EmptyState";
import { Bot } from "lucide-react";

type Props = { params: Promise<{ repoId: string }> };
export const dynamic = "force-dynamic";

export default async function AgentsPage({ params }: Props) {
  const { repoId } = await params;

  const repo = await getRepository(repoId).catch(() => null);
  const status = (repo?.status ?? "unknown").toLowerCase();
  const isIndexing = !["ready", "failed", "error", "embedded"].includes(status);

  let initialData = await getAgents(repoId).catch(() => null);

  // Auto-trigger on idle + ready repo
  if (
    initialData?.status === "idle" &&
    ["ready", "indexed", "embedded"].includes(status)
  ) {
    try {
      await runAgents(repoId);
      initialData = await getAgents(repoId).catch(() => initialData);
    } catch {
      /* silent — UI handles idle state gracefully */
    }
  }

  // Pull classifier + domain intelligence from overview-insights (no new backend endpoint)
  const insights = await getOverviewInsights(repoId).catch(() => null);
  const classifierData = insights
    ? {
        repoType: insights.repoType ?? null,
        repoTypeConfidence: insights.repoTypeConfidence ?? null,
        domainModules: insights.domainModules ?? [],
        architecturePattern: insights.architecturePattern ?? null,
        architecturePatternConfidence: insights.architecturePatternConfidence ?? null,
        architectureEvidence: insights.architectureEvidence ?? [],
        circularDeps: insights.circularDeps ?? [],
        godModules: insights.godModules ?? [],
      }
    : null;

  if (!initialData && isIndexing) {
    return (
      <div className="mx-auto max-w-2xl py-12">
        <EmptyState
          icon={<Bot size={18} className="text-blue-400 animate-pulse" />}
          title="Analyzing repository…"
          description="AI agents are initializing. Results will appear here automatically."
          steps={[
            {
              text: "Trigger a full analysis from the Overview page",
              href: `/repos/${repoId}`,
            },
          ]}
        />
      </div>
    );
  }

  return (
    <AgentsCommandCenter
      repoId={repoId}
      repoName={
        repo?.name ??
        repo?.repo_url?.split("/").pop() ??
        "Repository"
      }
      initialData={initialData}
      initialClassifierData={classifierData}
    />
  );
}
