"use client";

import { useState, useEffect, useRef } from "react";
import { RepoSummaryGrid } from "@/components/repo/RepoSummaryGrid";
import { SystemSignals } from "@/components/repo/SystemSignals";
import type { SystemSignal } from "@/components/repo/SystemSignals";
import { LanguageDistributionChart } from "@/components/repo/LanguageDistributionChart";
import { StackDetectionSection } from "@/components/repo/StackDetectionSection";
import { RepoRecoveryPanel } from "@/components/repo/RepoRecoveryPanel";
import { RepoStatusBadge } from "@/components/repo/RepoStatusBadge";
import { RepoObservabilityDashboard } from "@/components/repo/RepoObservabilityDashboard";
import { PipelineTimeline } from "@/components/repo/PipelineTimeline";
import { ContributionHistoryChart } from "@/components/repo/ContributionHistoryChart";
import { RepoIntelligenceCard } from "@/components/repo/RepoIntelligenceCard";
import { ErrorBoundary } from "@/components/common/ErrorBoundary";
import type { Repository, OverviewInsights } from "@/lib/types";
function deepFreeze<T extends object>(obj: T): T {
  Object.keys(obj).forEach((prop) => {
    const val = (obj as any)[prop];
    if (val && typeof val === "object" && !Object.isFrozen(val)) {
      deepFreeze(val);
    }
  });
  return Object.freeze(obj);
}


const POLL_INTERVAL_MS = 4_000;
const TERMINAL_STATUSES = new Set(["ready", "failed", "error", "embedded"]);
// "retrying" is not terminal (auto-retry in progress) but warrants a slower
// poll cadence — the healer backoff is 10–90s, so 15s poll is sufficient.
const SLOW_POLL_STATUSES = new Set(["retrying"]);

type Props = {
  repoId: string;
  initialRepo: Repository;
  initialInsights: OverviewInsights | null;
  initialSignals: SystemSignal[];
  initialHint?: string;
  initialHintHref?: string;
};

function normalizeInsights(raw: any): OverviewInsights | null {
  if (!raw || typeof raw !== "object") return null;
  return {
    totalFiles: typeof raw.totalFiles === "number" ? raw.totalFiles : 0,
    primaryFramework: typeof raw.primaryFramework === "string" ? raw.primaryFramework : null,
    architectureMode: typeof raw.architectureMode === "string" ? raw.architectureMode : null,
    analysisConfidence: typeof raw.analysisConfidence === "string" ? raw.analysisConfidence : null,
    languages: Array.isArray(raw.languages) ? raw.languages : [],
    stack:
      raw.stack && typeof raw.stack === "object" && !Array.isArray(raw.stack)
        ? raw.stack
        : {},
    analysisState: typeof raw.analysisState === "string" ? raw.analysisState : "UNKNOWN",
    analysisComplete: !!raw.analysisComplete,
    analysisCompletedAt: typeof raw.analysisCompletedAt === "string" ? raw.analysisCompletedAt : null,
    repoMode: typeof raw.repoMode === "string" ? raw.repoMode : null,
    intelligenceCompleteness: typeof raw.intelligenceCompleteness === "string" ? raw.intelligenceCompleteness : null,
    framework_state: raw.framework_state,
    // Classification intelligence pass-through
    repoType: raw.repoType ?? null,
    repoTypeConfidence: raw.repoTypeConfidence ?? null,
    domainModules: Array.isArray(raw.domainModules) ? raw.domainModules : [],
    architecturePattern: raw.architecturePattern ?? null,
    architecturePatternConfidence: raw.architecturePatternConfidence ?? null,
    architectureEvidence: Array.isArray(raw.architectureEvidence) ? raw.architectureEvidence : [],
    circularDeps: Array.isArray(raw.circularDeps) ? raw.circularDeps : [],
    godModules: Array.isArray(raw.godModules) ? raw.godModules : [],
  };
}

function normalizeAnalysisState(rawStatus: string, insights: OverviewInsights | null): string {
  const s = rawStatus.toLowerCase();
  if (s === "failed" || s === "error" || s.includes("error")) return "ERROR";
  // Both ready and embedded mean fully processed — show READY
  if (s === "ready" || s === "embedded") return "READY";

  let stageIndex = 0;
  if (s === "cloning") stageIndex = 1;
  else if (["scanning", "indexed", "indexing"].includes(s)) stageIndex = 2;
  else if (["parsing", "classifying", "ingesting"].includes(s) || s === "parsed") stageIndex = 3;
  else if (["embedding", "finalizing"].includes(s)) stageIndex = 4;
  else if (s === "running") stageIndex = 1;

  const STAGES = ["QUEUED", "CLONING", "SCANNING", "PARSING", "EMBEDDING", "READY"];
  return STAGES[stageIndex] || "UNKNOWN";
}

