"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { RepoSummaryGrid } from "@/components/repo/RepoSummaryGrid";
import { SystemSignals } from "@/components/repo/SystemSignals";
import type { SystemSignal } from "@/components/repo/SystemSignals";
import { LanguageDistributionChart } from "@/components/repo/LanguageDistributionChart";
import { StackDetectionSection } from "@/components/repo/StackDetectionSection";
import { RepoRecoveryPanel } from "@/components/repo/RepoRecoveryPanel";
import { RepoStatusBadge } from "@/components/repo/RepoStatusBadge";
import type { Repository, OverviewInsights } from "@/lib/types";

const POLL_INTERVAL_MS = 4_000;
const TERMINAL_STATUSES = new Set(["ready", "failed", "error"]);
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
    languages: Array.isArray(raw.languages) ? raw.languages : [],
    stack:
      raw.stack && typeof raw.stack === "object" && !Array.isArray(raw.stack)
        ? raw.stack
        : {},
  };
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
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const currentStatus = (repo.status ?? "unknown").toLowerCase();
  const isIndexing = !TERMINAL_STATUSES.has(currentStatus);
  const isFailed = currentStatus === "failed" || currentStatus === "error";

  const poll = useCallback(async () => {
    if (!mountedRef.current) return;

    try {
      // 1. Refresh repo status
      let newStatus = currentStatus;
      const repoRes = await fetch(`/api/v1/repos/${repoId}`, { cache: "no-store" });
      if (repoRes.ok && mountedRef.current) {
        const data: Repository = await repoRes.json();
        setRepo(data);
        newStatus = (data?.status ?? "").toLowerCase();
      }

      // 2. Refresh overview insights — always fetch, even when terminal.
      //    This ensures language distribution + stack appear for ready repos.
      const insRes = await fetch(`/api/v1/repos/${repoId}/overview-insights`, {
        cache: "no-store",
      });
      if (insRes.ok && mountedRef.current) {
        const raw = await insRes.json();
        const normalized = normalizeInsights(raw);
        if (normalized) setInsights(normalized);
      }

      // Stop polling only after insights have been fetched
      if (TERMINAL_STATUSES.has(newStatus)) return;
    } catch {
      // Network error — keep polling, don't crash
    }

    if (mountedRef.current) {
      const nextInterval = SLOW_POLL_STATUSES.has((repo.status ?? "").toLowerCase())
        ? 15_000
        : POLL_INTERVAL_MS;
      timerRef.current = setTimeout(poll, nextInterval);
    }
  }, [repoId]);

  useEffect(() => {
    mountedRef.current = true;

    if (!isIndexing) {
      // Already in terminal state: do ONE immediate refresh so insights render
      // correctly even when server-side fetch returned totalFiles=0 or empty stack.
      const needsInsightsRefresh =
        !insights || insights.totalFiles === 0 || Object.keys(insights.stack).length === 0;
      if (needsInsightsRefresh) {
        fetch(`/api/v1/repos/${repoId}/overview-insights`, { cache: "no-store" })
          .then((r) => r.ok ? r.json() : null)
          .then((raw) => {
            if (raw && mountedRef.current) {
              const normalized = normalizeInsights(raw);
              if (normalized) setInsights(normalized);
            }
          })
          .catch(() => {});
      }
      return; // no recurring poll for terminal repos
    }

    timerRef.current = setTimeout(poll, POLL_INTERVAL_MS);

    return () => {
      mountedRef.current = false;
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [isIndexing, poll]);

  // Also do a one-shot repo refresh so the badge updates if server rendered stale status
  useEffect(() => {
    mountedRef.current = true;
    fetch(`/api/v1/repos/${repoId}`, { cache: "no-store" })
      .then((r) => r.ok ? r.json() : null)
      .then((data) => { if (data && mountedRef.current) setRepo(data); })
      .catch(() => {});
    return () => { mountedRef.current = false; };
  }, [repoId]);


  return (
    <>
      {/* Live status badge — reads from polled repo state, never stale */}
      <div className="flex items-center justify-end -mt-1 mb-1">
        <RepoStatusBadge status={currentStatus} />
      </div>

      {initialSignals.length > 0 && (
        <SystemSignals
          signals={initialSignals}
          hint={initialHint}
          hintHref={initialHintHref}
        />
      )}

      {isFailed && (
        <section>
          <RepoRecoveryPanel repoId={repoId} repoStatus={repo.status} autoHeal={true} />
        </section>
      )}

      <section>
        <RepoSummaryGrid repo={repo} overviewInsights={insights} isIndexing={isIndexing} />
      </section>

      <section>
        <LanguageDistributionChart languages={insights?.languages ?? []} />
      </section>

      <section>
        <StackDetectionSection stack={insights?.stack ?? {}} />
      </section>
    </>
  );
}
