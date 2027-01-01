"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { generateGuidedDemo, type GuidedDemoResult } from "@/lib/api";
import { RawDataViewer } from "@/components/common/RawDataViewer";
import { Button } from "@/components/common/Button";
import { cn } from "@/lib/utils";
import {
  Presentation,
  RefreshCw,
  ChevronDown,
  ChevronRight,
  Copy,
  Check,
  GitBranch,
  Workflow,
  Zap,
  Flame,
  FileCode,
  BookOpen,
  AlertTriangle,
  Layers,
  ExternalLink,
  MessageSquare,
  Clock,
  Sparkles,
  Shield,
  Star,
  ArrowRight,
  Play,
  Brain,
} from "lucide-react";

type Props = {
  repoId: string;
  initialResult: GuidedDemoResult | null;
};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function Badge({
  children,
  color = "slate",
}: {
  children: React.ReactNode;
  color?: string;
}) {
  const colors: Record<string, string> = {
    indigo: "border-indigo-500/30 bg-indigo-500/10 text-indigo-400",
    emerald: "border-emerald-500/30 bg-emerald-500/10 text-emerald-400",
    amber: "border-amber-500/30 bg-amber-500/10 text-amber-400",
    rose: "border-rose-500/30 bg-rose-500/10 text-rose-400",
    violet: "border-violet-500/30 bg-violet-500/10 text-violet-400",
    cyan: "border-cyan-500/30 bg-cyan-500/10 text-cyan-400",
    slate: "border-slate-500/30 bg-slate-500/10 text-slate-400",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider",
        colors[color] || colors.slate
      )}
    >
      {children}
    </span>
  );
}

