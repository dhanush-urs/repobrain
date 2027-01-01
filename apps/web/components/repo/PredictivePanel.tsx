"use client";

/**
 * PredictivePanel — Decision-intelligent analysis panel.
 *
 * Shows:
 *   1. Action Priority — ranked list of improvements with score gain
 *   2. What-If Simulator — interactive score projection
 *   3. Confidence Stability — variance over time
 */

import { useCallback, useEffect, useState } from "react";
import {
  getActionPriority,
  simulateChanges,
  getConfidenceStability,
  type ActionPriorityResult,
  type SimulationResult,
  type ConfidenceStability,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  TrendingUp,
  Zap,
  Activity,
  RefreshCw,
  ChevronDown,
  ChevronRight,
  Target,
  BarChart3,
  Lightbulb,
  AlertTriangle,
  CheckCircle2,
} from "lucide-react";
import { Button } from "@/components/common/Button";

type Props = {
  repoId: string;
  className?: string;
  defaultOpen?: boolean;
};

// ---------------------------------------------------------------------------
// Effort badge
// ---------------------------------------------------------------------------

function EffortBadge({ effort }: { effort: string }) {
  const cfg =
    {
      low: "text-emerald-400 border-emerald-500/20 bg-emerald-500/5",
      medium: "text-amber-400 border-amber-500/20 bg-amber-500/5",
      high: "text-rose-400 border-rose-500/20 bg-rose-500/5",
    }[effort] ?? "text-slate-400 border-slate-700/30 bg-slate-800/20";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 text-[9px] font-bold uppercase",
        cfg
      )}
    >
      {effort} effort
    </span>
  );
}

// ---------------------------------------------------------------------------
// Action Priority section
// ---------------------------------------------------------------------------

