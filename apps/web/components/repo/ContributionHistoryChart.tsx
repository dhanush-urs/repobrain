"use client";

import React, { useEffect, useState, useCallback } from "react";

type MonthBucket = {
  label: string; // e.g. "Dec", "Jan"
  count: number;
};

type Props = {
  /** full GitHub URL e.g. https://github.com/pallets/flask */
  repoUrl: string;
};

function getLastSixMonthBuckets(): MonthBucket[] {
  const now = new Date();
  const buckets: MonthBucket[] = [];
  for (let i = 5; i >= 0; i--) {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
    buckets.push({
      label: d.toLocaleString("en-US", { month: "short" }),
      count: 0,
    });
  }
  return buckets;
}

function parseOwnerRepo(
  repoUrl: string
): { owner: string; repo: string } | null {
  try {
    const clean = repoUrl.replace(/\.git$/, "").replace(/\/$/, "");
    const url = new URL(clean);
    const parts = url.pathname.split("/").filter(Boolean);
    if (parts.length >= 2) {
      return { owner: parts[0], repo: parts[1] };
    }
  } catch {
    // SSH or malformed — try regex fallback
    const m = repoUrl.match(/github\.com[:/]([^/]+)\/([^/.]+)/);
    if (m) return { owner: m[1], repo: m[2] };
  }
  return null;
}

export const ContributionHistoryChart = React.memo(
  function ContributionHistoryChart({ repoUrl }: Props) {
    const [buckets, setBuckets] = useState<MonthBucket[] | null>(null);
    const [error, setError] = useState(false);

    const load = useCallback(async () => {
      const parsed = parseOwnerRepo(repoUrl);
      if (!parsed) {
        setError(true);
        return;
      }

      try {
        // Use our Next.js proxy to avoid CORS issues
        const res = await fetch(
          `/api/github-stats/${parsed.owner}/${parsed.repo}`
        );

        // 202 = GitHub is computing stats — retry after 2s
        if (res.status === 202) {
          setTimeout(load, 2000);
          return;
        }

        if (!res.ok) {
          setError(true);
          return;
        }

        const data: Array<{ week: number; total: number; days: number[] }> =
          await res.json();

        // Handle computing response
        if (data && typeof data === "object" && "computing" in data) {
          setTimeout(load, 5000);
          return;
        }

        if (!Array.isArray(data) || data.length === 0) {
          setError(true);
          return;
        }

        // Aggregate weekly data into 6-month buckets
        const base = getLastSixMonthBuckets();
        const now = new Date();

        for (const week of data) {
          const weekDate = new Date(week.week * 1000);
          const monthsAgo =
            (now.getFullYear() - weekDate.getFullYear()) * 12 +
            (now.getMonth() - weekDate.getMonth());
          if (monthsAgo >= 0 && monthsAgo < 6) {
            const idx = 5 - monthsAgo;
            if (base[idx]) base[idx].count += week.total;
          }
        }

        setBuckets(base);
      } catch {
        setError(true);
      }
    }, [repoUrl]);

    useEffect(() => {
      load();
    }, [load]);

    // If GitHub API fails or repo URL can't be parsed — silently hide
    if (error) return null;

    // Loading skeleton
    if (!buckets) {
      return (
        <div className="surface-flat rounded-[4px] p-5">
          <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-4">
            Contribution History
          </p>
          <div className="flex items-end justify-between gap-2 h-28 px-1">
            {Array.from({ length: 6 }).map((_, i) => (
              <div
                key={i}
                className="flex flex-col items-center gap-2 flex-1 animate-pulse"
              >
                <div
                  className="w-full flex items-end justify-center"
                  style={{ height: "80px" }}
                >
                  <div
                    className="w-full rounded-t-[3px] bg-white/5"
                    style={{ height: `${30 + ((i * 17) % 50)}%` }}
                  />
                </div>
                <div className="h-2.5 w-5 rounded bg-white/5" />
              </div>
            ))}
          </div>
        </div>
      );
    }

    const maxCount = Math.max(...buckets.map((b) => b.count), 1);
    const totalCommits = buckets.reduce((s, b) => s + b.count, 0);

    return (
      <div className="surface-flat rounded-[4px] p-5">
        <div className="flex items-start justify-between mb-1">
          <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
            Contribution History
          </p>
          {totalCommits > 0 && (
            <span className="text-[10px] text-muted tabular-nums">
              {totalCommits.toLocaleString()} commits
            </span>
          )}
        </div>
        <p className="text-[11px] text-muted mb-5">Last 6 months of activity</p>

        <div className="flex items-end justify-between gap-2 h-28 px-1">
          {buckets.map((bucket) => {
            const heightPct =
              maxCount > 0 ? (bucket.count / maxCount) * 100 : 0;
            // Ensure non-zero months have a visible minimum height
            const safeHeight = heightPct > 0 ? Math.max(heightPct, 8) : 4;

            return (
              <div
                key={bucket.label}
                className="flex flex-col items-center gap-2 flex-1"
              >
                <div
                  className="w-full flex items-end justify-center"
                  style={{ height: "80px" }}
                >
                  <div
                    title={`${bucket.count} commits`}
                    className="w-full rounded-t-[3px] transition-all duration-500 cursor-default"
                    style={{
                      height: `${safeHeight}%`,
                      backgroundColor:
                        bucket.count > 0
                          ? "rgb(107 114 128)" // gray-500 — matches screenshot
                          : "rgb(55 65 81 / 0.35)", // gray-700/35 for zero months
                      minHeight: "4px",
                    }}
                  />
                </div>
                <span className="text-[10px] text-muted font-medium">
                  {bucket.label}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    );
  }
);
