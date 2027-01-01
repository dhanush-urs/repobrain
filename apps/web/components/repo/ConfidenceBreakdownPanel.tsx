"use client";

/**
 * ConfidenceBreakdownPanel — Explainable score breakdown.
 *
 * Shows WHY the health score is what it is, with named factors,
 * impact values, and recovery actions.
 *
 * "Never show a raw number without explanation."
 */

import { useEffect, useState } from "react";
import {
  getScoreBreakdown,
  getSystemLimitations,
  type ScoreBreakdown,
  type SystemLimitations,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  Info,
  ChevronDown,
  ChevronRight,
  TrendingDown,
  TrendingUp,
  Minus,
  AlertTriangle,
  CheckCircle2,
  Shield,
  RefreshCw,
} from "lucide-react";

type Props = {
  repoId: string;
  className?: string;
  defaultOpen?: boolean;
};

// ---------------------------------------------------------------------------
// Factor bar
// ---------------------------------------------------------------------------

function FactorBar({
  name,
  impact,
  reason,
}: {
  name: string;
  impact: number;
  reason: string;
}) {
  const isNegative = impact < 0;
  const absImpact = Math.abs(impact);
  const barWidth = Math.min(absImpact * 4, 100); // scale: -25 = full bar

  const color =
    absImpact >= 15
      ? "bg-rose-500"
      : absImpact >= 8
        ? "bg-amber-500"
        : "bg-yellow-500/70";
  const textColor =
    absImpact >= 15
      ? "text-rose-400"
      : absImpact >= 8
        ? "text-amber-400"
        : "text-yellow-400/80";

  const displayName = name
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-slate-400 truncate">{displayName}</span>
        <span
          className={cn("text-xs font-bold tabular-nums shrink-0", textColor)}
        >
          {isNegative ? "" : "+"}
          {impact}
        </span>
      </div>
      <div className="flex items-center gap-2">
        <div className="flex-1 h-1.5 rounded-full bg-slate-800 overflow-hidden">
          <div
            className={cn("h-full rounded-full", color)}
            style={{ width: `${barWidth}%` }}
          />
        </div>
      </div>
      <p className="text-[10px] text-slate-600 leading-relaxed">{reason}</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Recovery action row
// ---------------------------------------------------------------------------

function RecoveryRow({
  action,
  reason,
  priority,
}: {
  action: string;
  reason: string;
  priority: number;
}) {
  const priorityColor =
    priority === 1
      ? "text-rose-400"
      : priority === 2
        ? "text-amber-400"
        : "text-blue-400";
  return (
    <div className="flex items-start gap-2 py-2 border-b border-white/5 last:border-0">
      <span
        className={cn(
          "text-[10px] font-bold rounded px-1.5 py-0.5 border shrink-0 mt-0.5",
          priority === 1
            ? "border-rose-500/20 bg-rose-500/5 text-rose-400"
            : priority === 2
              ? "border-amber-500/20 bg-amber-500/5 text-amber-400"
              : "border-blue-500/20 bg-blue-500/5 text-blue-400"
        )}
      >
        P{priority}
      </span>
      <div className="min-w-0">
        <span className="text-xs font-semibold text-white capitalize">
          {action}
        </span>
        <p className="text-[10px] text-slate-500 leading-relaxed mt-0.5">
          {reason}
        </p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Limitations section
// ---------------------------------------------------------------------------

function LimitationsSection({ data }: { data: SystemLimitations }) {
  return (
    <div className="space-y-3">
      {/* Analysis basis */}
      <div className="grid grid-cols-2 gap-2">
        {Object.entries(data.analysis_basis).map(([key, value]) => (
          <div
            key={key}
            className="rounded-lg border border-white/5 bg-slate-800/30 px-2.5 py-2"
          >
            <div className="text-[9px] text-slate-600 uppercase tracking-wider mb-0.5">
              {key.replace(/_/g, " ")}
            </div>
            <div className="text-[11px] text-slate-300 font-medium leading-tight">
              {value}
            </div>
          </div>
        ))}
      </div>

      {/* Capabilities */}
      {data.capabilities.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-emerald-500/70 mb-1.5">
            What this system CAN do
          </p>
          <ul className="space-y-1">
            {data.capabilities.map((c, i) => (
              <li
                key={i}
                className="flex items-start gap-1.5 text-[11px] text-slate-400"
              >
                <CheckCircle2 className="h-3 w-3 text-emerald-500/60 shrink-0 mt-0.5" />
                {c}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Limitations */}
      <div>
        <p className="text-[10px] font-bold uppercase tracking-wider text-amber-500/70 mb-1.5">
          Known limitations
        </p>
        <ul className="space-y-1">
          {data.limitations.map((l, i) => (
            <li
              key={i}
              className="flex items-start gap-1.5 text-[11px] text-slate-500"
            >
              <AlertTriangle className="h-3 w-3 text-amber-500/50 shrink-0 mt-0.5" />
              {l}
            </li>
          ))}
        </ul>
      </div>

      {/* Disclaimer */}
      <div className="rounded-lg border border-slate-700/30 bg-slate-800/20 px-3 py-2">
        <div className="flex items-start gap-2">
          <Shield className="h-3.5 w-3.5 text-slate-600 shrink-0 mt-0.5" />
          <p className="text-[10px] text-slate-600 leading-relaxed italic">
            {data.disclaimer}
          </p>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

export function ConfidenceBreakdownPanel({
  repoId,
  className,
  defaultOpen = false,
}: Props) {
  const [breakdown, setBreakdown] = useState<ScoreBreakdown | null>(null);
  const [limitations, setLimitations] = useState<SystemLimitations | null>(
    null
  );
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(defaultOpen);
  const [tab, setTab] = useState<"breakdown" | "limitations">("breakdown");

  useEffect(() => {
    let mounted = true;
    async function load() {
      setLoading(true);
      try {
        const [b, l] = await Promise.all([
          getScoreBreakdown(repoId),
          getSystemLimitations(repoId),
        ]);
        if (mounted) {
          setBreakdown(b);
          setLimitations(l);
        }
      } catch {
        /* ignore */
      } finally {
        if (mounted) setLoading(false);
      }
    }
    load();
    return () => {
      mounted = false;
    };
  }, [repoId]);

  const score = breakdown?.score ?? 0;
  const scoreColor =
    score >= 80
      ? "text-emerald-400"
      : score >= 55
        ? "text-amber-400"
        : "text-rose-400";

  const topFactors = (breakdown?.factors ?? [])
    .filter((f) => f.impact < 0)
    .sort((a, b) => a.impact - b.impact)
    .slice(0, 5);

  return (
    <div
      className={cn(
        "rounded-xl border border-white/5 bg-slate-900/60 overflow-hidden",
        className
      )}
    >
      {/* Header */}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-5 py-3.5 hover:bg-white/[0.02] transition-colors"
      >
        <div className="flex items-center gap-3">
          <Info className="h-4 w-4 text-indigo-400" />
          <span className="text-sm font-semibold text-white">
            Score Breakdown
          </span>
          {breakdown && !loading && (
            <span className={cn("text-xs font-bold", scoreColor)}>
              {score}/100 — {breakdown.health_label}
            </span>
          )}
          {loading && (
            <RefreshCw className="h-3.5 w-3.5 text-slate-600 animate-spin" />
          )}
        </div>
        {open ? (
          <ChevronDown className="h-4 w-4 text-slate-600" />
        ) : (
          <ChevronRight className="h-4 w-4 text-slate-600" />
        )}
      </button>

      {/* Body */}
      {open && (
        <div className="border-t border-white/5">
          {/* Tab bar */}
          <div className="flex border-b border-white/5">
            {(["breakdown", "limitations"] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={cn(
                  "flex-1 py-2.5 text-[11px] font-semibold transition-colors",
                  tab === t
                    ? "text-indigo-400 border-b-2 border-indigo-500"
                    : "text-slate-600 hover:text-slate-400"
                )}
              >
                {t === "breakdown" ? "Why this score?" : "System Limitations"}
              </button>
            ))}
          </div>

          <div className="px-5 py-4">
            {loading && (
              <div className="py-6 text-center text-xs text-slate-600">
                <RefreshCw className="inline h-4 w-4 animate-spin mr-2" />
                Computing breakdown…
              </div>
            )}

            {!loading && tab === "breakdown" && breakdown && (
              <div className="space-y-4">
                {/* Reasoning */}
                <p className="text-xs text-slate-400 leading-relaxed italic border-l-2 border-indigo-500/30 pl-3">
                  {breakdown.reasoning}
                </p>

                {/* Score factors */}
                {topFactors.length > 0 ? (
                  <div className="space-y-3">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                      Score deductions
                    </p>
                    {topFactors.map((f, i) => (
                      <FactorBar
                        key={i}
                        name={f.name}
                        impact={f.impact}
                        reason={f.reason}
                      />
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-emerald-400">
                    No significant deductions — system is healthy.
                  </p>
                )}

                {/* Recovery actions */}
                {breakdown.recovery_actions.length > 0 && (
                  <div>
                    <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-2">
                      Targeted recovery actions
                    </p>
                    {breakdown.recovery_actions.map((a, i) => (
                      <RecoveryRow
                        key={i}
                        action={a.action}
                        reason={a.recovery_reason}
                        priority={a.priority}
                      />
                    ))}
                  </div>
                )}
              </div>
            )}

            {!loading && tab === "limitations" && limitations && (
              <LimitationsSection data={limitations} />
            )}

            {!loading && tab === "limitations" && !limitations && (
              <p className="text-xs text-slate-600 py-4 text-center">
                Limitations data unavailable.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
