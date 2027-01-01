import { cn } from "@/lib/utils";
import { Card } from "@/components/common/Card";
import type { OverviewInsights, Repository } from "@/lib/types";

type Props = {
  repo: Repository;
  /** undefined = still fetching (show skeleton), null = fetch failed/unavailable */
  overviewInsights?: OverviewInsights | null;
  /** true while repo status is non-terminal (connected/indexing/parsing/embedding) */
  isIndexing?: boolean;
};

// ── Shimmer skeleton bar ──────────────────────────────────────────────────────
function ShimmerBar({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "relative h-3.5 rounded-sm overflow-hidden bg-white/[0.04]",
        className
      )}
    >
      <div className="absolute inset-0 animate-shimmer bg-gradient-to-r from-transparent via-white/[0.07] to-transparent bg-[length:200%_100%]" />
    </div>
  );
}

// ── Optimistic label shown while indexing ─────────────────────────────────────
function IndexingLabel({ text }: { text: string }) {
  return (
    <span className="text-[11px] font-medium text-[#71717A]/50 animate-pulse-subtle italic">
      {text}
    </span>
  );
}

// ── Single stat card value ────────────────────────────────────────────────────
function StatValue({
  value,
  skeleton,
  indexingLabel,
  isIndexing,
}: {
  value?: string | null;
  skeleton?: boolean;
  indexingLabel?: string;
  isIndexing?: boolean;
}) {
  if (skeleton) return <ShimmerBar className="w-16 mt-0.5" />;
  if (value) {
    return (
      <div className="text-[14px] font-bold truncate text-[#EDEDED] transition-opacity duration-500 mt-0.5">
        {value}
      </div>
    );
  }
  if (isIndexing && indexingLabel)
    return <IndexingLabel text={indexingLabel} />;
  return (
    <div className="text-[14px] font-bold truncate text-[#71717A]/40 mt-0.5">
      —
    </div>
  );
}

// ── Stat card ─────────────────────────────────────────────────────────────────
function StatCard({
  label,
  value,
  skeleton,
  indexingLabel,
  isIndexing,
}: {
  label: string;
  value?: string | null;
  skeleton?: boolean;
  indexingLabel?: string;
  isIndexing?: boolean;
}) {
  return (
    <Card className="py-3 px-3">
      <div className="text-[9px] font-bold uppercase tracking-widest text-[#71717A]">
        {label}
      </div>
      <StatValue
        value={value}
        skeleton={skeleton}
        indexingLabel={indexingLabel}
        isIndexing={isIndexing}
      />
    </Card>
  );
}

export function RepoSummaryGrid({ repo, overviewInsights, isIndexing }: Props) {
  const sanitizeFramework = (val?: string | null) => {
    if (!val) return null;
    const clean = val
      .replace(/[{}[\]"']/g, "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .join(", ");
    return clean || null;
  };

  const branch = repo.default_branch || null;
  const language = repo.primary_language || null;

  const framework = isIndexing
    ? null
    : overviewInsights?.primaryFramework != null
      ? overviewInsights.primaryFramework
      : sanitizeFramework(repo.framework);

  const status = repo.status || "unknown";

  const repoTotalFiles =
    typeof repo.total_files === "number" ? repo.total_files : null;
  const insightsTotalFiles = overviewInsights?.totalFiles ?? null;
  const resolvedTotalFiles = insightsTotalFiles ?? repoTotalFiles;
  const totalFilesLoading = resolvedTotalFiles === null && !!isIndexing;

  const isDetailedInsightsAvailable =
    overviewInsights?.totalRepositoryFiles !== undefined;
  const totalCount = isDetailedInsightsAvailable
    ? overviewInsights!.totalRepositoryFiles!
    : resolvedTotalFiles || 0;
  const analyzedCount = isDetailedInsightsAvailable
    ? overviewInsights!.analyzedSourceFiles!
    : (insightsTotalFiles ?? totalCount);
  const ignoredCount = isDetailedInsightsAvailable
    ? overviewInsights!.excludedFiles!
    : Math.max(0, totalCount - analyzedCount);

  // Files value: show "analyzed / total" when we have both
  const filesValue =
    resolvedTotalFiles !== null
      ? analyzedCount !== totalCount
        ? `${analyzedCount} / ${totalCount}`
        : String(totalCount)
      : null;

  const architectureLabel =
    !isIndexing && overviewInsights?.architecturePattern
      ? overviewInsights.architecturePattern
          .replace(/_/g, " ")
          .replace(/\b\w/g, (c) => c.toUpperCase())
      : null;

  return (
    <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 xl:grid-cols-6">
      {/* Branch */}
      <StatCard
        label="Branch"
        value={branch}
        isIndexing={isIndexing}
        indexingLabel="Cloning..."
      />

      {/* Language */}
      <StatCard
        label="Language"
        value={language}
        isIndexing={isIndexing}
        indexingLabel="Detecting..."
      />

      {/* Framework */}
      <StatCard
        label="Framework"
        value={framework}
        isIndexing={isIndexing}
        indexingLabel="Analyzing..."
      />

      {/* Architecture */}
      <StatCard
        label="Architecture"
        value={architectureLabel}
        isIndexing={isIndexing}
        indexingLabel="Analyzing..."
      />

      {/* Status */}
      <StatCard label="Status" value={status} />

      {/* Files */}
      <Card className="py-3 px-3">
        <div className="text-[9px] font-bold uppercase tracking-widest text-[#71717A]">
          Files
        </div>
        <StatValue
          value={filesValue}
          skeleton={totalFilesLoading && isIndexing}
          isIndexing={isIndexing}
          indexingLabel="Scanning..."
        />
        {ignoredCount > 0 && resolvedTotalFiles !== null && (
          <div className="text-[9px] text-[#71717A]/50 mt-0.5">
            {ignoredCount} excluded
          </div>
        )}
      </Card>
    </div>
  );
}
