"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { runAgents, getAgents } from "@/lib/api";
import type {
  AgentAnalysisResult,
  ArchitectureAgentResult,
  FlowAgentResult,
  RiskAgentResult,
  TestAgentResult,
  CoordinatorResult,
} from "@/lib/types";
import { cn } from "@/lib/utils";
import {
  Bot,
  Play,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Clock,
  Layers,
  Workflow,
  ShieldAlert,
  TestTube2,
  Brain,
  ChevronDown,
  ChevronRight,
  Sparkles,
  Activity,
  TrendingUp,
  Info,
  GitMerge,
  Zap,
  AlertTriangle,
  ArrowRight,
  Link2,
  TrendingDown,
  Minus,
} from "lucide-react";
import { Button } from "@/components/common/Button";

// ---------------------------------------------------------------------------
// Small shared helpers
// ---------------------------------------------------------------------------

function StatusBadge({ status }: { status?: string }) {
  if (!status) return null;
  const cfg: Record<
    string,
    { label: string; color: string; icon: React.ReactNode }
  > = {
    completed: {
      label: "Completed",
      color: "text-emerald-400 border-emerald-500/20 bg-emerald-500/5",
      icon: <CheckCircle2 className="h-3 w-3" />,
    },
    running: {
      label: "Running",
      color: "text-blue-400 border-blue-500/20 bg-blue-500/5",
      icon: <RefreshCw className="h-3 w-3 animate-spin" />,
    },
    error: {
      label: "Error",
      color: "text-rose-400 border-rose-500/20 bg-rose-500/5",
      icon: <AlertCircle className="h-3 w-3" />,
    },
    timeout: {
      label: "Timeout",
      color: "text-amber-400 border-amber-500/20 bg-amber-500/5",
      icon: <Clock className="h-3 w-3" />,
    },
    idle: {
      label: "Idle",
      color: "text-slate-500 border-slate-700/30 bg-slate-800/30",
      icon: <Clock className="h-3 w-3" />,
    },
    refined: {
      label: "Refined",
      color: "text-violet-400 border-violet-500/20 bg-violet-500/5",
      icon: <GitMerge className="h-3 w-3" />,
    },
  };
  const c = cfg[status] ?? cfg.idle;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold",
        c.color
      )}
    >
      {c.icon}
      {c.label}
    </span>
  );
}

function CollabBadge({ signal }: { signal: string }) {
  const labels: Record<string, { label: string; color: string }> = {
    appears_in_workflow: {
      label: "In Workflow",
      color: "text-blue-400 bg-blue-500/10 border-blue-500/20",
    },
    contains_risk: {
      label: "Has Risk",
      color: "text-rose-400 bg-rose-500/10 border-rose-500/20",
    },
    critical_path_risk: {
      label: "Critical Path",
      color: "text-orange-400 bg-orange-500/10 border-orange-500/20",
    },
    risky_file: {
      label: "Risky",
      color: "text-rose-400 bg-rose-500/10 border-rose-500/20",
    },
    untested: {
      label: "Untested",
      color: "text-amber-400 bg-amber-500/10 border-amber-500/20",
    },
    compound_risk: {
      label: "Compound Risk",
      color: "text-red-400 bg-red-500/10 border-red-500/20",
    },
    on_execution_path: {
      label: "On Flow",
      color: "text-blue-400 bg-blue-500/10 border-blue-500/20",
    },
    no_test_coverage: {
      label: "No Tests",
      color: "text-amber-400 bg-amber-500/10 border-amber-500/20",
    },
    workflow_coverage_gap: {
      label: "Flow Gap",
      color: "text-violet-400 bg-violet-500/10 border-violet-500/20",
    },
  };
  const cfg = labels[signal];
  if (!cfg) return null;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[9px] font-semibold",
        cfg.color
      )}
    >
      <Link2 className="h-2.5 w-2.5" />
      {cfg.label}
    </span>
  );
}

function HealthBadge({
  score,
  label,
}: {
  score: number | null;
  label: string | null;
}) {
  if (score === null || !label) return null;
  const color =
    label === "excellent"
      ? "text-emerald-400 border-emerald-500/20 bg-emerald-500/5"
      : label === "good"
        ? "text-blue-400 border-blue-500/20 bg-blue-500/5"
        : label === "fair"
          ? "text-amber-400 border-amber-500/20 bg-amber-500/5"
          : "text-rose-400 border-rose-500/20 bg-rose-500/5";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold",
        color
      )}
    >
      <Activity className="h-3.5 w-3.5" />
      {score}/100 &middot; {label.replace("_", " ")}
    </span>
  );
}

function RiskBadge({ level }: { level: string }) {
  const color =
    level === "high"
      ? "text-rose-400 bg-rose-500/10 border-rose-500/20"
      : level === "medium"
        ? "text-amber-400 bg-amber-500/10 border-amber-500/20"
        : "text-emerald-400 bg-emerald-500/10 border-emerald-500/20";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide",
        color
      )}
    >
      {level}
    </span>
  );
}

function CollabNotes({ notes }: { notes?: string[] }) {
  if (!notes || notes.length === 0) return null;
  return (
    <div className="mt-3 space-y-1.5">
      {notes.map((note, i) => (
        <div
          key={i}
          className="flex items-start gap-2 rounded-lg border border-violet-500/20 bg-violet-500/5 px-3 py-2"
        >
          <GitMerge className="h-3.5 w-3.5 text-violet-400 shrink-0 mt-0.5" />
          <p className="text-xs text-violet-300 leading-relaxed">{note}</p>
        </div>
      ))}
    </div>
  );
}

