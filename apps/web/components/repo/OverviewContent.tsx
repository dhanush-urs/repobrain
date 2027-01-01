"use client";

import { useState, useEffect, useRef } from "react";
import { RepoSummaryGrid } from "@/components/repo/RepoSummaryGrid";
import { SystemSignals } from "@/components/repo/SystemSignals";
import type { SystemSignal } from "@/components/repo/SystemSignals";
import { LanguageDistributionChart } from "@/components/repo/LanguageDistributionChart";
import { StackDetectionSection } from "@/components/repo/StackDetectionSection";
import { RepoRecoveryPanel } from "@/components/repo/RepoRecoveryPanel";
import { PipelineTimeline } from "@/components/repo/PipelineTimeline";
import { ContributionHistoryChart } from "@/components/repo/ContributionHistoryChart";
import { RepoIntelligenceCard } from "@/components/repo/RepoIntelligenceCard";
import { ErrorBoundary } from "@/components/common/ErrorBoundary";
import type { Repository, OverviewInsights } from "@/lib/types";

// ── Deep-freeze helper (dev-only) ─────────────────────────────────────────────
function deepFreeze<T extends object>(obj: T): T {
  Object.keys(obj).forEach((prop) => {
    const val = (obj as any)[prop];
    if (val && typeof val === "object" && !Object.isFrozen(val))
      deepFreeze(val);
  });
  return Object.freeze(obj);
}

const POLL_INTERVAL_MS = 4_000;
const TERMINAL_STATUSES = new Set(["ready", "failed", "error", "embedded"]);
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
    totalRepositoryFiles: raw.totalRepositoryFiles,
    analyzedSourceFiles: raw.analyzedSourceFiles,
    excludedFiles: raw.excludedFiles,
    failedFiles: raw.failedFiles ?? 0,
    excludedFilesDetails: Array.isArray(raw.excludedFilesDetails)
      ? raw.excludedFilesDetails
      : [],
    primaryFramework:
      typeof raw.primaryFramework === "string" ? raw.primaryFramework : null,
    architectureMode:
      typeof raw.architectureMode === "string" ? raw.architectureMode : null,
    analysisConfidence:
      typeof raw.analysisConfidence === "string"
        ? raw.analysisConfidence
        : null,
    languages: Array.isArray(raw.languages) ? raw.languages : [],
    stack:
      raw.stack && typeof raw.stack === "object" && !Array.isArray(raw.stack)
        ? raw.stack
        : {},
    analysisState:
      typeof raw.analysisState === "string" ? raw.analysisState : "UNKNOWN",
    analysisComplete: !!raw.analysisComplete,
    analysisCompletedAt:
      typeof raw.analysisCompletedAt === "string"
        ? raw.analysisCompletedAt
        : null,
    repoMode: typeof raw.repoMode === "string" ? raw.repoMode : null,
    intelligenceCompleteness:
      typeof raw.intelligenceCompleteness === "string"
        ? raw.intelligenceCompleteness
        : null,
    framework_state: raw.framework_state,
    repoType: raw.repoType ?? null,
    repoTypeConfidence: raw.repoTypeConfidence ?? null,
    domainModules: Array.isArray(raw.domainModules) ? raw.domainModules : [],
    architecturePattern: raw.architecturePattern ?? null,
    architecturePatternConfidence: raw.architecturePatternConfidence ?? null,
    architectureEvidence: Array.isArray(raw.architectureEvidence)
      ? raw.architectureEvidence
      : [],
    circularDeps: Array.isArray(raw.circularDeps) ? raw.circularDeps : [],
    godModules: Array.isArray(raw.godModules) ? raw.godModules : [],
  };
}

function normalizeAnalysisState(
  rawStatus: string,
  insights: OverviewInsights | null
): string {
  const s = rawStatus.toLowerCase();
  if (s === "failed" || s === "error" || s.includes("error")) return "ERROR";
  if (s === "ready") return "READY";
  if (s === "embedded") return "EMBEDDED";
  let stageIndex = 0;
  if (s === "cloning") stageIndex = 1;
  else if (["scanning", "indexed", "indexing"].includes(s)) stageIndex = 2;
  else if (
    ["parsing", "classifying", "ingesting"].includes(s) ||
    s === "parsed"
  )
    stageIndex = 3;
  else if (["embedding", "finalizing", "indexing_graph"].includes(s))
    stageIndex = 4;
  else if (s === "running") stageIndex = 1;
  const STAGES = [
    "QUEUED",
    "CLONING",
    "SCANNING",
    "PARSING",
    "EMBEDDING",
    "READY",
  ];
  return STAGES[stageIndex] || "UNKNOWN";
}