function useActiveTimer(startTime?: string | null, isRunning?: boolean) {
  const [elapsed, setElapsed] = useState("");
  
  useEffect(() => {
    if (!startTime) {
      setElapsed("");
      return;
    }
    const startTs = new Date(startTime).getTime();
    
    const tick = () => {
      const diff = Math.max(0, Date.now() - startTs);
      const mins = Math.floor(diff / 60000);
      const secs = Math.floor((diff % 60000) / 1000);
      setElapsed(`${mins}m ${secs}s`);
    };
    
    tick(); // Initial
    if (!isRunning) return;
    
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [startTime, isRunning]);
  
  return elapsed;
}

export function OverviewContent({
  repoId,
  initialRepo,
  initialInsights,
  initialSignals,
  initialHint,
  initialHintHref,
}: Props) {
  const [repo, setRepo] = useState<Repository>(initialRepo);
  const [insights, setInsights] = useState<OverviewInsights | null>(initialInsights);
  const mountedRef = useRef(true);
  const seqIdRef = useRef<number>(0);

  const currentStatus = (repo.status ?? "unknown").toLowerCase();
  const isIndexing = !TERMINAL_STATUSES.has(currentStatus);
  const isFailed = currentStatus === "failed" || currentStatus === "error";

  // Isolate state on rapid repo switching
  useEffect(() => {
    setRepo(initialRepo);
    setInsights(initialInsights);
    seqIdRef.current = 0; // Reset on repo change
  }, [repoId, initialRepo, initialInsights]);

  useEffect(() => {
    let timeoutId: ReturnType<typeof setTimeout>;
    mountedRef.current = true;

    const runPoll = async () => {
      if (!mountedRef.current) return;

      const currentSeqId = ++seqIdRef.current;
      let newStatus = currentStatus;
      let newRepoData = repo;

      try {
        const repoRes = await fetch(`/api/v1/repos/${repoId}`, { cache: "no-store" });
        if (repoRes.ok && mountedRef.current) {
          const data: Repository = await repoRes.json();
          // Reject stale snapshots from out-of-order network responses
          if (currentSeqId >= seqIdRef.current) {
            setRepo(data);
            newRepoData = data;
            newStatus = (data?.status ?? "").toLowerCase();
          }
        }
      } catch {}

      try {
        const insRes = await fetch(`/api/v1/repos/${repoId}/overview-insights`, { cache: "no-store" });
        if (insRes.ok && mountedRef.current) {
          const raw = await insRes.json();
          const normalized = normalizeInsights(raw);
          if (normalized && currentSeqId >= seqIdRef.current) {
            // Guarantee monotonic analysisState
            normalized.analysisState = normalizeAnalysisState(newStatus, normalized);
            
            // Reject caching partial payloads while indexing unless already ready
            if (isIndexing && normalized.analysisState !== "READY") {
              // But keep the metrics if they are monotonic
              setInsights(prev => {
                if (!prev) return normalized;
                // Merge safely to prevent regressions
                return {
                  ...normalized,
                  totalFiles: Math.max(prev.totalFiles || 0, normalized.totalFiles || 0)
                };
              });
            } else {
              if (process.env.NODE_ENV === "development") deepFreeze(normalized);
              setInsights(normalized);
            }
          }
        }
      } catch {}

      if (!mountedRef.current || TERMINAL_STATUSES.has(newStatus)) return;

      const nextInterval = SLOW_POLL_STATUSES.has(newStatus) ? 15_000 : POLL_INTERVAL_MS;
      timeoutId = setTimeout(runPoll, nextInterval);
    };

    if (!isIndexing) {
      const needsInsightsRefresh =
        !insights || insights.totalFiles === 0 || Object.keys(insights.stack).length === 0;
      if (needsInsightsRefresh) {
        const currentSeqId = ++seqIdRef.current;
        fetch(`/api/v1/repos/${repoId}/overview-insights`, { cache: "no-store" })
          .then((r) => r.ok ? r.json() : null)
          .then((raw) => {
            if (raw && mountedRef.current && currentSeqId >= seqIdRef.current) {
              const normalized = normalizeInsights(raw);
              if (normalized) {
                normalized.analysisState = normalizeAnalysisState(currentStatus, normalized);
                if (process.env.NODE_ENV === "development") deepFreeze(normalized);
                setInsights(normalized);
              }
            }
          })
          .catch(() => {});
      }
    } else {
      timeoutId = setTimeout(runPoll, POLL_INTERVAL_MS);
    }

    // One-shot repo refresh to catch stale SSR status
    fetch(`/api/v1/repos/${repoId}`, { cache: "no-store" })
      .then((r) => r.ok ? r.json() : null)
      .then((data) => { if (data && mountedRef.current) setRepo(data); })
      .catch(() => {});

    return () => {
      mountedRef.current = false;
      clearTimeout(timeoutId);
    };
  }, [repoId, isIndexing]);


  const timerElapsed = useActiveTimer(repo.created_at, isIndexing);

  // Use the monotonic analysisState directly
  const isAnalysisReady = insights?.analysisState === "READY";
  const architectureReady = isAnalysisReady && insights?.analysisComplete === true;
  // Show data whenever we actually have it — don't gate on READY for language/stack
  const hasLanguageData = (insights?.languages?.length ?? 0) > 0;
  const hasStackData = Object.keys(insights?.stack ?? {}).length > 0;
  const showSkeletons = !architectureReady && !hasLanguageData && !hasStackData;
  // For language chart specifically — show if data exists regardless of READY state
  const showLanguageSkeleton = !hasLanguageData;
  // For stack specifically — show if data exists regardless of READY state
  const showStackSkeleton = !hasStackData;

  return (
    <>
      {/* Confidence Metadata Chips */}
      {architectureReady && insights && (
        <div className="flex items-center gap-2 mb-4">
          {insights.repoMode && (
            <span className="inline-flex items-center rounded border border-info/20 bg-info/5 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-info">
              {insights.repoMode.replace("_", " ")}
            </span>
          )}
          {insights.analysisConfidence && (
            <span
              className="inline-flex items-center gap-1 rounded border border-success/20 bg-success/5 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-success cursor-help"
              title={
                insights.analysisConfidence === "HIGH"
                  ? "High Confidence: 70%+ files analyzed, symbols and dependency edges present."
                  : insights.analysisConfidence === "MEDIUM"
                  ? "Medium Confidence: Some files analyzed. Full re-index may improve accuracy."
                  : "Low Confidence: Minimal analysis completed. Re-index for better results."
              }
            >
              {insights.analysisConfidence} CONFIDENCE
              <svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" className="opacity-60"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg>
            </span>
          )}
          {insights.intelligenceCompleteness === "PARTIAL INDEX" && (insights.analysisState === "READY" || insights.analysisState === "ERROR") && (
            <span className="inline-flex items-center rounded border border-warning/20 bg-warning/5 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-warning">
              {insights.intelligenceCompleteness}
            </span>
          )}
        </div>
      )}

      {/* Live status badge and active timer — reads from polled repo state, never stale */}
      <div className="flex items-center justify-end gap-3 -mt-1 mb-1">
        {timerElapsed && isIndexing && (
          <span className="text-[11px] font-mono text-muted/80 flex items-center gap-1.5 animate-pulse-subtle">
            <span className="h-1.5 w-1.5 rounded-full bg-blue-400" />
            {timerElapsed} elapsed
          </span>
        )}
        <RepoStatusBadge status={currentStatus} />
      </div>

      <PipelineTimeline repoId={repoId} />

      {initialSignals.length > 0 && (
        <SystemSignals
          signals={initialSignals}
          hint={initialHint}
          hintHref={initialHintHref}
        />
      )}

      {isFailed && (
        <section>
          <RepoRecoveryPanel repoId={repoId} repoStatus={repo.status} isPartial={repo.indexing_mode === "partial"} autoHeal={true} />
        </section>
      )}

      <section>
        <ErrorBoundary fallbackMessage="Summary cards failed to render.">
          <RepoSummaryGrid repo={repo} overviewInsights={insights} isIndexing={isIndexing} />
        </ErrorBoundary>
      </section>

      <section>
        <ErrorBoundary fallbackMessage="Repository intelligence failed to render.">
          <RepoIntelligenceCard
            insights={showSkeletons ? null : (insights ?? null)}
            isLoading={showSkeletons}
          />
        </ErrorBoundary>
      </section>

      <section>
        <ErrorBoundary fallbackMessage="Language chart failed to render.">
          <LanguageDistributionChart languages={showLanguageSkeleton ? undefined : (insights?.languages ?? [])} />
        </ErrorBoundary>
      </section>

      <section>
        <ErrorBoundary fallbackMessage="Observability dashboard failed to render.">
          <RepoObservabilityDashboard repo={repo} />
        </ErrorBoundary>
      </section>

      <section>
        <ErrorBoundary fallbackMessage="Stack detection failed to render.">
          <StackDetectionSection stack={showStackSkeleton ? undefined : (insights?.stack ?? {})} analysisConfidence={insights?.analysisConfidence} framework_state={insights?.framework_state} />
        </ErrorBoundary>
      </section>

      {repo.repo_url && (
        <section>
          <ErrorBoundary fallbackMessage="Contribution history failed to render.">
            <ContributionHistoryChart repoUrl={repo.repo_url} />
          </ErrorBoundary>
        </section>
      )}
    </>
  );
}
