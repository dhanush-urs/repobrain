"use client";

import React from "react";
import { cn } from "@/lib/utils";
import {
  Bot,
  Layers,
  Workflow,
  ShieldAlert,
  TestTube2,
  BookOpen,
  Wrench,
  Compass,
} from "lucide-react";
import { Card } from "@/components/common/Card";
import { EmptyState } from "@/components/common/EmptyState";
import { SystemSignals } from "@/components/repo/SystemSignals";
import type { SystemSignal } from "@/components/repo/SystemSignals";

type Props = {
  repoId: string;
  data: any;
  signals?: SystemSignal[];
  signalHint?: string;
  signalHintHref?: string;
};

export function AgentsLayout({
  repoId,
  data,
  signals,
  signalHint,
  signalHintHref,
}: Props) {
  // Derive all values from real API data — never hardcode
  const health = data?.health_score ?? data?.system_health ?? null;
  const healthPct = typeof health === "number" ? Math.round(health) : null;

  const breakdown: {
    label: string;
    value: number;
    tone: "success" | "warning" | "critical";
  }[] = data?.health_breakdown
    ? Object.entries(data.health_breakdown).map(([label, value]) => ({
        label: label.charAt(0).toUpperCase() + label.slice(1),
        value: Math.round(value as number),
        tone:
          (value as number) >= 70
            ? "success"
            : (value as number) >= 40
              ? "warning"
              : "critical",
      }))
    : [];

  const modules: string[] =
    data?.modules?.map((m: any) => m.name || m.path) ?? [];
  const flows: { label: string; confidence: string; basis: string }[] =
    data?.flows?.map((f: any) => ({
      label: f.name || f.label,
      confidence: `${Math.round((f.confidence ?? 0) * 100)}%`,
      basis: f.basis || "static_analysis",
    })) ?? [];

  const riskFiles: {
    file: string;
    risk: string;
    tone: "critical" | "warning";
  }[] =
    data?.risk_files?.map((r: any) => ({
      file: r.path?.split("/").pop() || r.file,
      risk: r.risk_level || r.risk,
      tone: (r.risk_level || r.risk || "").toLowerCase().includes("critical")
        ? "critical"
        : "warning",
    })) ?? [];

  const riskInsight: string | null = data?.risk_insight ?? null;

  const testGaps: { file: string; priority: string }[] =
    data?.test_gaps?.map((t: any) => ({
      file: t.path?.split("/").pop() || t.file,
      priority: t.priority || "HIGH",
    })) ?? [];

  // If no data at all, show empty state
  if (!data) {
    return (
      <div className="flex justify-center">
        <div className="w-full max-w-5xl py-12">
          <EmptyState
            icon={<Bot size={18} className="opacity-40" />}
            title="No agent data"
            description="Agent diagnostics haven't run for this repository. Trigger a full analysis to generate insights."
          />
        </div>
      </div>
    );
  }

  return (
    <div className="flex justify-center">
      <div className="w-full max-w-5xl space-y-6">
        <header className="secondary-focus">
          <h1 className="text-title">Agents</h1>
          <p className="text-body">System analysis and module diagnostics</p>
          {riskInsight && (
            <p className="mt-1 text-meta text-warning font-medium">
              {riskInsight}
            </p>
          )}
        </header>

        {/* System signals */}
        {signals && signals.length > 0 && (
          <SystemSignals
            signals={signals}
            hint={signalHint}
            hintHref={signalHintHref}
          />
        )}

        {/* SYSTEM HEALTH — only shown when real data is available */}
        {(healthPct !== null || breakdown.length > 0) && (
          <Card className="flex items-center justify-between p-8 primary-focus bg-transparent mb-6 shadow-none">
            {healthPct !== null && (
              <>
                <div className="flex flex-col items-center gap-2">
                  <span className="text-meta font-medium uppercase tracking-widest text-muted">
                    System Health
                  </span>
                  <span
                    className="text-[32px] font-medium tracking-tighter text-foreground cursor-help"
                    title="Score formula: Architecture 30% · Documentation 20% · Testing 20% · Coupling 15% · Complexity 15%"
                  >
                    {healthPct}%
                  </span>
                  <span className="text-[9px] text-muted/50 text-center max-w-[160px] leading-relaxed">
                    Architecture · Docs · Testing · Coupling · Complexity
                  </span>
                </div>
                <div className="h-16 w-px bg-border hidden sm:block mx-8" />
              </>
            )}

            {breakdown.length > 0 && (
              <div className="flex-1 max-w-lg space-y-4">
                {breakdown.map((item) => (
                  <div key={item.label} className="space-y-1.5">
                    <div className="flex items-center justify-between text-meta uppercase font-medium tracking-widest">
                      <span className="text-muted">{item.label}</span>
                      <span
                        className={cn(
                          "tabular-nums",
                          item.tone === "success"
                            ? "text-success"
                            : item.tone === "warning"
                              ? "text-warning"
                              : "text-critical"
                        )}
                      >
                        {item.value}%
                      </span>
                    </div>
                    <div className="h-1 w-full bg-white/[0.03] rounded-full overflow-hidden">
                      <div
                        className={cn(
                          "h-full transition-minimal",
                          item.tone === "success"
                            ? "bg-success"
                            : item.tone === "warning"
                              ? "bg-warning"
                              : "bg-critical"
                        )}
                        style={{ width: `${item.value}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        )}

        {/* MAIN GRID — always render all sections; show empty-state when no data */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 secondary-focus">
          {/* Architecture */}
          <SectionCard
            title="Architecture"
            icon={<Layers size={14} className="text-info" />}
          >
            {modules.length > 0 ? (
              <ul className="space-y-2">
                {modules.slice(0, 6).map((mod, i) => (
                  <li
                    key={i}
                    className="flex items-center gap-3 p-2 rounded-[4px] bg-white/[0.02] border border-border"
                  >
                    <div className="h-1 w-1 rounded-full bg-info/60 shrink-0" />
                    <span className="text-body font-medium text-foreground truncate">
                      {mod}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="flex items-center justify-center py-6 text-center">
                <p className="text-[12px] text-muted">
                  {data?.status === "running"
                    ? "Architecture analysis in progress…"
                    : "No module data yet. Run a full analysis to generate architecture insights."}
                </p>
              </div>
            )}

            {/* Architecture quality score — shown when real data is present (blueprint addition) */}
            {data?.architecture_score !== null &&
              data?.architecture_score !== undefined && (
                <div className="mt-4 pt-4 border-t border-border/20 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] font-bold uppercase tracking-widest text-muted">
                      Architecture Quality
                    </span>
                    <span
                      className={cn(
                        "text-[12px] font-bold",
                        data.architecture_score >= 85
                          ? "text-success"
                          : data.architecture_score >= 70
                            ? "text-info"
                            : data.architecture_score >= 50
                              ? "text-warning"
                              : "text-critical"
                      )}
                    >
                      {data.architecture_score}/100 — {data.architecture_label}
                    </span>
                  </div>
                  {data.coupling_issues?.length > 0 && (
                    <ul className="space-y-0.5">
                      {(data.coupling_issues as string[])
                        .slice(0, 3)
                        .map((issue: string, i: number) => (
                          <li
                            key={`coup-${i}`}
                            className="text-[10px] text-warning/80 flex items-start gap-1"
                          >
                            <span className="shrink-0 mt-0.5">·</span>
                            <span>{issue}</span>
                          </li>
                        ))}
                    </ul>
                  )}
                </div>
              )}
          </SectionCard>

          {/* Flow */}
          <SectionCard
            title="Flow"
            icon={<Workflow size={14} className="text-warning" />}
          >
            {flows.length > 0 ? (
              <div className="space-y-3">
                {flows.slice(0, 4).map((flow, i) => (
                  <div key={i} className="space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-body font-medium text-foreground">
                        {flow.label}
                      </span>
                      <span className="text-meta font-medium tabular-nums text-foreground">
                        {flow.confidence}
                      </span>
                    </div>
                    <span className="text-meta text-muted uppercase tracking-widest font-medium">
                      {flow.basis}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="flex items-center justify-center py-6 text-center">
                <p className="text-[12px] text-muted">
                  {data?.status === "running"
                    ? "Execution flow analysis in progress…"
                    : "No flow data yet. Run a full analysis to map execution paths."}
                </p>
              </div>
            )}
          </SectionCard>

          {/* Risk */}
          <SectionCard
            title="Risk"
            icon={<ShieldAlert size={14} className="text-critical" />}
            className="border-critical/30 bg-critical/[0.01]"
          >
            {riskFiles.length > 0 ? (
              <>
                {riskInsight && (
                  <div className="mb-3 px-2 py-1 rounded-[4px] bg-critical/5 border border-critical/10">
                    <p className="text-[11px] font-medium text-critical">
                      {riskInsight}
                    </p>
                  </div>
                )}
                <ul className="space-y-2">
                  {riskFiles.slice(0, 4).map((item, i) => (
                    <li key={i} className="flex items-center justify-between">
                      <span className="text-meta font-mono text-secondary">
                        {item.file}
                      </span>
                      <div className="flex items-center gap-2">
                        <span className="text-[10px] text-muted/60 uppercase font-medium">
                          Identified
                        </span>
                        <span
                          className={cn(
                            "text-meta font-medium uppercase px-2 py-0.5 rounded-full",
                            item.tone === "critical"
                              ? "bg-critical/10 text-critical"
                              : "bg-warning/10 text-warning"
                          )}
                        >
                          {item.risk}
                        </span>
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <div className="flex items-center justify-center py-6 text-center">
                <p className="text-[12px] text-muted">
                  {data?.status === "running"
                    ? "Risk analysis in progress…"
                    : "No risk signals detected. Run a full analysis to surface hotspots."}
                </p>
              </div>
            )}
          </SectionCard>

          {/* Test gaps */}
          <SectionCard
            title="Test Gaps"
            icon={<TestTube2 size={14} className="text-success" />}
          >
            {testGaps.length > 0 ? (
              <ul className="space-y-2">
                {testGaps.slice(0, 4).map((item, i) => (
                  <li key={i} className="flex items-center justify-between">
                    <span className="text-meta font-mono text-secondary">
                      {item.file}
                    </span>
                    <span className="text-meta font-medium text-muted">
                      {item.priority}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="flex items-center justify-center py-6 text-center">
                <p className="text-[12px] text-muted">
                  {data?.status === "running"
                    ? "Test gap analysis in progress…"
                    : "No test gaps identified. Run a full analysis to find untested areas."}
                </p>
              </div>
            )}
          </SectionCard>

          {/* DOCUMENTATION */}
          <SectionCard
            title="Documentation"
            icon={<BookOpen size={14} className="text-info" />}
          >
            {data?.doc_coverage_pct !== null &&
            data?.doc_coverage_pct !== undefined ? (
              <div className="space-y-3">
                <p className="text-[12px] text-muted">{data.doc_summary}</p>
                <div className="flex gap-4 text-[11px]">
                  <span
                    className={
                      data.has_readme ? "text-success" : "text-critical"
                    }
                  >
                    README {data.has_readme ? "✓" : "✗"}
                  </span>
                  <span
                    className={
                      data.has_changelog ? "text-success" : "text-muted"
                    }
                  >
                    CHANGELOG {data.has_changelog ? "✓" : "✗"}
                  </span>
                </div>
                {data.undocumented_modules?.length > 0 && (
                  <div className="space-y-1">
                    <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
                      Missing Docs
                    </p>
                    {(data.undocumented_modules as string[])
                      .slice(0, 4)
                      .map((mod, i) => (
                        <p
                          key={`doc-gap-${i}`}
                          className="text-[11px] font-mono text-muted truncate"
                        >
                          {mod}/
                        </p>
                      ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="flex items-center justify-center py-6 text-center">
                <p className="text-[12px] text-muted">
                  {data?.status === "running"
                    ? "Documentation analysis in progress…"
                    : "No documentation data yet."}
                </p>
              </div>
            )}
          </SectionCard>

          {/* REFACTOR */}
          <SectionCard
            title="Refactor Opportunities"
            icon={<Wrench size={14} className="text-warning" />}
          >
            {data?.refactor_opportunities?.length > 0 ? (
              <div className="space-y-2">
                {(data.refactor_opportunities as any[])
                  .slice(0, 4)
                  .map((opp, i) => (
                    <div
                      key={`refactor-${i}`}
                      className="flex items-start gap-2"
                    >
                      <span
                        className={cn(
                          "text-[9px] font-bold uppercase px-1.5 py-0.5 rounded shrink-0 mt-0.5",
                          opp.priority === "high"
                            ? "bg-critical/20 text-critical"
                            : "bg-warning/20 text-warning"
                        )}
                      >
                        {opp.priority}
                      </span>
                      <div className="min-w-0">
                        <p className="text-[11px] font-mono text-muted truncate">
                          {String(opp.file ?? "")
                            .split("/")
                            .pop()}
                        </p>
                        <p className="text-[11px] text-muted/70 leading-relaxed">
                          {opp.detail}
                        </p>
                      </div>
                    </div>
                  ))}
              </div>
            ) : (
              <div className="flex items-center justify-center py-6 text-center">
                <p className="text-[12px] text-muted">
                  {data?.status === "running"
                    ? "Refactor analysis in progress…"
                    : "No refactoring opportunities detected."}
                </p>
              </div>
            )}
          </SectionCard>

          {/* ONBOARDING */}
          <SectionCard
            title="Onboarding Path"
            icon={<Compass size={14} className="text-success" />}
          >
            {data?.onboarding_path?.length > 0 ? (
              <div className="space-y-2">
                {(data.onboarding_path as any[]).slice(0, 5).map((s, i) => (
                  <div key={`onboard-${i}`} className="flex items-start gap-2">
                    <span className="text-[10px] font-bold text-tertiary shrink-0 mt-0.5 w-4 text-right">
                      {s.step}.
                    </span>
                    <div className="min-w-0">
                      <p className="text-[9px] font-bold uppercase tracking-widest text-tertiary">
                        {s.label}
                      </p>
                      <p className="text-[11px] font-mono text-foreground truncate">
                        {String(s.file ?? "")
                          .split("/")
                          .slice(-2)
                          .join("/")}
                      </p>
                      <p className="text-[10px] text-muted/70 leading-relaxed line-clamp-2">
                        {s.reason}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="flex items-center justify-center py-6 text-center">
                <p className="text-[12px] text-muted">
                  {data?.status === "running"
                    ? "Onboarding path analysis in progress…"
                    : "No onboarding path generated yet."}
                </p>
              </div>
            )}
          </SectionCard>
        </div>
      </div>
    </div>
  );
}

interface SectionCardProps {
  title: string;
  icon: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}

function SectionCard({ title, icon, children, className }: SectionCardProps) {
  return (
    <Card className={cn("flex flex-col gap-4", className)}>
      <div className="flex items-center gap-2 text-meta font-medium uppercase tracking-widest text-muted">
        {icon}
        {title}
      </div>
      <div className="flex-1">{children}</div>
    </Card>
  );
}