function SectionCard({
  title,
  icon,
  status,
  collabStatus,
  children,
  defaultOpen = true,
}: {
  title: string;
  icon: React.ReactNode;
  status?: string;
  collabStatus?: string;
  children: React.ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-xl border border-white/5 bg-slate-900/60 overflow-hidden">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between px-5 py-4 hover:bg-white/[0.02] transition-colors"
      >
        <div className="flex items-center gap-3">
          <span className="text-indigo-400">{icon}</span>
          <span className="text-sm font-semibold text-white">{title}</span>
          {status && <StatusBadge status={status} />}
          {collabStatus === "refined" && (
            <span className="inline-flex items-center gap-1 rounded-full border border-violet-500/20 bg-violet-500/5 px-2 py-0.5 text-[10px] font-semibold text-violet-400">
              <GitMerge className="h-3 w-3" />
              Refined
            </span>
          )}
        </div>
        {open ? (
          <ChevronDown className="h-4 w-4 text-slate-600" />
        ) : (
          <ChevronRight className="h-4 w-4 text-slate-600" />
        )}
      </button>
      {open && (
        <div className="px-5 pb-5 border-t border-white/5">{children}</div>
      )}
    </div>
  );
}

function EmptyAgent({ name }: { name: string }) {
  return (
    <div className="py-8 text-center text-slate-600 text-sm">
      {name} has not run yet. Click{" "}
      <span className="text-indigo-400 font-medium">
        Run Multi-Agent Analysis
      </span>{" "}
      to start.
    </div>
  );
}

function ErrorAgent({ error }: { error: string }) {
  return (
    <div className="mt-4 rounded-lg border border-rose-500/20 bg-rose-500/5 px-4 py-3 text-sm text-rose-400">
      <AlertCircle className="inline h-4 w-4 mr-1.5" />
      {error}
    </div>
  );
}