function ConfidenceBadge({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const color = pct >= 80 ? "emerald" : pct >= 60 ? "amber" : "slate";
  return <Badge color={color}>{pct}% confidence</Badge>;
}

function CopyButton({ text, label = "" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  };
  return (
    <button
      onClick={copy}
      className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[10px] text-slate-600 hover:text-slate-300 hover:bg-white/5 transition-colors border border-white/5"
      title="Copy to clipboard"
    >
      {copied ? (
        <Check size={11} className="text-emerald-400" />
      ) : (
        <Copy size={11} />
      )}
      {label && <span>{copied ? "Copied!" : label}</span>}
    </button>
  );
}

function SectionHeader({
  icon,
  title,
  subtitle,
}: {
  icon: React.ReactNode;
  title: string;
  subtitle?: string;
}) {
  return (
    <div className="flex items-center gap-2.5 mb-4">
      <div className="shrink-0">{icon}</div>
      <div>
        <h2 className="text-sm font-bold text-white">{title}</h2>
        {subtitle && (
          <p className="text-[11px] text-slate-500 mt-0.5">{subtitle}</p>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Hero / Header
// ---------------------------------------------------------------------------

function HeroSection({
  result,
  repoId,
  onRegenerate,
  loading,
}: {
  result: GuidedDemoResult;
  repoId: string;
  onRegenerate: () => void;
  loading: boolean;
}) {
  const s = result.summary;
  const isLLM = result.generation_mode === "llm_enhanced";
  const genTime = useMemo(
    () =>
      result.generated_at
        ? result.generated_at.replace("T", " ").slice(0, 19) + " UTC"
        : "",
    [result.generated_at]
  );

  return (
    <div className="rounded-xl border border-indigo-500/20 bg-gradient-to-br from-indigo-950/40 to-slate-950/60 p-6 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge color={isLLM ? "indigo" : "slate"}>
              {isLLM ? "✦ AI Enhanced" : "⚙ Deterministic"}
            </Badge>
            <Badge color="slate">
              <Clock size={9} className="mr-1" />
              {genTime}
            </Badge>
            <Badge color="violet">{s.project_type}</Badge>
            {s.archetype_confidence === "high" && (
              <Badge color="emerald">High Confidence</Badge>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {s.detected_languages.slice(0, 3).map((l: string, i: number) => (
              <span
                key={`${l}-${i}`}
                className="rounded border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[10px] font-mono text-slate-300"
              >
                {l}
              </span>
            ))}
            {(s as any).frameworks?.slice(0, 3).map((f: string, i: number) => (
              <span
                key={`${f}-${i}`}
                className="rounded border border-cyan-500/20 bg-cyan-500/5 px-2 py-0.5 text-[10px] font-mono text-cyan-400"
              >
                {f}
              </span>
            ))}
          </div>
        </div>
        <Button
          onClick={onRegenerate}
          disabled={loading}
          variant="outline"
          size="sm"
          className="text-xs shrink-0"
        >
          <RefreshCw
            size={12}
            className={cn("mr-1.5", loading && "animate-spin")}
          />
          Regenerate
        </Button>
      </div>

      {/* Architecture style */}
      <div className="text-xs text-slate-400 border-l-2 border-indigo-500/40 pl-3">
        {s.architecture_style}
      </div>

      {/* Quick nav */}
      <div className="flex flex-wrap gap-2 pt-1 border-t border-white/5">
        {[
          {
            label: "Knowledge Graph",
            href: result.links.graph,
            icon: <GitBranch size={12} />,
            color: "text-cyan-400",
          },
          {
            label: "Execution Map",
            href: result.links.flows,
            icon: <Workflow size={12} />,
            color: "text-violet-400",
          },
          {
            label: "Hotspots",
            href: result.links.hotspots,
            icon: <Flame size={12} />,
            color: "text-rose-400",
          },
          {
            label: "PR Impact",
            href: result.links.impact,
            icon: <Zap size={12} />,
            color: "text-amber-400",
          },
          {
            label: "Ask Repo",
            href: result.links.chat,
            icon: <MessageSquare size={12} />,
            color: "text-indigo-400",
          },
        ].map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg border border-white/5 bg-white/[0.02] px-2.5 py-1.5 text-[11px] font-medium transition-colors hover:bg-white/[0.05]",
              item.color
            )}
          >
            {item.icon}
            {item.label}
          </Link>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2-Minute Demo Script Card
// ---------------------------------------------------------------------------

function DemoScriptCard({ result }: { result: GuidedDemoResult }) {
  const s = result.summary as any;
  const impressive = (result as any).impressive;

  const bullets = [
    s.what_it_does,
    s.architecture_style,
    s.main_flow_summary ? `Main flow: ${s.main_flow_summary}` : null,
    ...(impressive?.points?.slice(0, 2) || []),
  ].filter(Boolean) as string[];

  // Split presentation_script into narrative + analysis block
  const rawScript = s.presentation_script ?? "";
  const analysisMarker = "🧠 Analysis:";
  const analysisIdx = rawScript.indexOf(analysisMarker);

  const narrativePart =
    analysisIdx >= 0 ? rawScript.slice(0, analysisIdx).trim() : rawScript;

  const analysisPart =
    analysisIdx >= 0
      ? rawScript.slice(analysisIdx + analysisMarker.length).trim()
      : "";

  // Parse bullet lines from analysis block
  const analysisLines = analysisPart
    .split("\n")
    .map((l: string) => l.replace(/^[•\-]\s*/, "").trim())
    .filter(Boolean);

  // Build flow steps for the execution path strip
  const flowSteps = s.main_flow_summary
    ? s.main_flow_summary.split(" → ").filter(Boolean)
    : [];

  return (
    <div className="rounded-xl border border-emerald-500/20 bg-emerald-950/10 p-5 space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Play size={15} className="text-emerald-400" />
          <h2 className="text-sm font-bold text-white">2-Minute Demo Script</h2>
          <Badge color="emerald">Say This</Badge>
        </div>
        <CopyButton text={rawScript} label="Copy Script" />
      </div>

      {/* Jarvis-mode narrative */}
      {narrativePart && (
        <div className="rounded-lg border border-emerald-500/15 bg-emerald-950/20 px-4 py-3 space-y-2">
          <div className="text-[10px] font-bold uppercase tracking-widest text-emerald-500/70">
            Say this to open your demo:
          </div>
          <p className="text-sm text-emerald-100 leading-relaxed italic">
            &ldquo;{narrativePart}&rdquo;
          </p>
        </div>
      )}

      {/* 🧠 Agent Analysis Block */}
      {analysisLines.length > 0 && (
        <div className="rounded-lg border border-violet-500/20 bg-violet-950/20 px-4 py-3 space-y-2">
          <div className="flex items-center gap-2 mb-1">
            <Brain size={13} className="text-violet-400" />
            <span className="text-[10px] font-bold uppercase tracking-widest text-violet-400">
              Agent Analysis
            </span>
          </div>
          <ul className="space-y-1.5">
            {analysisLines.map((line: string, i: number) => {
              // Colour-code by agent prefix
              const isFlow = line.startsWith("Flow Agent:");
              const isRisk = line.startsWith("Risk Agent:");
              const isTest = line.startsWith("Test Agent:");
              const dotColor = isFlow
                ? "bg-blue-400"
                : isRisk
                  ? "bg-rose-400"
                  : isTest
                    ? "bg-amber-400"
                    : "bg-violet-400";
              const textColor = isFlow
                ? "text-blue-300"
                : isRisk
                  ? "text-rose-300"
                  : isTest
                    ? "text-amber-300"
                    : "text-violet-300";
              return (
                <li key={i} className="flex items-start gap-2 text-xs">
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full mt-1.5 shrink-0",
                      dotColor
                    )}
                  />
                  <span className={cn("leading-relaxed", textColor)}>
                    {line}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {/* Execution flow intelligence strip */}
      {flowSteps.length > 0 && (
        <div className="rounded-lg border border-white/5 bg-slate-900/40 px-4 py-3 space-y-2">
          <div className="text-[10px] font-bold uppercase tracking-widest text-slate-500">
            Execution Path
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {flowSteps.map((step: string, i: number) => (
              <span key={i} className="flex items-center gap-1.5">
                <span className="rounded border border-indigo-500/20 bg-indigo-500/10 px-2 py-0.5 text-[11px] font-mono text-indigo-300">
                  {step}
                </span>
                {i < flowSteps.length - 1 && (
                  <ArrowRight size={11} className="text-slate-600 shrink-0" />
                )}
              </span>
            ))}
          </div>
          <p className="text-[11px] text-slate-500 leading-relaxed">
            Flow confidence is derived from static analysis signals.
            {s.main_flow_summary
              ? " Runtime behavior may differ — validate through testing."
              : " Re-index to improve execution path visibility."}
          </p>
        </div>
      )}

      {/* Key bullets */}
      <ul className="space-y-2">
        {bullets.slice(0, 5).map((b, i) => (
          <li key={i} className="flex items-start gap-2 text-xs text-slate-300">
            <ArrowRight
              size={12}
              className="text-emerald-400 mt-0.5 shrink-0"
            />
            {b}
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------------------
// What Makes This Impressive
// ---------------------------------------------------------------------------

function ImpressiveSection({
  impressive,
}: {
  impressive: { headline: string; points: string[] };
}) {
  if (!impressive?.points?.length) return null;
  return (
    <div className="rounded-xl border border-amber-500/20 bg-amber-950/10 p-5 space-y-3">
      <SectionHeader
        icon={<Star size={16} className="text-amber-400" />}
        title={impressive.headline}
        subtitle="Use these points to answer: 'Why is this not a basic project?'"
      />
      <ul className="space-y-2">
        {impressive.points.map((p, i) => (
          <li key={i} className="flex items-start gap-2 text-xs text-slate-300">
            <span className="h-4 w-4 rounded-full bg-amber-500/20 flex items-center justify-center text-[9px] font-bold text-amber-400 shrink-0 mt-0.5">
              {i + 1}
            </span>
            {p}
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Summary / What It Does
// ---------------------------------------------------------------------------

function SummarySection({ summary }: { summary: GuidedDemoResult["summary"] }) {
  const s = summary as any;
  return (
    <div className="rounded-xl border border-white/5 bg-slate-900/40 p-5 space-y-4">
      <SectionHeader
        icon={<BookOpen size={16} className="text-indigo-400" />}
        title="What This Repository Does"
        subtitle="Project purpose and architecture at a glance"
      />
      <p className="text-sm text-slate-200 leading-relaxed">
        {summary.what_it_does}
      </p>
      <div className="grid gap-3 sm:grid-cols-3 pt-2 border-t border-white/5">
        <div>
          <div className="text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-1">
            Project Type
          </div>
          <div className="text-sm text-slate-200 font-medium capitalize">
            {summary.project_type}
          </div>
        </div>
        <div>
          <div className="text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-1">
            Primary Language
          </div>
          <div className="text-sm text-slate-200">
            {s.primary_language || "Unknown"}
          </div>
        </div>
        <div>
          <div className="text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-1">
            Entry Point
          </div>
          <div className="text-sm font-mono text-slate-200">
            {s.entrypoint_file || "—"}
          </div>
        </div>
      </div>
      {summary.archetype_evidence?.length > 0 && (
        <div className="flex flex-wrap gap-1.5 pt-1">
          {summary.archetype_evidence.map((e: string, i: number) => (
            <span
              key={i}
              className="rounded-full border border-white/10 bg-white/[0.03] px-2.5 py-0.5 text-[10px] text-slate-400"
            >
              {e}
            </span>
          ))}
        </div>
      )}

      {/* Developer Raw Data Viewer */}
      <RawDataViewer data={summary} label="View raw intelligence data" />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Modules
// ---------------------------------------------------------------------------

function ModulesSection({ modules }: { modules: GuidedDemoResult["modules"] }) {
  const _LAYER_COLORS: Record<string, string> = {
    entry: "border-indigo-500/20 bg-indigo-500/5",
    api: "border-violet-500/20 bg-violet-500/5",
    service: "border-cyan-500/20 bg-cyan-500/5",
    data: "border-emerald-500/20 bg-emerald-500/5",
    frontend: "border-amber-500/20 bg-amber-500/5",
    infra: "border-slate-500/20 bg-slate-500/5",
    test: "border-slate-600/20 bg-slate-600/5",
    other: "border-white/5 bg-white/[0.02]",
  };
  const _LAYER_BADGE: Record<string, string> = {
    entry: "indigo",
    api: "violet",
    service: "cyan",
    data: "emerald",
    frontend: "amber",
    infra: "slate",
    test: "slate",
    other: "slate",
  };

  return (
    <div className="space-y-3">
      <SectionHeader
        icon={<Layers size={16} className="text-indigo-400" />}
        title="Architecture Overview"
        subtitle="Major modules and layers — ordered from entry to data"
      />
      <div className="grid gap-3 sm:grid-cols-2">
        {modules.map((mod) => {
          const layer = (mod as any).layer || "other";
          return (
            <div
              key={mod.directory}
              className={cn(
                "rounded-xl border p-4 space-y-2",
                _LAYER_COLORS[layer] || _LAYER_COLORS.other
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold text-slate-200">
                  {mod.name}
                </span>
                <div className="flex items-center gap-1.5">
                  <Badge color={_LAYER_BADGE[layer] || "slate"}>{layer}</Badge>
                  <span className="text-[10px] text-slate-600">
                    {mod.file_count} files
                  </span>
                </div>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                {mod.description}
              </p>
              {(mod as any).what_to_say && (
                <p className="text-[11px] text-slate-500 italic border-l border-white/10 pl-2">
                  Say: &ldquo;{(mod as any).what_to_say}&rdquo;
                </p>
              )}
              {mod.key_paths.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-1">
                  {mod.key_paths.slice(0, 3).map((p: string, i: number) => (
                    <span
                      key={`${p}-${i}`}
                      className="rounded border border-white/5 bg-white/[0.02] px-1.5 py-0.5 text-[10px] font-mono text-slate-500 truncate max-w-[160px]"
                    >
                      {p.split("/").slice(-2).join("/")}
                    </span>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Workflows
// ---------------------------------------------------------------------------

function WorkflowsSection({
  workflows,
  repoId,
}: {
  workflows: GuidedDemoResult["workflows"];
  repoId: string;
}) {
  return (
    <div className="space-y-3">
      <SectionHeader
        icon={<Workflow size={16} className="text-violet-400" />}
        title="Key Workflows"
        subtitle="Step-by-step execution paths through the system"
      />
      <div className="space-y-4">
        {workflows.map((wf, i) => {
          const steps = (wf as any).steps as string[] | undefined;
          const trigger = (wf as any).trigger as string | undefined;
          const whyMatters = (wf as any).why_it_matters as string | undefined;
          return (
            <div
              key={i}
              className="rounded-xl border border-white/5 bg-slate-900/40 p-5 space-y-3"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="h-6 w-6 rounded-full bg-violet-500/15 flex items-center justify-center text-[11px] font-bold text-violet-400 shrink-0">
                    {i + 1}
                  </span>
                  <span className="text-sm font-semibold text-slate-200">
                    {wf.name}
                  </span>
                </div>
                <ConfidenceBadge value={wf.confidence} />
              </div>
              {trigger && (
                <div className="text-[11px] text-slate-500">
                  <span className="font-semibold text-slate-400">
                    Trigger:{" "}
                  </span>
                  {trigger}
                </div>
              )}
              {steps && steps.length > 0 ? (
                <ol className="space-y-1.5">
                  {steps.map((step, si) => (
                    <li
                      key={si}
                      className="flex items-start gap-2 text-xs text-slate-300"
                    >
                      <span className="h-4 w-4 rounded bg-white/5 flex items-center justify-center text-[9px] font-bold text-slate-500 shrink-0 mt-0.5">
                        {si + 1}
                      </span>
                      {step}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-xs text-slate-400 leading-relaxed">
                  {wf.description}
                </p>
              )}
              {whyMatters && (
                <div className="rounded-lg border border-violet-500/10 bg-violet-500/5 px-3 py-2 text-[11px] text-violet-300/80">
                  <span className="font-semibold">Why it matters: </span>
                  {whyMatters}
                </div>
              )}
              <div className="flex flex-wrap gap-1">
                {wf.related_paths.slice(0, 3).map((p: string, si: number) => (
                  <span
                    key={`${p}-${si}`}
                    className="rounded border border-white/5 bg-white/[0.02] px-1.5 py-0.5 text-[10px] font-mono text-slate-500 truncate max-w-[200px]"
                  >
                    {p.split("/").slice(-2).join("/")}
                  </span>
                ))}
              </div>
              {wf.flow_link && (
                <Link
                  href={wf.flow_link}
                  className="inline-flex items-center gap-1.5 text-[11px] text-violet-400 hover:text-violet-300 transition-colors"
                >
                  <Workflow size={11} />
                  View in Execution Map
                  <ExternalLink size={10} />
                </Link>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Hotspots
// ---------------------------------------------------------------------------

function HotspotsSection({
  hotspots,
  repoId,
}: {
  hotspots: GuidedDemoResult["hotspots"];
  repoId: string;
}) {
  if (!hotspots.length) return null;
  return (
    <div className="space-y-3">
      <SectionHeader
        icon={<Flame size={16} className="text-rose-400" />}
        title="High-Risk Areas"
        subtitle="Files that require the most care when making changes"
      />
      <div className="space-y-2">
        {hotspots.map((h, i) => {
          const impactLabel = (h as any).impact_label || h.risk_level;
          const teacherExp = (h as any).teacher_explanation as
            | string
            | undefined;
          const changeImpact = (h as any).change_impact as string | undefined;
          const impactColor =
            impactLabel === "High Impact"
              ? "rose"
              : impactLabel === "Medium Impact"
                ? "amber"
                : "slate";
          return (
            <div
              key={i}
              className="rounded-xl border border-white/5 bg-slate-900/40 p-4 space-y-2"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2 min-w-0">
                  <AlertTriangle size={13} className="text-rose-400 shrink-0" />
                  <span className="text-xs font-mono text-slate-300 truncate">
                    {h.path}
                  </span>
                </div>
                <Badge color={impactColor}>{impactLabel}</Badge>
              </div>
              {teacherExp && (
                <p className="text-xs text-slate-400 leading-relaxed">
                  {teacherExp}
                </p>
              )}
              {changeImpact && (
                <div className="rounded border border-rose-500/10 bg-rose-500/5 px-2.5 py-1.5 text-[11px] text-rose-300/80">
                  <span className="font-semibold">If changed: </span>
                  {changeImpact}
                </div>
              )}
              <div className="flex gap-3 text-[10px] text-slate-600">
                {h.symbol_count > 0 && <span>{h.symbol_count} symbols</span>}
                {h.inbound_dependencies > 0 && (
                  <span>{h.inbound_dependencies} modules depend on this</span>
                )}
              </div>
            </div>
          );
        })}
      </div>
      <Link
        href={`/repos/${repoId}/hotspots`}
        className="inline-flex items-center gap-1.5 text-[11px] text-rose-400 hover:text-rose-300 transition-colors"
      >
        <Flame size={11} />
        View all hotspots
        <ExternalLink size={10} />
      </Link>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Starting Points
// ---------------------------------------------------------------------------

function StartingPointsSection({
  points,
  repoId,
}: {
  points: GuidedDemoResult["starting_points"];
  repoId: string;
}) {
  if (!points.length) return null;
  const _STEP_COLORS = [
    "indigo",
    "violet",
    "cyan",
    "emerald",
    "amber",
    "slate",
    "slate",
    "slate",
  ];
  const _LINK_ICONS: Record<string, React.ReactNode> = {
    flow: <Workflow size={11} />,
    files: <FileCode size={11} />,
    graph: <GitBranch size={11} />,
  };
  const _LINK_HREFS: Record<string, (repoId: string, path: string) => string> =
    {
      flow: (r, p) =>
        `/repos/${r}/flows?mode=file&query=${encodeURIComponent(p)}`,
      files: (r, p) => `/repos/${r}/files?path=${encodeURIComponent(p)}`,
      graph: (r, p) => `/repos/${r}/graph?view=files`,
    };

  return (
    <div className="space-y-3">
      <SectionHeader
        icon={<FileCode size={16} className="text-cyan-400" />}
        title="Where to Start Reading"
        subtitle="A step-by-step onboarding path for a new developer"
      />
      <div className="space-y-2">
        {points.map((sp, i) => {
          const stepLabel = (sp as any).step_label || `Step ${i + 1}`;
          const linkType = (sp as any).deep_link_type || "files";
          const color = _STEP_COLORS[i] || "slate";
          return (
            <div
              key={i}
              className="flex items-start gap-3 rounded-xl border border-white/5 bg-slate-900/40 p-3.5"
            >
              <div
                className={cn(
                  "h-6 w-6 rounded-full flex items-center justify-center text-[10px] font-bold shrink-0 mt-0.5",
                  `bg-${color}-500/15 text-${color}-400`
                )}
                style={{
                  backgroundColor: `rgba(99,102,241,0.1)`,
                  color: "#818cf8",
                }}
              >
                {i + 1}
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 mb-0.5">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                    {stepLabel}
                  </span>
                </div>
                <Link
                  href={`/repos/${repoId}/files?path=${encodeURIComponent(sp.path)}`}
                  className="text-xs font-mono text-slate-300 truncate mb-1 hover:text-cyan-400 hover:underline transition-colors block w-fit"
                >
                  {sp.path}
                </Link>
                <div className="text-[11px] text-slate-500">{sp.reason}</div>
              </div>
              <Link
                href={
                  _LINK_HREFS[linkType]?.(repoId, sp.path) ||
                  `/repos/${repoId}/files`
                }
                className="shrink-0 text-slate-600 hover:text-cyan-400 transition-colors mt-0.5"
                title={`Open in ${linkType}`}
              >
                {_LINK_ICONS[linkType] || <FileCode size={11} />}
              </Link>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Viva Q&A
// ---------------------------------------------------------------------------

const _CATEGORY_CONFIG: Record<
  string,
  { label: string; color: string; icon: React.ReactNode }
> = {
  purpose: { label: "Purpose", color: "indigo", icon: <BookOpen size={11} /> },
  architecture: {
    label: "Architecture",
    color: "violet",
    icon: <Layers size={11} />,
  },
  tech_stack: {
    label: "Tech Stack",
    color: "cyan",
    icon: <FileCode size={11} />,
  },
  execution_flow: {
    label: "Execution Flow",
    color: "violet",
    icon: <Workflow size={11} />,
  },
  hotspot: { label: "Risk Areas", color: "rose", icon: <Flame size={11} /> },
  reliability: {
    label: "Reliability",
    color: "emerald",
    icon: <Check size={11} />,
  },
  testing: { label: "Testing", color: "emerald", icon: <Check size={11} /> },
  scalability: {
    label: "Scalability",
    color: "amber",
    icon: <Zap size={11} />,
  },
  non_trivial: {
    label: "Non-Trivial",
    color: "amber",
    icon: <Star size={11} />,
  },
  defense: { label: "Defense", color: "rose", icon: <Shield size={11} /> },
};

function VivaCard({
  q,
  index,
}: {
  q: GuidedDemoResult["viva_questions"][0];
  index: number;
}) {
  const [open, setOpen] = useState(false);
  const category = (q as any).category || "purpose";
  const cfg = _CATEGORY_CONFIG[category] || _CATEGORY_CONFIG.purpose;
  const isDefense = category === "defense";

  return (
    <div
      className={cn(
        "rounded-xl border overflow-hidden",
        isDefense ? "border-rose-500/20" : "border-white/5"
      )}
    >
      {/* Header row — outer div, NOT a button, to avoid nested interactive elements */}
      <div
        className={cn(
          "flex items-start gap-3 px-4 py-3.5 transition-colors cursor-pointer",
          isDefense ? "hover:bg-rose-500/5" : "hover:bg-white/[0.02]"
        )}
      >
        {/* Expand toggle — takes up most of the row */}
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex items-start gap-3 flex-1 min-w-0 text-left"
          aria-expanded={open}
        >
          <span
            className={cn(
              "h-5 w-5 rounded-full flex items-center justify-center text-[10px] font-bold shrink-0 mt-0.5",
              `bg-${cfg.color}-500/15 text-${cfg.color}-400`
            )}
          >
            {index + 1}
          </span>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 mb-1">
              <Badge color={cfg.color}>
                {cfg.icon}
                <span className="ml-1">{cfg.label}</span>
              </Badge>
              {isDefense && <Badge color="rose">⚔ Defense</Badge>}
            </div>
            <p className="text-sm font-medium text-slate-200 mb-1">
              {q.question}
            </p>
            <p className="text-xs text-slate-400 leading-relaxed">
              {q.short_answer}
            </p>
          </div>
        </button>

        {/* Action buttons — siblings of the toggle, NOT nested inside it */}
        <div className="flex items-center gap-1 shrink-0 mt-0.5">
          <CopyButton text={`Q: ${q.question}\n\nA: ${q.long_answer}`} />
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="p-1 text-slate-500 hover:text-slate-300 transition-colors"
            aria-label={open ? "Collapse" : "Expand"}
          >
            {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          </button>
        </div>
      </div>

      {/* Expanded answer */}
      {open && (
        <div
          className={cn(
            "px-4 pb-4 border-t",
            isDefense ? "border-rose-500/10" : "border-white/5"
          )}
        >
          <div className="mt-3 text-xs text-slate-300 leading-relaxed bg-slate-950/40 rounded-lg p-3 border border-white/5 whitespace-pre-line">
            {q.long_answer}
          </div>
          <div className="mt-2 flex justify-end">
            <CopyButton text={q.long_answer} label="Copy Full Answer" />
          </div>
        </div>
      )}
    </div>
  );
}

function VivaSection({
  questions,
}: {
  questions: GuidedDemoResult["viva_questions"];
}) {
  const defenseQs = questions.filter((q) => (q as any).category === "defense");
  const otherQs = questions.filter((q) => (q as any).category !== "defense");

  return (
    <div className="space-y-4">
      <SectionHeader
        icon={<MessageSquare size={16} className="text-amber-400" />}
        title="Viva / Interview Questions"
        subtitle={`${questions.length} questions — click to expand full answers`}
      />

      {/* Defense questions highlighted */}
      {defenseQs.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-widest text-rose-400">
            <Shield size={12} />
            Defense Questions — If the teacher challenges you
          </div>
          {defenseQs.map((q, i) => (
            <VivaCard key={`d-${i}`} q={q} index={otherQs.length + i} />
          ))}
        </div>
      )}

      {/* Regular questions */}
      <div className="space-y-2">
        {otherQs.map((q, i) => (
          <VivaCard key={i} q={q} index={i} />
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Loading state
// ---------------------------------------------------------------------------

function LoadingState() {
  const [step, setStep] = useState(0);
  const steps = [
    "Analyzing repository structure…",
    "Detecting architecture patterns…",
    "Building workflow maps…",
    "Identifying hotspot areas…",
    "Preparing viva questions…",
  ];

  React.useEffect(() => {
    const t = setInterval(() => setStep((s) => (s + 1) % steps.length), 1800);
    return () => clearInterval(t);
  }, []);

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-indigo-500/20 bg-indigo-500/5 px-5 py-5 space-y-3">
        <div className="flex items-center gap-3">
          <RefreshCw
            size={16}
            className="text-indigo-400 animate-spin shrink-0"
          />
          <div>
            <div className="text-sm font-semibold text-indigo-300">
              {steps[step]}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              Generating your guided demo — this takes 5–15 seconds
            </div>
          </div>
        </div>
        <div className="flex gap-1">
          {steps.map((_, i) => (
            <div
              key={i}
              className={cn(
                "h-1 flex-1 rounded-full transition-colors duration-500",
                i <= step ? "bg-indigo-500" : "bg-white/5"
              )}
            />
          ))}
        </div>
      </div>
      <div className="space-y-3 animate-pulse">
        {[1, 2, 3].map((i) => (
          <div
            key={i}
            className="rounded-xl border border-white/5 bg-slate-900/40 p-5 space-y-2"
          >
            <div className="h-4 w-40 bg-white/5 rounded" />
            <div className="h-3 w-full bg-white/5 rounded" />
            <div className="h-3 w-3/4 bg-white/5 rounded" />
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Empty state
// ---------------------------------------------------------------------------

function EmptyState({
  onGenerate,
  loading,
}: {
  onGenerate: () => void;
  loading: boolean;
}) {
  return (
    <div className="rounded-xl border border-white/5 bg-slate-900/30 p-12 text-center space-y-6">
      <div className="flex justify-center">
        <div className="h-16 w-16 rounded-2xl bg-indigo-500/10 flex items-center justify-center text-indigo-400 ring-1 ring-indigo-500/20">
          <Presentation size={28} />
        </div>
      </div>
      <div className="space-y-2 max-w-lg mx-auto">
        <h3 className="text-base font-semibold text-white">Guided Demo</h3>
        <p className="text-sm text-slate-400 leading-relaxed">
          Generate a structured, AI-powered walkthrough of this repository —
          including architecture overview, step-by-step workflows, hotspot
          analysis, onboarding guide, and viva Q&A with answers.
        </p>
        <p className="text-xs text-slate-600">
          One click. No chat. No prompts. A complete structured report grounded
          in your actual code.
        </p>
      </div>
      <div className="flex flex-wrap justify-center gap-2 text-xs text-slate-500">
        {[
          "2-Min Demo Script",
          "Architecture Overview",
          "Key Workflows",
          "Hotspot Analysis",
          "Viva Q&A",
          "Defense Questions",
        ].map((f, i) => (
          <span
            key={`${f}-${i}`}
            className="rounded-full border border-white/5 px-3 py-1"
          >
            {f}
          </span>
        ))}
      </div>
      <Button
        onClick={onGenerate}
        disabled={loading}
        isLoading={loading}
        variant="primary"
        size="md"
        className="px-8"
      >
        <Sparkles size={15} className="mr-2" />
        Generate Guided Demo
      </Button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main client component
// ---------------------------------------------------------------------------

export function GuidedDemoClient({ repoId, initialResult }: Props) {
  const [result, setResult] = useState<GuidedDemoResult | null>(initialResult);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleGenerate = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await generateGuidedDemo(repoId);
      setResult(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Generation failed. Please try again."
      );
    } finally {
      setLoading(false);
    }
  };

  const impressive = (result as any)?.impressive;

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-xl border border-rose-500/20 bg-rose-500/5 px-5 py-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-sm text-rose-400">
            <AlertTriangle size={15} className="shrink-0" />
            {error}
          </div>
          <button
            onClick={() => setError(null)}
            className="text-rose-500/50 hover:text-rose-400 text-xs"
          >
            ✕
          </button>
        </div>
      )}

      {!result && !loading && (
        <EmptyState onGenerate={handleGenerate} loading={loading} />
      )}
      {loading && <LoadingState />}

      {result && !loading && (
        <div className="space-y-8">
          {/* Hero */}
          <HeroSection
            result={result}
            repoId={repoId}
            onRegenerate={handleGenerate}
            loading={loading}
          />

          {/* 2-Minute Demo Script */}
          <DemoScriptCard result={result} />

          {/* What Makes This Impressive */}
          {impressive && <ImpressiveSection impressive={impressive} />}

          {/* A. Summary */}
          <SummarySection summary={result.summary} />

          {/* B. Modules */}
          {(result.modules?.length ?? 0) > 0 && (
            <ModulesSection modules={result.modules} />
          )}

          {/* C. Workflows */}
          {(result.workflows?.length ?? 0) > 0 && (
            <WorkflowsSection workflows={result.workflows} repoId={repoId} />
          )}

          {/* D. Hotspots */}
          {(result.hotspots?.length ?? 0) > 0 && (
            <HotspotsSection hotspots={result.hotspots} repoId={repoId} />
          )}

          {/* E. Starting Points */}
          {(result.starting_points?.length ?? 0) > 0 && (
            <StartingPointsSection
              points={result.starting_points}
              repoId={repoId}
            />
          )}

          {/* F. Viva Q&A */}
          {(result.viva_questions?.length ?? 0) > 0 && (
            <VivaSection questions={result.viva_questions} />
          )}

          {/* Notes */}
          {(result.notes?.length ?? 0) > 0 && (
            <div className="rounded-xl border border-white/5 bg-slate-900/20 px-4 py-3 space-y-1">
              {(result.notes ?? []).map((note, i) => (
                <p
                  key={i}
                  className="text-[11px] text-slate-600 flex items-start gap-1.5"
                >
                  <span className="mt-0.5 shrink-0">•</span>
                  {note}
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
