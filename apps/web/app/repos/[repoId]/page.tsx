import { OverviewContent } from "@/components/repo/OverviewContent";
import { getOverviewInsights, getRepository } from "@/lib/api";
import { Github, GitBranch } from "lucide-react";
import { notFound } from "next/navigation";
import type { SystemSignal } from "@/components/repo/SystemSignals";
import { RepoStatusBadge } from "@/components/repo/RepoStatusBadge";
import { RepoActions } from "@/components/repo/RepoActions";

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

  const initialInsights =
    (repo.status || "").toLowerCase() === "ready"
      ? await getOverviewInsights(repoId).catch(() => null)
      : null;

  const repoName =
    repo.repo_url?.split("/").pop()?.replace(".git", "") ||
    "Unknown Repository";

  // Strip protocol and .git suffix for a clean display URL
  const displayUrl = (repo.repo_url || "")
    .replace(/^https?:\/\//, "")
    .replace(/\.git$/, "");

  const initialSignals: SystemSignal[] = [];

  return (
    <div className="flex justify-center">
      <div className="w-full max-w-5xl space-y-4 panel-entry">
        {/* ── Repository Header ─────────────────────────────────────────── */}
        {/* Compact: icon · name · URL (left) · branch chip · status (right) */}
        <header className="surface-flat rounded-lg px-4 py-3">
          <div className="flex items-center justify-between gap-4 min-w-0">
            {/* Left: GitHub icon + repo name + URL */}
            <div className="flex items-center gap-3 min-w-0">
              <div className="h-9 w-9 rounded-[4px] bg-white/[0.04] flex items-center justify-center border border-border shrink-0">
                <Github size={18} className="text-[#A1A1AA]" />
              </div>
              <div className="min-w-0">
                <h1 className="text-[15px] font-semibold text-[#EDEDED] truncate leading-tight">
                  {repoName}
                </h1>
                <p className="text-[11px] text-[#71717A] font-mono truncate mt-0.5">
                  {displayUrl}
                </p>
              </div>
            </div>

            {/* Right: branch + live status badge */}
            {/* Note: status badge here is SSR-only and may be stale.
                OverviewContent will show a live-polled badge inside the page body. */}
            <div className="flex items-center gap-2 shrink-0">
              {repo.default_branch && (
                <span className="inline-flex items-center gap-1 rounded border border-border/60 bg-white/[0.03] px-2 py-0.5 text-[10px] font-mono text-[#A1A1AA]">
                  <GitBranch size={9} className="text-[#71717A]" />
                  {repo.default_branch}
                </span>
              )}
              <RepoStatusBadge status={repo.status} />
            </div>
          </div>
        </header>

        {/* Client component — handles polling, progressive hydration, live badge */}
        <OverviewContent
          repoId={repoId}
          initialRepo={repo}
          initialInsights={initialInsights}
          initialSignals={initialSignals}
        />

        {/* Repository management & safe deletion */}
        <RepoActions repoId={repoId} initialStatus={repo.status} />
      </div>
    </div>
  );
}
