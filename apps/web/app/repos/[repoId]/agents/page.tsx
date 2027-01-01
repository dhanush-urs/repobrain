import {
  getAgents,
  runAgents,
  getRepository,
  getOverviewInsights,
} from "@/lib/api";
import AgentsCommandCenterV2 from "@/components/repo/AgentsCommandCenterV2";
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
        architecturePatternConfidence:
          insights.architecturePatternConfidence ?? null,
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

  return <AgentsCommandCenterV2 repoId={repoId} />;
}
