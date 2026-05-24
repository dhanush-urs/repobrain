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
        "relative h-4 rounded-sm overflow-hidden bg-white/[0.04]",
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
    <span className="text-[12px] font-medium text-muted/50 animate-pulse-subtle italic">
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
  if (skeleton) return <ShimmerBar className="w-20 mt-0.5" />;
  if (value) {
    return (
      <div className="text-body font-bold truncate transition-opacity duration-500">
        {value}
      </div>
    );
  }
  if (isIndexing && indexingLabel) return <IndexingLabel text={indexingLabel} />;
  return <div className="text-body font-bold truncate text-muted/40">—</div>;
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
    <Card>
      <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-1.5">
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
    const clean = val.replace(/[{}[\]"']/g, "").split(",").map((s) => s.trim()).filter(Boolean).join(", ");
    return clean || null;
  };

  // Branch: always available immediately from the repo object
  const branch = repo.default_branch || null;

  // Language: from repo object (fast path) or null while detecting
  const language = repo.primary_language || null;

  // Framework: prefer insights (filtered), fallback to raw repo field
  // Prevent early guesses during indexing
  const framework = isIndexing
    ? null
    : (overviewInsights?.primaryFramework != null
      ? overviewInsights.primaryFramework
      : sanitizeFramework(repo.framework));

  // Status: always available
  const status = repo.status || "unknown";

  // Total files: use repo.total_files as fast path (persisted after ingest stage),
  // fall back to insights if available, show skeleton while indexing and unknown
  const repoTotalFiles = typeof repo.total_files === "number" ? repo.total_files : null;
  const insightsTotalFiles = overviewInsights?.totalFiles ?? null;
  const resolvedTotalFiles = insightsTotalFiles ?? repoTotalFiles;

  const totalFilesLoading = resolvedTotalFiles === null && isIndexing;
  
  // Explicit semantics from the insights engine:
  const isDetailedInsightsAvailable = overviewInsights?.totalRepositoryFiles !== undefined;
  
  const totalCount = isDetailedInsightsAvailable ? overviewInsights!.totalRepositoryFiles! : (resolvedTotalFiles || 0);
  const analyzedCount = isDetailedInsightsAvailable ? overviewInsights!.analyzedSourceFiles! : (insightsTotalFiles ?? totalCount);
  const ignoredCount = isDetailedInsightsAvailable ? overviewInsights!.excludedFiles! : Math.max(0, totalCount - analyzedCount);
  
  const totalFilesValue = resolvedTotalFiles !== null ? String(totalCount) : null;


  const languages = repo.languages_used ?? [];

  return (
    <div className="space-y-3">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-6">
        {/* Branch — immediate */}
        <StatCard
          label="Branch"
          value={branch}
          isIndexing={isIndexing}
          indexingLabel="Cloning..."
        />

        {/* Language — available after parsing */}
        <StatCard
          label="Language"
          value={language}
          isIndexing={isIndexing}
          indexingLabel="Detecting..."
        />

        {/* Framework — available after analysis */}
        <StatCard
          label="Framework"
          value={framework}
          isIndexing={isIndexing}
          indexingLabel="Analyzing..."
        />

        {/* Architecture Mode — available after analysis */}
        <StatCard
          label="Architecture"
          value={!isIndexing && overviewInsights?.architectureMode ? overviewInsights.architectureMode.replace("_", " ").replace(/\b\w/g, c => c.toUpperCase()) : null}
          isIndexing={isIndexing}
          indexingLabel="Analyzing..."
        />

        {/* Status — always shown */}
        <StatCard label="Status" value={status} />

        {/* Total Files Breakdown */}
        <Card className="col-span-full xl:col-span-1">
          <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-1.5">
            Files
          </div>
          <div className="flex flex-col gap-1">
            <StatValue
              value={totalFilesValue}
              skeleton={totalFilesLoading && isIndexing}
              isIndexing={isIndexing}
              indexingLabel="Scanning..."
            />
            {resolvedTotalFiles !== null && (
              <div className="text-[10px] text-muted/50 font-medium">
                {analyzedCount} analyzed
                {ignoredCount > 0 && <span className="ml-1 text-slate-500">· {ignoredCount} ignored/binary</span>}
              </div>
            )}
          </div>
        </Card>
      </div>

      {/* Languages bar — only when data available */}
      {languages.length > 0 && (
        <Card>
          <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-3">
            Languages
          </div>
          <div className="flex flex-wrap gap-1.5">
            {languages.map((lang) => (
              <span
                key={lang}
                className="rounded-full bg-accent/20 border border-border/40 px-2 py-0.5 text-[11px] font-medium text-secondary"
              >
                {lang}
              </span>
            ))}
          </div>
        </Card>
      )}

      {/* Indexing progress hint — subtle, non-blocking */}
      {isIndexing && (
        <div className="flex items-center gap-2 px-1">
          <div className="flex gap-0.5">
            <span className="h-1 w-1 rounded-full bg-blue-400 animate-pulse" style={{ animationDelay: "0ms" }} />
            <span className="h-1 w-1 rounded-full bg-blue-400 animate-pulse" style={{ animationDelay: "200ms" }} />
            <span className="h-1 w-1 rounded-full bg-blue-400 animate-pulse" style={{ animationDelay: "400ms" }} />
          </div>
          <span className="text-[11px] text-muted/50 font-medium">
            Analysis in progress — cards will update automatically
          </span>
        </div>
      )}
    </div>
  );
}