// ── Language pills derived from insights.languages (same source as chart) ─────
function LanguagePills({
  languages,
}: {
  languages: Array<{ name: string; count: number }>;
}) {
  if (!languages.length) return null;

  // Assign a subtle accent per language (deterministic, index-based)
  const PILL_COLORS = [
    "bg-[#3B82F6]/10 border-[#3B82F6]/20 text-[#3B82F6]/80",
    "bg-[#22C55E]/10 border-[#22C55E]/20 text-[#22C55E]/80",
    "bg-[#F59E0B]/10 border-[#F59E0B]/20 text-[#F59E0B]/80",
    "bg-[#8B5CF6]/10 border-[#8B5CF6]/20 text-[#8B5CF6]/80",
    "bg-[#EC4899]/10 border-[#EC4899]/20 text-[#EC4899]/80",
    "bg-[#14B8A6]/10 border-[#14B8A6]/20 text-[#14B8A6]/80",
    "bg-white/[0.04] border-[#1C1C1F] text-[#A1A1AA]",
  ];

  const totalFiles = languages.reduce((s, l) => s + l.count, 0);

  return (
    <div className="surface-flat rounded-lg px-4 py-3">
      <div className="flex items-center justify-between mb-2.5">
        <span className="text-[9px] font-bold uppercase tracking-widest text-[#71717A]">
          Languages
        </span>
        <span className="text-[9px] text-[#71717A]">
          {languages.length} detected
        </span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {languages.map((lang, i) => {
          const pct =
            totalFiles > 0 ? Math.round((lang.count / totalFiles) * 100) : 0;
          return (
            <span
              key={lang.name}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${
                PILL_COLORS[i % PILL_COLORS.length]
              }`}
              title={`${lang.count} files · ${pct}%`}
            >
              {lang.name}
              <span className="opacity-60 text-[9px]">{pct}%</span>
            </span>
          );
        })}
      </div>
    </div>
  );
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
  const [insights, setInsights] = useState<OverviewInsights | null>(
    initialInsights
  );
  const mountedRef = useRef(true);
  const seqIdRef = useRef<number>(0);

  const currentStatus = (repo.status ?? "unknown").toLowerCase();
  const isIndexing = !TERMINAL_STATUSES.has(currentStatus);
  const isFailed = currentStatus === "failed" || currentStatus === "error";

  // Isolate state on rapid repo switching
  useEffect(() => {
    setRepo(initialRepo);
    setInsights(initialInsights);
    seqIdRef.current = 0;
  }, [repoId, initialRepo, initialInsights]);

  // ── Polling loop ─────────────────────────────────────────────────────────────
  useEffect(() => {
    let timeoutId: ReturnType<typeof setTimeout>;
    mountedRef.current = true;

    const runPoll = async () => {
      if (!mountedRef.current) return;
      const currentSeqId = ++seqIdRef.current;
      let newStatus = currentStatus;

      try {
        const repoRes = await fetch(`/api/v1/repos/${repoId}`, {
          cache: "no-store",
        });
        if (repoRes.ok && mountedRef.current) {
          const data: Repository = await repoRes.json();
          if (currentSeqId >= seqIdRef.current) {
            setRepo(data);
            newStatus = (data?.status ?? "").toLowerCase();
          }
        }
      } catch {}

      try {
        const insRes = await fetch(
          `/api/v1/repos/${repoId}/overview-insights`,
          { cache: "no-store" }
        );
        if (insRes.ok && mountedRef.current) {
          const raw = await insRes.json();
          const normalized = normalizeInsights(raw);
          if (normalized && currentSeqId >= seqIdRef.current) {
            normalized.analysisState = normalizeAnalysisState(
              newStatus,
              normalized
            );
            if (isIndexing && normalized.analysisState !== "READY") {
              setInsights((prev) => {
                if (!prev) return normalized;
                return {
                  ...normalized,
                  totalFiles: Math.max(
                    prev.totalFiles || 0,
                    normalized.totalFiles || 0
                  ),
                };
              });
            } else {
              if (process.env.NODE_ENV === "development")
                deepFreeze(normalized);
              setInsights(normalized);
            }
          }
        }
      } catch {}

      if (!mountedRef.current || TERMINAL_STATUSES.has(newStatus)) return;
      const nextInterval = SLOW_POLL_STATUSES.has(newStatus)
        ? 15_000
        : POLL_INTERVAL_MS;
      timeoutId = setTimeout(runPoll, nextInterval);
    };

    if (!isIndexing) {
      const needsRefresh =
        !insights ||
        insights.totalFiles === 0 ||
        Object.keys(insights.stack).length === 0;
      if (needsRefresh) {
        const currentSeqId = ++seqIdRef.current;
        fetch(`/api/v1/repos/${repoId}/overview-insights`, {
          cache: "no-store",
        })
          .then((r) => (r.ok ? r.json() : null))
          .then((raw) => {
            if (raw && mountedRef.current && currentSeqId >= seqIdRef.current) {
              const normalized = normalizeInsights(raw);
              if (normalized) {
                normalized.analysisState = normalizeAnalysisState(
                  currentStatus,
                  normalized
                );
                if (process.env.NODE_ENV === "development")
                  deepFreeze(normalized);
                setInsights(normalized);
              }
            }
          })
          .catch(() => {});
      }
    } else {
      timeoutId = setTimeout(runPoll, POLL_INTERVAL_MS);
    }

    // One-shot repo refresh to catch stale SSR status (guarded by seqIdRef)
    const initSeqId = ++seqIdRef.current;
    fetch(`/api/v1/repos/${repoId}`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data && mountedRef.current && initSeqId >= seqIdRef.current)
          setRepo(data);
      })
      .catch(() => {});

    return () => {
      mountedRef.current = false;
      clearTimeout(timeoutId);
    };
  }, [repoId, isIndexing]);

  // ── Derived display flags ─────────────────────────────────────────────────────
  const isAnalysisReady = insights?.analysisState === "READY";
  const architectureReady =
    isAnalysisReady && insights?.analysisComplete === true;
  const hasLanguageData = (insights?.languages?.length ?? 0) > 0;
  const hasStackData = Object.keys(insights?.stack ?? {}).length > 0;
  const showSkeletons = !architectureReady && !hasLanguageData && !hasStackData;
  const showLanguageSkeleton = !hasLanguageData;
  const showStackSkeleton = !hasStackData;

  // Language pills — derived from insights.languages (SAME source as chart)
  // Falls back to repo.languages_used only when insights aren't loaded yet
  const pillLanguages: Array<{ name: string; count: number }> = hasLanguageData
    ? insights!.languages
    : (repo.languages_used ?? []).map((name) => ({ name, count: 0 }));

  return (
    <>
      {/* ── Distributed Ingestion Pipeline ───────────────────────────────── */}
      <PipelineTimeline repoId={repoId} />

      {/* ── System Signals (if any) ──────────────────────────────────────── */}
      {initialSignals.length > 0 && (
        <SystemSignals
          signals={initialSignals}
          hint={initialHint}
          hintHref={initialHintHref}
        />
      )}

      {/* ── Recovery Panel (only on failure) ─────────────────────────────── */}
      {isFailed && (
        <section>
          <RepoRecoveryPanel
            repoId={repoId}
            repoStatus={repo.status}
            isPartial={repo.indexing_mode === "partial"}
            autoHeal={true}
          />
        </section>
      )}

      {/* ── 6 Compact Stat Cards ─────────────────────────────────────────── */}
      <section>
        <ErrorBoundary fallbackMessage="Summary cards failed to render.">
          <RepoSummaryGrid
            repo={repo}
            overviewInsights={insights}
            isIndexing={isIndexing}
          />
        </ErrorBoundary>
      </section>

      {/* ── Language Pills (same dataset as chart) ───────────────────────── */}
      {pillLanguages.length > 0 && (
        <section>
          <LanguagePills languages={pillLanguages} />
        </section>
      )}

      {/* ── Intelligence + Language Chart: 2-column desktop layout ────────── */}
      <section>
        <div className="grid gap-3 xl:grid-cols-2">
          {/* Left: Repository Intelligence */}
          <ErrorBoundary fallbackMessage="Repository intelligence failed to render.">
            <RepoIntelligenceCard
              insights={showSkeletons ? null : (insights ?? null)}
              isLoading={showSkeletons}
            />
          </ErrorBoundary>

          {/* Right: Language Distribution Chart */}
          <ErrorBoundary fallbackMessage="Language chart failed to render.">
            <div className="surface-flat rounded-lg p-4">
              <div className="text-[9px] font-bold uppercase tracking-widest text-[#71717A] mb-3">
                Language Distribution
              </div>
              <LanguageDistributionChart
                languages={
                  showLanguageSkeleton ? undefined : (insights?.languages ?? [])
                }
              />
            </div>
          </ErrorBoundary>
        </div>
      </section>

      {/* ── Smart Stack Detection ────────────────────────────────────────── */}
      <section>
        <ErrorBoundary fallbackMessage="Stack detection failed to render.">
          <StackDetectionSection
            stack={showStackSkeleton ? undefined : (insights?.stack ?? {})}
            analysisConfidence={insights?.analysisConfidence}
            framework_state={insights?.framework_state}
          />
        </ErrorBoundary>
      </section>

      {/* ── Contribution History ─────────────────────────────────────────── */}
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