// Pass label strip shown at top of each card in collaboration mode
function PassLabel({ pass, timing }: { pass: 1 | 2; timing?: number }) {
  return (
    <div
      className={cn(
        "flex items-center gap-2 rounded-lg px-3 py-1.5 mb-3 text-[11px] font-semibold border",
        pass === 1
          ? "border-slate-700/40 bg-slate-800/40 text-slate-400"
          : "border-violet-500/20 bg-violet-500/5 text-violet-400"
      )}
    >
      {pass === 1 ? (
        <>
          <Info className="h-3.5 w-3.5" />
          Initial Analysis (Pass 1)
        </>
      ) : (
        <>
          <GitMerge className="h-3.5 w-3.5" />
          Collaborative Refinement (Pass 2)
        </>
      )}
      {timing !== undefined && (
        <span className="ml-auto text-[10px] opacity-60">{timing}ms</span>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Architecture Agent Card
// ---------------------------------------------------------------------------

function ArchitectureCard({
  data,
  collab,
}: {
  data: ArchitectureAgentResult;
  collab?: boolean;
}) {
  if (!data?.status) return <EmptyAgent name="Architecture Agent" />;
  if (data.status === "error")
    return <ErrorAgent error={data.error ?? "Unknown error"} />;
  if (data.status === "empty")
    return (
      <div className="py-6 text-center text-slate-600 text-sm">
        No files indexed yet.
      </div>
    );

  return (
    <div className="mt-4 space-y-4">
      {data.summary && (
        <p className="text-sm text-slate-400 leading-relaxed">{data.summary}</p>
      )}

      {/* Stats */}
      <div className="grid grid-cols-3 gap-3">
        {[
          { label: "Files", value: data.total_files ?? 0 },
          { label: "Language", value: data.primary_language ?? "—" },
          {
            label: "Frameworks",
            value: data.detected_frameworks?.split(",")[0]?.trim() ?? "none",
          },
        ].map((s) => (
          <div
            key={s.label}
            className="rounded-lg border border-white/5 bg-slate-800/40 px-3 py-2.5 text-center"
          >
            <div className="text-lg font-bold text-white">{s.value}</div>
            <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">
              {s.label}
            </div>
          </div>
        ))}
      </div>

      {/* Critical modules (collaboration mode only) */}
      {collab && data.critical_modules && data.critical_modules.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-violet-400 uppercase tracking-wider mb-2 flex items-center gap-1.5">
            <Zap className="h-3.5 w-3.5" />
            Critical Modules (Workflow + Risk)
          </h4>
          <div className="space-y-1.5">
            {data.critical_modules.slice(0, 4).map((mod) => (
              <div
                key={mod.path}
                className="flex items-center justify-between rounded-lg border border-orange-500/20 bg-orange-500/5 px-3 py-2"
              >
                <span className="text-sm font-medium text-white">
                  {mod.name}
                </span>
                <div className="flex items-center gap-2">
                  <CollabBadge signal="critical_path_risk" />
                  <span className="text-[10px] text-slate-500">
                    {mod.file_count}f
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Layers */}
      {data.layers && data.layers.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2">
            Architecture Layers
          </h4>
          <div className="space-y-1.5">
            {data.layers.slice(0, 6).map((layer) => (
              <div
                key={layer.name}
                className="flex items-center justify-between rounded-lg border border-white/5 bg-slate-800/30 px-3 py-2"
              >
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-white capitalize">
                    {layer.name}
                  </span>
                  <span className="text-[11px] text-slate-500">
                    {layer.description}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {collab &&
                    layer.risk_signal &&
                    layer.risk_signal !== "none" && (
                      <span
                        className={cn(
                          "text-[9px] font-semibold rounded border px-1.5 py-0.5",
                          layer.risk_signal === "high"
                            ? "text-rose-400 border-rose-500/20 bg-rose-500/5"
                            : "text-amber-400 border-amber-500/20 bg-amber-500/5"
                        )}
                      >
                        {layer.risky_file_count} risky
                      </span>
                    )}
                  <span className="text-xs text-slate-400 font-mono">
                    {layer.file_count}f
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Modules */}
      {data.modules && data.modules.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2">
            Top Modules
          </h4>
          <div className="grid grid-cols-2 gap-2">
            {data.modules.slice(0, 6).map((mod) => (
              <div
                key={mod.path}
                className={cn(
                  "rounded-lg border px-3 py-2",
                  collab && mod.in_critical_workflow && mod.has_risky_files
                    ? "border-orange-500/20 bg-orange-500/5"
                    : "border-white/5 bg-slate-800/30"
                )}
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-white truncate">
                    {mod.name}
                  </span>
                  <span className="text-[10px] text-slate-500 ml-2 shrink-0">
                    {mod.file_count}f
                  </span>
                </div>
                <div className="text-[10px] text-slate-600 mt-0.5 truncate">
                  {mod.path}
                </div>
                {collab &&
                  mod.collaboration_signals &&
                  mod.collaboration_signals.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-1.5">
                      {mod.collaboration_signals.map((s) => (
                        <CollabBadge key={s} signal={s} />
                      ))}
                    </div>
                  )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Collaboration notes */}
      {collab && <CollabNotes notes={data.collaboration_notes} />}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Flow Agent Card
// ---------------------------------------------------------------------------

function FlowCard({
  data,
  collab,
}: {
  data: FlowAgentResult;
  collab?: boolean;
}) {
  if (!data?.status) return <EmptyAgent name="Flow Agent" />;
  if (data.status === "error")
    return <ErrorAgent error={data.error ?? "Unknown error"} />;
  if (data.status === "empty")
    return (
      <div className="py-6 text-center text-slate-600 text-sm">
        No flow data available.
      </div>
    );

  const confidencePct = data.confidence ? Math.round(data.confidence * 100) : 0;
  const basisColor =
    data.confidence_basis === "call_graph"
      ? "text-emerald-400"
      : data.confidence_basis === "semantic"
        ? "text-blue-400"
        : data.confidence_basis === "import"
          ? "text-amber-400"
          : "text-slate-500";

  return (
    <div className="mt-4 space-y-4">
      {data.summary && (
        <p className="text-sm text-slate-400 leading-relaxed">{data.summary}</p>
      )}

      <div className="grid grid-cols-3 gap-3">
        <div className="rounded-lg border border-white/5 bg-slate-800/40 px-3 py-2.5 text-center">
          <div className={cn("text-lg font-bold", basisColor)}>
            {confidencePct}%
          </div>
          <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">
            Confidence
          </div>
        </div>
        <div className="rounded-lg border border-white/5 bg-slate-800/40 px-3 py-2.5 text-center">
          <div className="text-lg font-bold text-white">
            {data.files_with_edges ?? 0}
          </div>
          <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">
            Connected
          </div>
        </div>
        <div className="rounded-lg border border-white/5 bg-slate-800/40 px-3 py-2.5 text-center">
          <div className="text-lg font-bold text-white">
            {data.entrypoints?.length ?? 0}
          </div>
          <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">
            Entrypoints
          </div>
        </div>
      </div>

      {/* Entrypoints */}
      {data.entrypoints && data.entrypoints.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2">
            Entrypoints
          </h4>
          <div className="space-y-1.5">
            {data.entrypoints.slice(0, 3).map((ep, i) => (
              <div
                key={ep.path}
                className="flex items-center justify-between rounded-lg border border-white/5 bg-slate-800/30 px-3 py-2"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-[10px] text-slate-600 font-mono w-4 shrink-0">
                    #{i + 1}
                  </span>
                  <span className="text-sm font-medium text-white truncate">
                    {ep.name}
                  </span>
                </div>
                <div className="flex items-center gap-2 shrink-0 ml-2">
                  {collab && ep.risk_level && ep.risk_level !== "low" && (
                    <RiskBadge level={ep.risk_level} />
                  )}
                  <span className="text-[10px] font-semibold text-indigo-400">
                    {Math.round(ep.confidence * 100)}%
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Workflows */}
      {data.workflows && data.workflows.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2">
            Primary Workflow
          </h4>
          {data.workflows.slice(0, 1).map((wf) => (
            <div
              key={wf.id}
              className={cn(
                "rounded-lg border px-3 py-3",
                collab && wf.risk_label === "high"
                  ? "border-rose-500/20 bg-rose-500/5"
                  : collab && wf.risk_label === "medium"
                    ? "border-amber-500/20 bg-amber-500/5"
                    : "border-white/5 bg-slate-800/30"
              )}
            >
              <div className="flex items-center justify-between mb-2">
                <p className="text-xs text-slate-400">{wf.explanation}</p>
                {collab && wf.risk_label && (
                  <span className="ml-2 shrink-0">
                    <RiskBadge level={wf.risk_label} />
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1">
                {wf.steps.slice(0, 7).map((step, i) => (
                  <span key={i} className="flex items-center gap-1">
                    <span
                      className={cn(
                        "text-[11px] rounded px-1.5 py-0.5",
                        collab && step.risk_level === "high"
                          ? "text-rose-300 bg-rose-500/20"
                          : collab && step.is_untested
                            ? "text-amber-300 bg-amber-500/15"
                            : "text-white bg-slate-700/60"
                      )}
                    >
                      {step.file}
                    </span>
                    {i < Math.min(wf.steps.length - 1, 6) && (
                      <ArrowRight className="h-3 w-3 text-slate-600" />
                    )}
                  </span>
                ))}
              </div>
              {collab &&
                wf.collaboration_signals &&
                wf.collaboration_signals.length > 0 && (
                  <div className="flex flex-wrap gap-1 mt-2">
                    {wf.collaboration_signals.map((s) => (
                      <CollabBadge key={s} signal={s} />
                    ))}
                  </div>
                )}
            </div>
          ))}
        </div>
      )}

      {collab && <CollabNotes notes={data.collaboration_notes} />}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Risk Agent Card
// ---------------------------------------------------------------------------

function RiskCard({
  data,
  collab,
}: {
  data: RiskAgentResult;
  collab?: boolean;
}) {
  if (!data?.status) return <EmptyAgent name="Risk Agent" />;
  if (data.status === "error")
    return <ErrorAgent error={data.error ?? "Unknown error"} />;
  if (data.status === "empty")
    return (
      <div className="py-6 text-center text-slate-600 text-sm">
        No risk data available.
      </div>
    );

  const dist = data.risk_distribution ?? { high: 0, medium: 0, low: 0 };

  return (
    <div className="mt-4 space-y-4">
      {data.summary && (
        <p className="text-sm text-slate-400 leading-relaxed">{data.summary}</p>
      )}

      <div className="grid grid-cols-4 gap-3">
        <div className="rounded-lg border border-white/5 bg-slate-800/40 px-3 py-2.5 text-center">
          <div className="text-lg font-bold text-white">
            {data.total_analyzed ?? 0}
          </div>
          <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">
            Analyzed
          </div>
        </div>
        <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 px-3 py-2.5 text-center">
          <div className="text-lg font-bold text-rose-400">{dist.high}</div>
          <div className="text-[10px] text-rose-500/70 uppercase tracking-wider mt-0.5">
            High
          </div>
        </div>
        <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 px-3 py-2.5 text-center">
          <div className="text-lg font-bold text-amber-400">{dist.medium}</div>
          <div className="text-[10px] text-amber-500/70 uppercase tracking-wider mt-0.5">
            Medium
          </div>
        </div>
        <div className="rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-3 py-2.5 text-center">
          <div className="text-lg font-bold text-emerald-400">{dist.low}</div>
          <div className="text-[10px] text-emerald-500/70 uppercase tracking-wider mt-0.5">
            Low
          </div>
        </div>
      </div>

      {/* Compound risks (collaboration mode) */}
      {collab && data.compound_risks && data.compound_risks.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-red-400 uppercase tracking-wider mb-2 flex items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5" />
            Compound Risks (Critical Path + Untested)
          </h4>
          <div className="space-y-1.5">
            {data.compound_risks.slice(0, 4).map((r) => (
              <div
                key={r.path}
                className="flex items-center justify-between rounded-lg border border-red-500/20 bg-red-500/5 px-3 py-2"
              >
                <span className="text-sm font-medium text-white">{r.name}</span>
                <div className="flex items-center gap-2">
                  <CollabBadge signal="compound_risk" />
                  <span className="text-xs font-bold text-red-400 font-mono">
                    {r.risk_score}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Top risks */}
      {data.top_risks && data.top_risks.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2">
            Top Risk Files
          </h4>
          <div className="space-y-2">
            {data.top_risks.slice(0, 5).map((risk, i) => (
              <div
                key={risk.file_id}
                className={cn(
                  "rounded-lg border px-3 py-2.5",
                  collab && risk.compound_risk
                    ? "border-red-500/20 bg-red-500/5"
                    : collab && risk.is_on_critical_path
                      ? "border-orange-500/20 bg-orange-500/5"
                      : "border-white/5 bg-slate-800/30"
                )}
              >
                <div className="flex items-center justify-between mb-1.5">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-[10px] text-slate-600 font-mono w-4 shrink-0">
                      #{i + 1}
                    </span>
                    <span className="text-sm font-medium text-white truncate">
                      {risk.name}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 ml-2">
                    <RiskBadge level={risk.risk_level} />
                    <span className="text-xs font-bold text-white font-mono">
                      {risk.risk_score}
                    </span>
                  </div>
                </div>
                {collab &&
                  risk.collaboration_signals &&
                  risk.collaboration_signals.length > 0 && (
                    <div className="flex flex-wrap gap-1 mb-1.5">
                      {risk.collaboration_signals.map((s) => (
                        <CollabBadge key={s} signal={s} />
                      ))}
                    </div>
                  )}
                {collab && risk.impact_explanation && (
                  <p className="text-[11px] text-slate-500 leading-relaxed">
                    {risk.impact_explanation}
                  </p>
                )}
                {!collab && (
                  <div className="flex flex-wrap gap-1.5">
                    {risk.reasons.slice(0, 2).map((r, ri) => (
                      <span
                        key={ri}
                        className="text-[10px] text-slate-500 bg-slate-800/60 rounded px-1.5 py-0.5"
                      >
                        {r}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {collab && <CollabNotes notes={data.collaboration_notes} />}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Test Agent Card
// ---------------------------------------------------------------------------

function TestCard({
  data,
  collab,
}: {
  data: TestAgentResult;
  collab?: boolean;
}) {
  if (!data?.status) return <EmptyAgent name="Test Agent" />;
  if (data.status === "error")
    return <ErrorAgent error={data.error ?? "Unknown error"} />;
  if (data.status === "empty")
    return (
      <div className="py-6 text-center text-slate-600 text-sm">
        No test data available.
      </div>
    );

  const ratio = data.test_ratio ?? 0;
  const ratioPct = Math.round(ratio * 100);
  const ratioColor =
    ratioPct >= 30
      ? "text-emerald-400"
      : ratioPct >= 15
        ? "text-amber-400"
        : "text-rose-400";

  return (
    <div className="mt-4 space-y-4">
      {data.summary && (
        <p className="text-sm text-slate-400 leading-relaxed">{data.summary}</p>
      )}

      <div className="grid grid-cols-3 gap-3">
        <div className="rounded-lg border border-white/5 bg-slate-800/40 px-3 py-2.5 text-center">
          <div className={cn("text-lg font-bold", ratioColor)}>{ratioPct}%</div>
          <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">
            Test Ratio
          </div>
        </div>
        <div className="rounded-lg border border-white/5 bg-slate-800/40 px-3 py-2.5 text-center">
          <div className="text-lg font-bold text-white">
            {data.total_test_files ?? 0}
          </div>
          <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">
            Test Files
          </div>
        </div>
        <div
          className={cn(
            "rounded-lg border px-3 py-2.5 text-center",
            collab && (data.critical_untested_count ?? 0) > 0
              ? "border-red-500/20 bg-red-500/5"
              : "border-white/5 bg-slate-800/40"
          )}
        >
          <div
            className={cn(
              "text-lg font-bold",
              collab && (data.critical_untested_count ?? 0) > 0
                ? "text-red-400"
                : "text-rose-400"
            )}
          >
            {collab
              ? (data.critical_untested_count ?? data.untested_count ?? 0)
              : (data.untested_count ?? 0)}
          </div>
          <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">
            {collab ? "Critical Untested" : "Untested"}
          </div>
        </div>
      </div>

      {/* Untested files */}
      {data.top_untested_files && data.top_untested_files.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2">
            {collab ? "Priority Untested Files" : "Untested Files"}
          </h4>
          <div className="space-y-1.5">
            {data.top_untested_files.slice(0, 5).map((uf) => (
              <div
                key={uf.path}
                className={cn(
                  "rounded-lg border px-3 py-2",
                  collab && uf.test_priority === "critical"
                    ? "border-red-500/20 bg-red-500/5"
                    : collab && uf.test_priority === "high"
                      ? "border-orange-500/20 bg-orange-500/5"
                      : "border-white/5 bg-slate-800/30"
                )}
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-white truncate">
                    {uf.name}
                  </span>
                  <div className="flex items-center gap-2 shrink-0 ml-2">
                    {collab &&
                      uf.test_priority &&
                      uf.test_priority !== "normal" && (
                        <span
                          className={cn(
                            "text-[9px] font-bold rounded border px-1.5 py-0.5 uppercase",
                            uf.test_priority === "critical"
                              ? "text-red-400 border-red-500/20 bg-red-500/5"
                              : "text-orange-400 border-orange-500/20 bg-orange-500/5"
                          )}
                        >
                          {uf.test_priority}
                        </span>
                      )}
                    <RiskBadge level={uf.risk_level} />
                  </div>
                </div>
                {collab &&
                  uf.collaboration_signals &&
                  uf.collaboration_signals.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-1.5">
                      {uf.collaboration_signals.map((s) => (
                        <CollabBadge key={s} signal={s} />
                      ))}
                    </div>
                  )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Suggestions */}
      {data.suggestions && data.suggestions.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2">
            Suggestions
          </h4>
          <ul className="space-y-1.5">
            {data.suggestions.slice(0, collab ? 5 : 3).map((s, i) => (
              <li
                key={i}
                className={cn(
                  "flex items-start gap-2 text-sm rounded-lg px-3 py-2 border",
                  collab && i === 0 && s.startsWith("CRITICAL")
                    ? "text-red-300 border-red-500/20 bg-red-500/5"
                    : "text-slate-400 border-white/5 bg-slate-800/20"
                )}
              >
                <span className="text-indigo-400 mt-0.5 shrink-0">→</span>
                {s}
              </li>
            ))}
          </ul>
        </div>
      )}

      {collab && <CollabNotes notes={data.collaboration_notes} />}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Coordinator Card
// ---------------------------------------------------------------------------

function CoordinatorCard({ data }: { data: CoordinatorResult }) {
  if (!data?.summary) {
    return (
      <div className="py-8 text-center text-slate-600 text-sm">
        Coordinator output will appear after analysis completes.
      </div>
    );
  }
  return (
    <div className="mt-4 space-y-5">
      {/* Health + model badge */}
      <div className="flex items-center gap-3">
        <HealthBadge score={data.health_score} label={data.health_label} />
        {data.llm_used && data.llm_model ? (
          <span className="inline-flex items-center gap-1 text-[10px] text-slate-500 border border-white/5 rounded-full px-2 py-0.5">
            <Sparkles className="h-3 w-3 text-indigo-400" />
            {data.llm_model}
          </span>
        ) : (
          <span className="text-[10px] text-slate-600 border border-white/5 rounded-full px-2 py-0.5">
            Deterministic synthesis
          </span>
        )}
      </div>

      {/* Narrative Verdict — Jarvis-mode paragraph */}
      {data.narrative_verdict && (
        <div className="rounded-xl border border-indigo-500/20 bg-gradient-to-br from-indigo-500/5 to-violet-500/5 px-5 py-4">
          <div className="flex items-center gap-2 mb-2">
            <Brain className="h-4 w-4 text-indigo-400" />
            <span className="text-[11px] font-bold text-indigo-400 uppercase tracking-wider">
              Narrative Verdict
            </span>
          </div>
          <p className="text-sm text-slate-200 leading-relaxed">
            {data.narrative_verdict}
          </p>
        </div>
      )}

      {/* Cross-Agent Insights */}
      {data.cross_agent_insights && data.cross_agent_insights.length > 0 && (
        <div>
          <div className="flex items-center gap-2 mb-2.5">
            <GitMerge className="h-3.5 w-3.5 text-violet-400" />
            <h4 className="text-[11px] font-bold text-violet-400 uppercase tracking-wider">
              Cross-Agent Insights
            </h4>
          </div>
          <div className="space-y-2">
            {data.cross_agent_insights.map((insight, i) => (
              <div
                key={i}
                className="flex items-start gap-3 rounded-lg border border-violet-500/15 bg-violet-500/5 px-3 py-2.5"
              >
                <span className="text-violet-400 font-bold text-xs shrink-0 mt-0.5 font-mono">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <p className="text-sm text-slate-300 leading-relaxed">
                  {insight}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Overall Assessment (summary) */}
      <div className="rounded-lg border border-white/5 bg-slate-800/30 px-4 py-3">
        <div className="text-[10px] text-slate-500 uppercase tracking-wider mb-1.5 font-semibold">
          Overall Assessment
        </div>
        <p className="text-sm text-slate-400 leading-relaxed">{data.summary}</p>
      </div>

      {/* Key Insights */}
      {data.insights && data.insights.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2.5">
            Key Insights
          </h4>
          <div className="space-y-2">
            {data.insights.map((insight, i) => (
              <div
                key={i}
                className="flex items-start gap-3 rounded-lg border border-white/5 bg-slate-800/30 px-3 py-2.5"
              >
                <span className="text-indigo-400 font-bold text-sm shrink-0 mt-0.5">
                  {i + 1}
                </span>
                <p className="text-sm text-slate-300 leading-relaxed">
                  {insight}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Recommendations */}
      {data.recommendations && data.recommendations.length > 0 && (
        <div>
          <h4 className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2.5">
            Recommendations
          </h4>
          <div className="space-y-2">
            {data.recommendations.map((rec, i) => (
              <div
                key={i}
                className="flex items-start gap-3 rounded-lg border border-emerald-500/10 bg-emerald-500/5 px-3 py-2.5"
              >
                <TrendingUp className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                <p className="text-sm text-slate-300 leading-relaxed">{rec}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main AgentsClient
// ---------------------------------------------------------------------------

type Props = {
  repoId: string;
  initialResult: AgentAnalysisResult | null;
};

export function AgentsClient({ repoId, initialResult }: Props) {
  const [result, setResult] = useState<AgentAnalysisResult | null>(
    initialResult
  );
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [collabMode, setCollabMode] = useState(true);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const isRunning = running || result?.status === "running";
  const isCompleted = result?.status === "completed";
  const hasRefined = !!result?.refined_agents;

  // Poll while running
  useEffect(() => {
    if (!isRunning) {
      if (pollRef.current) clearInterval(pollRef.current);
      return;
    }
    pollRef.current = setInterval(async () => {
      try {
        const data = await getAgents(repoId);
        setResult(data);
        if (data.status !== "running") {
          setRunning(false);
          if (pollRef.current) clearInterval(pollRef.current);
        }
      } catch {
        /* ignore */
      }
    }, 2000);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [isRunning, repoId]);

  const handleRun = useCallback(async () => {
    setRunning(true);
    setError(null);
    try {
      await runAgents(repoId);
      setResult((prev) =>
        prev
          ? { ...prev, status: "running" }
          : {
              repo_id: repoId,
              status: "running",
              agents: { architecture: {}, flow: {}, risk: {}, test: {} } as any,
              refined_agents: undefined,
              coordinator: {
                summary: "",
                insights: [],
                recommendations: [],
                health_score: null,
                health_label: null,
              },
              generated_at: null,
            }
      );
    } catch (e: any) {
      setError(e.message ?? "Failed to start analysis");
      setRunning(false);
    }
  }, [repoId]);

  // Which agent data to show based on toggle
  const displayAgents =
    collabMode && hasRefined ? result!.refined_agents! : result?.agents;

  const timing = result?.timing;

  return (
    <div className="space-y-5 animate-in fade-in duration-500">
      {/* ── Header bar ─────────────────────────────────────────────────────── */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-white/5 bg-slate-900/60 px-5 py-4">
        <div className="flex items-center gap-4">
          <div className="h-10 w-10 rounded-xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center">
            <Bot className="h-5 w-5 text-indigo-400" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">
              Multi-Agent Analysis
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              {isRunning
                ? "Running two-pass collaboration — results appear automatically…"
                : isCompleted && result?.generated_at
                  ? `Last run: ${new Date(result.generated_at).toLocaleString()} · ${result.duration_ms}ms`
                  : "Run the analysis to get structured intelligence from all agents."}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {result?.status && <StatusBadge status={result.status} />}
          {isCompleted && result?.coordinator && (
            <HealthBadge
              score={result.coordinator.health_score}
              label={result.coordinator.health_label}
            />
          )}
          <Button
            variant="primary"
            size="sm"
            onClick={handleRun}
            disabled={isRunning}
            className="gap-2"
          >
            {isRunning ? (
              <>
                <RefreshCw className="h-4 w-4 animate-spin" />
                Running…
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
                Run Multi-Agent Analysis
              </>
            )}
          </Button>
        </div>
      </div>

      {/* ── Error ──────────────────────────────────────────────────────────── */}
      {error && (
        <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 px-4 py-3 text-sm text-rose-400 flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      {/* ── Collaboration mode toggle (shown when refined data exists) ─────── */}
      {isCompleted && hasRefined && (
        <div className="flex items-center justify-between rounded-xl border border-white/5 bg-slate-900/40 px-5 py-3">
          <div className="flex items-center gap-3">
            <GitMerge className="h-4 w-4 text-violet-400" />
            <div>
              <span className="text-sm font-semibold text-white">
                Collaboration Mode
              </span>
              <p className="text-xs text-slate-500 mt-0.5">
                {collabMode
                  ? "Showing Pass 2 — agents refined using shared context"
                  : "Showing Pass 1 — independent agent outputs"}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {timing && (
              <span className="text-[10px] text-slate-600 border border-white/5 rounded px-2 py-1">
                P1: {timing.pass1_ms}ms · P2: {timing.pass2_ms}ms
              </span>
            )}
            <button
              onClick={() => setCollabMode((v) => !v)}
              className={cn(
                "relative inline-flex h-6 w-11 items-center rounded-full transition-colors border",
                collabMode
                  ? "bg-violet-500/30 border-violet-500/40"
                  : "bg-slate-700/40 border-slate-700/40"
              )}
            >
              <span
                className={cn(
                  "inline-block h-4 w-4 rounded-full transition-transform",
                  collabMode
                    ? "translate-x-6 bg-violet-400"
                    : "translate-x-1 bg-slate-500"
                )}
              />
            </button>
            <span
              className={cn(
                "text-xs font-semibold",
                collabMode ? "text-violet-400" : "text-slate-500"
              )}
            >
              {collabMode ? "ON" : "OFF"}
            </span>
          </div>
        </div>
      )}

      {/* ── Running skeleton ───────────────────────────────────────────────── */}
      {isRunning && !isCompleted && (
        <div className="space-y-3">
          <div className="text-center text-xs text-slate-500 py-2">
            <RefreshCw className="inline h-3.5 w-3.5 animate-spin mr-1.5" />
            Pass 1: Independent analysis → Pass 2: Collaborative refinement…
          </div>
          <div className="grid grid-cols-2 gap-4">
            {[
              "Architecture Agent",
              "Flow Agent",
              "Risk Agent",
              "Test Agent",
            ].map((name) => (
              <div
                key={name}
                className="rounded-xl border border-white/5 bg-slate-900/60 p-5 animate-pulse"
              >
                <div className="flex items-center gap-3 mb-4">
                  <div className="h-4 w-4 rounded bg-slate-700" />
                  <div className="h-4 w-32 rounded bg-slate-700" />
                </div>
                <div className="space-y-2">
                  <div className="h-3 w-full rounded bg-slate-800" />
                  <div className="h-3 w-4/5 rounded bg-slate-800" />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Agent cards ────────────────────────────────────────────────────── */}
      {(!isRunning || isCompleted) && displayAgents && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <SectionCard
            title="Architecture Agent"
            icon={<Layers className="h-4 w-4" />}
            status={displayAgents.architecture?.status}
            collabStatus={
              collabMode
                ? displayAgents.architecture?.collaboration_status
                : undefined
            }
          >
            {collabMode && hasRefined && (
              <PassLabel pass={2} timing={timing?.pass2_ms} />
            )}
            <ArchitectureCard
              data={
                (displayAgents.architecture as ArchitectureAgentResult) ?? {}
              }
              collab={collabMode && hasRefined}
            />
          </SectionCard>

          <SectionCard
            title="Flow Agent"
            icon={<Workflow className="h-4 w-4" />}
            status={displayAgents.flow?.status}
            collabStatus={
              collabMode ? displayAgents.flow?.collaboration_status : undefined
            }
          >
            {collabMode && hasRefined && (
              <PassLabel pass={2} timing={timing?.pass2_ms} />
            )}
            <FlowCard
              data={(displayAgents.flow as FlowAgentResult) ?? {}}
              collab={collabMode && hasRefined}
            />
          </SectionCard>

          <SectionCard
            title="Risk Agent"
            icon={<ShieldAlert className="h-4 w-4" />}
            status={displayAgents.risk?.status}
            collabStatus={
              collabMode ? displayAgents.risk?.collaboration_status : undefined
            }
          >
            {collabMode && hasRefined && (
              <PassLabel pass={2} timing={timing?.pass2_ms} />
            )}
            <RiskCard
              data={(displayAgents.risk as RiskAgentResult) ?? {}}
              collab={collabMode && hasRefined}
            />
          </SectionCard>

          <SectionCard
            title="Test Agent"
            icon={<TestTube2 className="h-4 w-4" />}
            status={displayAgents.test?.status}
            collabStatus={
              collabMode ? displayAgents.test?.collaboration_status : undefined
            }
          >
            {collabMode && hasRefined && (
              <PassLabel pass={2} timing={timing?.pass2_ms} />
            )}
            <TestCard
              data={(displayAgents.test as TestAgentResult) ?? {}}
              collab={collabMode && hasRefined}
            />
          </SectionCard>
        </div>
      )}

      {/* ── Coordinator ────────────────────────────────────────────────────── */}
      {(!isRunning || isCompleted) && (
        <SectionCard
          title="Coordinator Agent"
          icon={<Brain className="h-4 w-4" />}
          status={isCompleted ? "completed" : result?.status}
        >
          <CoordinatorCard
            data={
              result?.coordinator ?? {
                summary: "",
                insights: [],
                recommendations: [],
                health_score: null,
                health_label: null,
              }
            }
          />
        </SectionCard>
      )}

      {/* ── Agent Debate Log ───────────────────────────────────────────────── */}
      {isCompleted &&
        (result?.coordinator?.debate_log?.challenge_count ?? 0) > 0 && (
          <div className="rounded-xl border border-violet-500/20 bg-violet-950/10 overflow-hidden">
            <div className="px-5 py-3.5 flex items-center gap-3 border-b border-white/5">
              <GitMerge className="h-4 w-4 text-violet-400" />
              <span className="text-sm font-semibold text-white">
                Agent Debate
              </span>
              <span className="inline-flex items-center gap-1 rounded-full border border-violet-500/20 bg-violet-500/5 px-2 py-0.5 text-[10px] font-semibold text-violet-400">
                {result?.coordinator?.debate_log?.challenge_count ?? 0}{" "}
                challenge(s)
              </span>
            </div>
            <div className="px-5 py-4 space-y-3">
              {result?.coordinator?.debate_log?.challenges?.map(
                (c: any, i: number) => (
                  <div
                    key={i}
                    className={cn(
                      "rounded-lg border px-3 py-2.5",
                      c.severity === "high"
                        ? "border-rose-500/20 bg-rose-500/5"
                        : c.severity === "medium"
                          ? "border-amber-500/20 bg-amber-500/5"
                          : "border-slate-700/30 bg-slate-800/20"
                    )}
                  >
                    <div className="flex items-center gap-2 mb-1">
                      <span className="text-[10px] font-bold text-violet-400">
                        {c.challenger}
                      </span>
                      <span className="text-[10px] text-slate-600">
                        challenges
                      </span>
                      <span className="text-[10px] font-bold text-slate-400">
                        {c.challenged}
                      </span>
                      <span
                        className={cn(
                          "ml-auto text-[9px] font-bold rounded border px-1.5 py-0.5 uppercase",
                          c.severity === "high"
                            ? "text-rose-400 border-rose-500/20"
                            : c.severity === "medium"
                              ? "text-amber-400 border-amber-500/20"
                              : "text-slate-500 border-slate-700/30"
                        )}
                      >
                        {c.severity}
                      </span>
                    </div>
                    <p className="text-xs text-slate-400 leading-relaxed">
                      {c.claim}
                    </p>
                  </div>
                )
              )}
              {result?.coordinator?.debate_log?.resolution && (
                <div className="rounded-lg border border-indigo-500/20 bg-indigo-500/5 px-3 py-2.5">
                  <div className="text-[10px] font-bold text-indigo-400 mb-1">
                    Resolution
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {result?.coordinator?.debate_log?.resolution}
                  </p>
                </div>
              )}
            </div>
          </div>
        )}

      {/* ── Confidence Evolution ───────────────────────────────────────────── */}
      {isCompleted && result?.confidence_evolution?.has_previous && (
        <div
          className={cn(
            "rounded-xl border px-5 py-3.5 flex items-center gap-3",
            result.confidence_evolution.trend === "improved"
              ? "border-emerald-500/20 bg-emerald-500/5"
              : result.confidence_evolution.trend === "declined"
                ? "border-rose-500/20 bg-rose-500/5"
                : "border-slate-700/30 bg-slate-800/20"
          )}
        >
          {result.confidence_evolution.trend === "improved" ? (
            <TrendingUp className="h-4 w-4 text-emerald-400 shrink-0" />
          ) : result.confidence_evolution.trend === "declined" ? (
            <TrendingDown className="h-4 w-4 text-rose-400 shrink-0" />
          ) : (
            <Minus className="h-4 w-4 text-slate-500 shrink-0" />
          )}
          <p
            className={cn(
              "text-sm font-medium",
              result.confidence_evolution.trend === "improved"
                ? "text-emerald-300"
                : result.confidence_evolution.trend === "declined"
                  ? "text-rose-300"
                  : "text-slate-400"
            )}
          >
            {result.confidence_evolution.message}
          </p>
          {result.confidence_evolution.previous_run_at && (
            <span className="ml-auto text-[10px] text-slate-600 shrink-0">
              vs{" "}
              {new Date(
                result.confidence_evolution.previous_run_at
              ).toLocaleDateString()}
            </span>
          )}
        </div>
      )}

      {/* ── Footer ─────────────────────────────────────────────────────────── */}
      {isCompleted && result?.duration_ms && (
        <p className="text-center text-[11px] text-slate-700">
          Two-pass analysis completed in{" "}
          {(result.duration_ms / 1000).toFixed(1)}s
          {timing &&
            ` (Pass 1: ${timing.pass1_ms}ms · Pass 2: ${timing.pass2_ms}ms · Coordinator: ${timing.coordinator_ms}ms)`}
        </p>
      )}
    </div>
  );
}
