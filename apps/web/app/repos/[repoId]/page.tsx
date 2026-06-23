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
  // REMOVED SSR FETCH: graphData and flowData are now strictly loaded lazily by the client.
  // This prevents the repository page from timing out due to thread pool starvation 
  // or heavy embedding/intelligence generation.

  const isSparse = false;
  const selectedEntrypoint = undefined;
  const flowNodes: any[] = [];
  const flowConfidence = 0;

  const initialSignals: SystemSignal[] = [];

  const initialHint = undefined;
  const initialHintHref = undefined;

  // Best-effort server-side insights fetch — may be null while indexing
  let initialInsights = null;
  // REMOVED SSR FETCH: initialInsights is now strictly loaded lazily by the client
  // for the exact same timeout prevention reasons.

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