function ActionPrioritySection({ data }: { data: ActionPriorityResult }) {
  return (
    <div className="space-y-3">
      {/* Top recommendation */}
      <div className="rounded-lg border border-indigo-500/20 bg-indigo-500/5 px-4 py-3">
        <div className="flex items-start gap-2">
          <Lightbulb className="h-4 w-4 text-indigo-400 shrink-0 mt-0.5" />
          <p className="text-sm text-indigo-200 leading-relaxed">
            {data.top_recommendation}
          </p>
        </div>
      </div>

      {/* Action list */}
      {data.actions.length > 0 ? (
        <div className="space-y-2">
          {data.actions.map((action, i) => (
            <div
              key={`${action.action}-${i}`}
              className={cn(
                "rounded-lg border px-3 py-2.5",
                i === 0
                  ? "border-emerald-500/20 bg-emerald-500/5"
                  : "border-white/5 bg-slate-800/30"
              )}
            >
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-2">
                  <span className="text-[10px] text-slate-600 font-mono w-4">
                    #{i + 1}
                  </span>
                  <span className="text-sm font-semibold text-white">
                    {action.label}
                  </span>
                  <EffortBadge effort={action.effort} />
                </div>
                <div className="flex items-center gap-2 shrink-0 ml-2">
                  <span className="text-xs text-emerald-400 font-bold">
                    +{action.score_gain}
                  </span>
                  <span className="text-[10px] text-slate-500">
                    → {action.projected_score}/100
                  </span>
                </div>
              </div>
              <p className="text-[11px] text-slate-500 leading-relaxed ml-6">
                {action.rationale}
              </p>
            </div>
          ))}
        </div>
      ) : (
        <div className="flex items-center gap-2 text-sm text-emerald-400 py-2">
          <CheckCircle2 className="h-4 w-4" />
          System is well-optimized. No high-impact actions identified.
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// What-If Simulator section
// ---------------------------------------------------------------------------

const SIMULATION_PRESETS = [
  {
    label: "Add tests (20%)",
    changes: [{ type: "increase_test_coverage", value: 0.2 }],
  },
  {
    label: "Add tests (40%)",
    changes: [{ type: "increase_test_coverage", value: 0.4 }],
  },
  { label: "Fix embeddings", changes: [{ type: "fix_embeddings" }] },
  {
    label: "Rebuild graph",
    changes: [{ type: "increase_graph_density", value: 0.3 }],
  },
  {
    label: "Full recovery",
    changes: [
      { type: "increase_test_coverage", value: 0.2 },
      { type: "fix_embeddings" },
      { type: "increase_graph_density", value: 0.3 },
    ],
  },
];

function SimulatorSection({
  repoId,
  currentScore,
}: {
  repoId: string;
  currentScore: number;
}) {
  const [result, setResult] = useState<SimulationResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [activePreset, setActivePreset] = useState<string | null>(null);

  const runSimulation = useCallback(
    async (label: string, changes: Array<{ type: string; value?: number }>) => {
      setLoading(true);
      setActivePreset(label);
      try {
        const r = await simulateChanges(repoId, changes);
        setResult(r);
      } catch {
        /* ignore */
      } finally {
        setLoading(false);
      }
    },
    [repoId]
  );

  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-500">
        Select a scenario to see the projected health score improvement.
      </p>

      {/* Preset buttons */}
      <div className="flex flex-wrap gap-2">
        {SIMULATION_PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            onClick={() => runSimulation(preset.label, preset.changes)}
            disabled={loading}
            className={cn(
              "h-7 px-3 rounded-md text-[11px] font-medium transition-colors border",
              activePreset === preset.label
                ? "bg-indigo-500/20 border-indigo-500/30 text-indigo-300"
                : "border-white/5 text-slate-500 hover:text-slate-300 hover:bg-white/5"
            )}
          >
            {loading && activePreset === preset.label ? (
              <RefreshCw className="inline h-3 w-3 animate-spin mr-1" />
            ) : null}
            {preset.label}
          </button>
        ))}
      </div>

      {/* Result */}
      {result && (
        <div
          className={cn(
            "rounded-lg border px-4 py-3 space-y-2",
            result.delta > 0
              ? "border-emerald-500/20 bg-emerald-500/5"
              : result.delta < 0
                ? "border-rose-500/20 bg-rose-500/5"
                : "border-slate-700/30 bg-slate-800/20"
          )}
        >
          <p className="text-sm font-medium text-white">
            {result.projection_message}
          </p>

          {/* Score bar */}
          <div className="flex items-center gap-3">
            <div className="flex-1 space-y-1">
              <div className="flex justify-between text-[10px] text-slate-500">
                <span>Current: {result.current_score}/100</span>
                <span>Projected: {result.projected_score}/100</span>
              </div>
              <div className="relative h-2 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="absolute left-0 top-0 h-full rounded-full bg-slate-600"
                  style={{ width: `${result.current_score}%` }}
                />
                <div
                  className={cn(
                    "absolute left-0 top-0 h-full rounded-full transition-all duration-700",
                    result.delta > 0 ? "bg-emerald-500" : "bg-rose-500"
                  )}
                  style={{ width: `${result.projected_score}%` }}
                />
              </div>
            </div>
            <span
              className={cn(
                "text-lg font-bold tabular-nums shrink-0",
                result.delta > 0
                  ? "text-emerald-400"
                  : result.delta < 0
                    ? "text-rose-400"
                    : "text-slate-400"
              )}
            >
              {result.delta > 0 ? "+" : ""}
              {result.delta}
            </span>
          </div>

          {/* Factor breakdown */}
          {result.factors.length > 0 && (
            <div className="space-y-1 pt-1 border-t border-white/5">
              {result.factors.slice(0, 4).map((f, i) => (
                <div
                  key={i}
                  className="flex items-center justify-between text-[11px]"
                >
                  <span className="text-slate-500">
                    {f.name.replace(/_/g, " ")}
                  </span>
                  <span
                    className={cn(
                      "font-semibold",
                      f.impact > 0 ? "text-emerald-400" : "text-rose-400"
                    )}
                  >
                    {f.impact > 0 ? "+" : ""}
                    {f.impact}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Confidence Stability section
// ---------------------------------------------------------------------------

function StabilitySection({ data }: { data: ConfidenceStability }) {
  const labelColor =
    data.stability_label === "stable"
      ? "text-emerald-400"
      : data.stability_label === "variable"
        ? "text-amber-400"
        : "text-rose-400";

  return (
    <div className="space-y-3">
      <div
        className={cn(
          "rounded-lg border px-4 py-3",
          data.stability_label === "stable"
            ? "border-emerald-500/20 bg-emerald-500/5"
            : data.stability_label === "variable"
              ? "border-amber-500/20 bg-amber-500/5"
              : "border-rose-500/20 bg-rose-500/5"
        )}
      >
        <p className={cn("text-sm font-medium", labelColor)}>
          {data.stability_message}
        </p>
      </div>

      <div className="grid grid-cols-4 gap-2">
        {[
          { label: "Mean", value: `${data.mean_score}%` },
          { label: "Min", value: `${data.min_score}%` },
          { label: "Max", value: `${data.max_score}%` },
          { label: "Range", value: `±${Math.round(data.range / 2)}%` },
        ].map((s) => (
          <div
            key={s.label}
            className="rounded-lg border border-white/5 bg-slate-800/40 px-2 py-2 text-center"
          >
            <div className="text-sm font-bold text-white">{s.value}</div>
            <div className="text-[9px] text-slate-600 uppercase tracking-wider mt-0.5">
              {s.label}
            </div>
          </div>
        ))}
      </div>

      {data.score_history.length > 1 && (
        <div>
          <p className="text-[10px] text-slate-600 mb-1.5">
            Score history ({data.score_history.length} runs)
          </p>
          <div className="flex items-end gap-1 h-12">
            {data.score_history.slice(-10).map((h, i) => (
              <div
                key={i}
                className={cn(
                  "flex-1 rounded-sm min-w-[4px]",
                  h.score >= 80
                    ? "bg-emerald-500/60"
                    : h.score >= 55
                      ? "bg-amber-500/60"
                      : "bg-rose-500/60"
                )}
                style={{ height: `${Math.max(4, h.score)}%` }}
                title={`${h.score}/100`}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

export function PredictivePanel({
  repoId,
  className,
  defaultOpen = false,
}: Props) {
  const [priority, setPriority] = useState<ActionPriorityResult | null>(null);
  const [stability, setStability] = useState<ConfidenceStability | null>(null);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(defaultOpen);
  const [tab, setTab] = useState<"actions" | "simulate" | "stability">(
    "actions"
  );

  useEffect(() => {
    if (!open) return;
    let mounted = true;
    async function load() {
      setLoading(true);
      try {
        const [p, s] = await Promise.all([
          getActionPriority(repoId),
          getConfidenceStability(repoId),
        ]);
        if (mounted) {
          setPriority(p);
          setStability(s);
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
  }, [repoId, open]);

  const topAction = priority?.actions?.[0];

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
          <Target className="h-4 w-4 text-indigo-400" />
          <span className="text-sm font-semibold text-white">
            Predictive Intelligence
          </span>
          {topAction && !loading && (
            <span className="inline-flex items-center gap-1 text-[10px] text-emerald-400 border border-emerald-500/20 bg-emerald-500/5 rounded-full px-2 py-0.5">
              <TrendingUp className="h-3 w-3" />
              Best action: +{topAction.score_gain}
            </span>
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
            {(
              [
                {
                  key: "actions",
                  label: "Action Priority",
                  icon: <Zap className="h-3 w-3" />,
                },
                {
                  key: "simulate",
                  label: "What-If",
                  icon: <BarChart3 className="h-3 w-3" />,
                },
                {
                  key: "stability",
                  label: "Stability",
                  icon: <Activity className="h-3 w-3" />,
                },
              ] as const
            ).map((t) => (
              <button
                key={t.key}
                type="button"
                onClick={() => setTab(t.key)}
                className={cn(
                  "flex-1 flex items-center justify-center gap-1.5 py-2.5 text-[11px] font-semibold transition-colors",
                  tab === t.key
                    ? "text-indigo-400 border-b-2 border-indigo-500"
                    : "text-slate-600 hover:text-slate-400"
                )}
              >
                {t.icon}
                {t.label}
              </button>
            ))}
          </div>

          <div className="px-5 py-4">
            {loading && (
              <div className="py-6 text-center text-xs text-slate-600">
                <RefreshCw className="inline h-4 w-4 animate-spin mr-2" />
                Computing predictions…
              </div>
            )}

            {!loading && tab === "actions" && priority && (
              <ActionPrioritySection data={priority} />
            )}
            {!loading && tab === "simulate" && (
              <SimulatorSection
                repoId={repoId}
                currentScore={priority?.current_score ?? 0}
              />
            )}
            {!loading && tab === "stability" && stability && (
              <StabilitySection data={stability} />
            )}
            {!loading && tab === "stability" && !stability && (
              <p className="text-xs text-slate-600 py-4 text-center">
                Stability data unavailable.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
