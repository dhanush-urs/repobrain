"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import {
  Bot,
  Play,
  RefreshCw,
  Cpu,
  Shield,
  GitBranch,
  Workflow,
  Activity,
  Layers,
  Target,
  MessageSquare,
  Brain,
  CheckCircle2,
  XCircle,
  Clock,
  Zap,
  ChevronRight,
  Loader2,
  AlertTriangle,
  BarChart3,
  Network,
} from "lucide-react";
import { getAgents, runAgents, askRepo } from "@/lib/api";
import type { AgentAnalysisResult } from "@/lib/types";
import { CopyButton } from "@/components/common/CopyButton";

// ─── Types ────────────────────────────────────────────────────────────────────

type AgentCardDef = {
  key: string;
  name: string;
  purpose: string;
  icon: React.ReactNode;
  getStatus: (
    data: AgentAnalysisResult | null
  ) => "completed" | "running" | "idle" | "error";
  getConfidence: (data: AgentAnalysisResult | null) => number | null;
  getSummary: (data: AgentAnalysisResult | null) => string | null;
  getFindings: (data: AgentAnalysisResult | null) => string[];
};

type ReasoningEntry = {
  ts: string;
  agent: string;
  finding: string;
  confidence: number | null;
  accepted: boolean;
};

type ChatMessage = {
  role: "user" | "assistant";
  content: string;
  agentSources?: string[];
  citations?: Array<{ file: string }>;
};

// ─── Agent definitions — all data derived from API, no hardcoded facts ────────

function buildAgentCards(): AgentCardDef[] {
  return [
    {
      key: "classifier",
      name: "Classifier Agent",
      purpose: "Identify repository category and domain modules",
      icon: <Target size={14} />,
      getStatus: (d) => (d ? "completed" : "idle"),
      getConfidence: (_d) => null,
      getSummary: (_d) => null,
      getFindings: (_d) => [],
    },
    {
      key: "architecture",
      name: "Architecture Agent",
      purpose: "Detect architecture patterns and module layers",
      icon: <Layers size={14} />,
      getStatus: (d) => {
        if (d?.status === "completed") return "completed";
        if (d?.status === "running") return "running";
        return "idle";
      },
      getConfidence: (d) => {
        const score = (d?.agents?.architecture as any)?.architecture_score;
        return typeof score === "number" ? Math.round(score) : null;
      },
      getSummary: (d) => d?.agents?.architecture?.summary ?? null,
      getFindings: (d) => {
        const layers =
          d?.refined_agents?.architecture?.layers ??
          d?.agents?.architecture?.layers ??
          [];
        return (layers as any[])
          .slice(0, 3)
          .map((l: any) =>
            l.name
              ? `${l.name} layer${l.file_count ? ` (${l.file_count} files)` : ""}`
              : ""
          )
          .filter(Boolean);
      },
    },
    {
      key: "domain",
      name: "Domain Intelligence Agent",
      purpose: "Identify business domains from code signals",
      icon: <Brain size={14} />,
      getStatus: (d) => {
        if (d?.status === "completed") return "completed";
        if (d?.status === "running") return "running";
        return "idle";
      },
      getConfidence: (_d) => null,
      getSummary: (_d) => null,
      getFindings: (_d) => [],
    },
    {
      key: "dependency",
      name: "Dependency Agent",
      purpose: "Analyze relationships and coupling between modules",
      icon: <GitBranch size={14} />,
      getStatus: (d) => {
        if (d?.status === "completed") return "completed";
        if (d?.status === "running") return "running";
        return "idle";
      },
      getConfidence: (d) => {
        const issues =
          (d?.agents?.architecture as any)?.coupling_issues?.length ?? 0;
        return issues === 0 ? 95 : Math.max(30, 90 - issues * 10);
      },
      getSummary: (d) => {
        const issues = (d?.agents?.architecture as any)?.coupling_issues;
        if (!issues?.length) return "No coupling issues detected.";
        return `${issues.length} coupling issue${issues.length > 1 ? "s" : ""} detected.`;
      },
      getFindings: (d) =>
        ((d?.agents?.architecture as any)?.coupling_issues ?? []).slice(
          0,
          3
        ) as string[],
    },
    {
      key: "flow",
      name: "Flow Agent",
      purpose: "Trace execution paths and data flows",
      icon: <Workflow size={14} />,
      getStatus: (d) => {
        if (d?.status === "completed") return "completed";
        if (d?.status === "running") return "running";
        return "idle";
      },
      getConfidence: (d) => {
        const conf = d?.agents?.flow?.confidence;
        return typeof conf === "number" ? Math.round(conf * 100) : null;
      },
      getSummary: (d) => {
        const ep = d?.agents?.flow?.entrypoints?.[0];
        if (!ep) return null;
        const name =
          (ep as any).name ?? (ep as any).path?.split("/").pop() ?? "unknown";
        const conf = Math.round(((ep as any).confidence ?? 0) * 100);
        return `Entrypoint: ${name} (${conf}% confidence)`;
      },
      getFindings: (d) => {
        const workflows = (d?.agents?.flow as any)?.workflows ?? [];
        return (workflows as any[])
          .slice(0, 3)
          .map((w: any) => w.name ?? w.id ?? "")
          .filter(Boolean);
      },
    },
    {
      key: "risk",
      name: "Risk Agent",
      purpose: "Surface security and quality risks",
      icon: <Shield size={14} />,
      getStatus: (d) => {
        if (d?.status === "completed") return "completed";
        if (d?.status === "running") return "running";
        return "idle";
      },
      getConfidence: (d) => {
        const overall = d?.agents?.risk?.overall_risk;
        if (!overall) return null;
        return overall === "low" ? 90 : overall === "medium" ? 65 : 40;
      },
      getSummary: (d) =>
        (d?.agents?.risk as any)?.risk_insight ??
        d?.agents?.risk?.summary ??
        null,
      getFindings: (d) =>
        (d?.agents?.risk?.top_risks ?? []).slice(0, 3).map((r: any) => {
          const name =
            r.name ?? (r.path ?? r.file ?? "").split("/").pop() ?? "file";
          return `${name} — ${r.risk_level ?? "medium"} risk`;
        }),
    },
    {
      key: "health",
      name: "Health Agent",
      purpose: "Evaluate code maintainability and test coverage",
      icon: <Activity size={14} />,
      getStatus: (d) => {
        if (d?.status === "completed") return "completed";
        if (d?.status === "running") return "running";
        return "idle";
      },
      getConfidence: (d) => {
        const score = d?.coordinator?.health_score;
        return typeof score === "number" ? Math.round(score) : null;
      },
      getSummary: (d) => {
        const score = d?.coordinator?.health_score;
        const label = d?.coordinator?.health_label;
        if (score == null) return null;
        return `Health Score: ${Math.round(score)}/100${label ? ` — ${label}` : ""}`;
      },
      getFindings: (d) => (d?.coordinator?.recommendations ?? []).slice(0, 3),
    },
    {
      key: "critic",
      name: "Critic Agent",
      purpose: "Validate and challenge all agent findings",
      icon: <CheckCircle2 size={14} />,
      getStatus: (d) => {
        if (d?.status === "completed") return "completed";
        if (d?.status === "running") return "running";
        return "idle";
      },
      getConfidence: (d) => {
        const db = (d?.coordinator as any)?.debate_log;
        if (!db) return null;
        return db.confidence_downgraded ? 70 : 95;
      },
      getSummary: (d) => {
        const db = (d?.coordinator as any)?.debate_log;
        if (!db) return null;
        const ch = db.challenges?.length ?? 0;
        return ch === 0
          ? "All findings validated."
          : `${ch} finding${ch > 1 ? "s" : ""} challenged in debate.`;
      },
      getFindings: (d) => {
        const challenges =
          (d?.coordinator as any)?.debate_log?.challenges ?? [];
        return (challenges as any[])
          .slice(0, 3)
          .map(
            (c: any) =>
              `${c.challenger} challenged ${c.challenged}: ${(c.claim ?? "").slice(0, 70)}…`
          );
      },
    },
  ];
}

// ─── Status badge ─────────────────────────────────────────────────────────────

function StatusBadge({
  status,
}: {
  status: "completed" | "running" | "idle" | "error";
}) {
  const map = {
    completed: {
      label: "DONE",
      cls: "bg-success/10 text-success border-success/20",
    },
    running: {
      label: "RUNNING",
      cls: "bg-info/10 text-info border-info/20 animate-pulse",
    },
    idle: { label: "IDLE", cls: "bg-white/[0.04] text-muted border-border/20" },
    error: {
      label: "ERROR",
      cls: "bg-critical/10 text-critical border-critical/20",
    },
  };
  const { label, cls } = map[status] ?? map.idle;
  return (
    <span
      className={`text-[8px] font-bold uppercase tracking-widest px-1.5 py-0.5 rounded border ${cls}`}
    >
      {label}
    </span>
  );
}

// ─── Single agent card row ────────────────────────────────────────────────────

function AgentCardUI({
  card,
  data,
  classifierData,
  isExpanded,
  onToggle,
}: {
  card: AgentCardDef;
  data: AgentAnalysisResult | null;
  classifierData: any;
  isExpanded: boolean;
  onToggle: () => void;
}) {
  // Classifier pulls from classifierData (overview-insights), not agent data
  const status: "completed" | "running" | "idle" | "error" =
    card.key === "classifier"
      ? classifierData?.repoType
        ? "completed"
        : "idle"
      : card.key === "domain"
        ? classifierData?.domainModules?.length > 0
          ? "completed"
          : card.getStatus(data)
        : card.getStatus(data);

  const confidence =
    card.key === "classifier"
      ? (classifierData?.repoTypeConfidence ?? null)
      : card.key === "domain"
        ? null
        : card.getConfidence(data);

  const summary =
    card.key === "classifier"
      ? classifierData?.repoType
        ? `${classifierData.repoType}${classifierData.repoTypeConfidence != null ? ` (${classifierData.repoTypeConfidence}% confidence)` : ""}`
        : null
      : card.key === "domain"
        ? classifierData?.architecturePattern
          ? `Architecture: ${classifierData.architecturePattern}${classifierData.architecturePatternConfidence != null ? ` (${classifierData.architecturePatternConfidence}%)` : ""}`
          : null
        : card.getSummary(data);

  const findings =
    card.key === "classifier"
      ? (classifierData?.domainModules ?? [])
          .slice(0, 4)
          .map((m: any) => m.name)
      : card.key === "domain"
        ? (classifierData?.domainModules ?? [])
            .slice(0, 4)
            .map((m: any) => `${m.name} (${m.confidence ?? 0}% confidence)`)
        : card.getFindings(data);

  const isRunningCard = status === "running";

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onToggle}
      onKeyDown={(e) => e.key === "Enter" && onToggle()}
      className={`rounded-[4px] border transition-all cursor-pointer outline-none focus-visible:ring-1 focus-visible:ring-info/50 ${
        isExpanded
          ? "border-border/50 bg-white/[0.03]"
          : "border-border/20 bg-white/[0.01] hover:border-border/40 hover:bg-white/[0.02]"
      }`}
    >
      <div className="flex items-center justify-between p-4">
        <div className="flex items-center gap-3 min-w-0">
          <div
            className={`h-8 w-8 rounded flex items-center justify-center shrink-0 bg-white/[0.04] ${
              status === "completed" ? "text-success/70" : "text-muted"
            }`}
          >
            {isRunningCard ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              card.icon
            )}
          </div>
          <div className="min-w-0">
            <p className="text-[13px] font-medium text-foreground truncate">
              {card.name}
            </p>
            <p className="text-[10px] text-muted truncate">{card.purpose}</p>
          </div>
        </div>
        <div className="flex items-center gap-3 shrink-0 ml-3">
          {confidence !== null && (
            <span className="text-[11px] text-muted tabular-nums">
              {confidence}%
            </span>
          )}
          <StatusBadge status={status} />
          <ChevronRight
            size={12}
            className={`text-muted transition-transform duration-200 ${isExpanded ? "rotate-90" : ""}`}
          />
        </div>
      </div>

      {isExpanded && (
        <div className="px-4 pb-4 border-t border-border/20 pt-3 space-y-3">
          {confidence !== null && (
            <div className="flex items-center gap-2">
              <div className="flex-1 h-1 rounded-full bg-white/[0.06] overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    confidence >= 80
                      ? "bg-success"
                      : confidence >= 55
                        ? "bg-warning"
                        : "bg-critical"
                  }`}
                  style={{ width: `${confidence}%` }}
                />
              </div>
              <span
                className={`text-[10px] tabular-nums shrink-0 ${
                  confidence >= 80
                    ? "text-success"
                    : confidence >= 55
                      ? "text-warning"
                      : "text-critical"
                }`}
              >
                {confidence}% confidence
              </span>
            </div>
          )}
          {summary && (
            <p className="text-[11px] text-muted leading-relaxed">{summary}</p>
          )}
          {findings.length > 0 && (
            <ul className="space-y-1.5">
              {findings.map((f: string, i: number) => (
                <li
                  key={i}
                  className="flex items-start gap-2 text-[11px] text-muted/80"
                >
                  <span className="text-muted/50 shrink-0 mt-0.5 select-none">
                    ·
                  </span>
                  <span className="leading-relaxed">{f}</span>
                </li>
              ))}
            </ul>
          )}
          {status === "idle" && findings.length === 0 && !summary && (
            <p className="text-[11px] text-muted/50 italic">
              No findings yet — run analysis to populate.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

// ─── Main component ───────────────────────────────────────────────────────────

type Tab = "agents" | "reasoning" | "ask" | "memory" | "marketplace";

const TABS: { key: Tab; label: string; icon: React.ReactNode }[] = [
  { key: "agents", label: "AI Team", icon: <Bot size={12} /> },
  { key: "reasoning", label: "Reasoning", icon: <Brain size={12} /> },
  { key: "ask", label: "Ask Agents", icon: <MessageSquare size={12} /> },
  { key: "memory", label: "Memory", icon: <Cpu size={12} /> },
  { key: "marketplace", label: "Configure", icon: <BarChart3 size={12} /> },
];

const SUGGESTED_QUESTIONS = [
  "What is the architecture of this repository?",
  "Which files carry the highest risk?",
  "How does data flow through this system?",
  "What are the most critical module dependencies?",
  "How is authentication handled?",
  "What database layer is used?",
];

const DEFAULT_MARKETPLACE: Record<string, boolean> = {
  architecture: true,
  flow: true,
  risk: true,
  test: true,
  documentation: true,
  refactor: true,
  onboarding: true,
  security: false,
  performance: false,
};

const MARKETPLACE_LABELS: Record<string, string> = {
  architecture: "Architecture Agent",
  flow: "Flow Agent",
  risk: "Risk Agent",
  test: "Test Coverage Agent",
  documentation: "Documentation Agent",
  refactor: "Refactor Agent",
  onboarding: "Onboarding Agent",
  security: "Security Agent",
  performance: "Performance Agent",
};

export function AgentsCommandCenter({
  repoId,
  repoName,
  initialData,
  initialClassifierData,
}: {
  repoId: string;
  repoName: string;
  initialData: AgentAnalysisResult | null;
  initialClassifierData: any;
}) {
  const [data, setData] = useState<AgentAnalysisResult | null>(initialData);
  const [classifierData] = useState<any>(initialClassifierData);
  const [expandedAgent, setExpandedAgent] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>("agents");
  const [isRunning, setIsRunning] = useState(initialData?.status === "running");
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [isChatLoading, setIsChatLoading] = useState(false);
  const [marketplace, setMarketplace] =
    useState<Record<string, boolean>>(DEFAULT_MARKETPLACE);
  const chatBottomRef = useRef<HTMLDivElement>(null);

  const agentCards = React.useMemo(buildAgentCards, []);

  // ── Polling while running ──────────────────────────────────────────────────
  const poll = useCallback(async () => {
    try {
      const fresh = await getAgents(repoId);
      setData(fresh);
      if (fresh.status !== "running") setIsRunning(false);
    } catch {
      /* silent */
    }
  }, [repoId]);

  useEffect(() => {
    if (!isRunning) return;
    const id = setInterval(poll, 3000);
    return () => clearInterval(id);
  }, [isRunning, poll]);

  // ── Auto-scroll chat ───────────────────────────────────────────────────────
  useEffect(() => {
    chatBottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatMessages]);

  // ── Run analysis ───────────────────────────────────────────────────────────
  const handleRunAnalysis = async () => {
    if (isRunning) return;
    try {
      setIsRunning(true);
      await runAgents(repoId);
    } catch {
      setIsRunning(false);
    }
  };

  // ── Ask agents ─────────────────────────────────────────────────────────────
  const handleAsk = async () => {
    const q = chatInput.trim();
    if (!q || isChatLoading) return;
    setChatInput("");
    setChatMessages((prev) => [...prev, { role: "user", content: q }]);
    setIsChatLoading(true);
    try {
      const result = await askRepo(repoId, { question: q, top_k: 8 });

      // Derive which agents contributed based on question keywords
      const ql = q.toLowerCase();
      const agentSources: string[] = [];
      if (
        ql.includes("architect") ||
        ql.includes("layer") ||
        ql.includes("struct")
      )
        agentSources.push("Architecture Agent");
      if (
        ql.includes("risk") ||
        ql.includes("vulnerab") ||
        ql.includes("secur")
      )
        agentSources.push("Risk Agent");
      if (
        ql.includes("flow") ||
        ql.includes("execut") ||
        ql.includes("request")
      )
        agentSources.push("Flow Agent");
      if (ql.includes("test") || ql.includes("cover") || ql.includes("health"))
        agentSources.push("Health Agent");
      if (
        ql.includes("depend") ||
        ql.includes("import") ||
        ql.includes("module")
      )
        agentSources.push("Dependency Agent");
      if (agentSources.length === 0)
        agentSources.push("Architecture Agent", "Flow Agent");

      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant" as const,
          content: result.answer || "No answer available.",
          // Map file_path → file for display (API uses file_path)
          citations: (result.citations ?? []).map((c: any) => ({
            file: c.file_path ?? c.file ?? c.file_id ?? "",
          })),
          agentSources,
        },
      ]);
    } catch {
      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "Something went wrong. Please try again.",
        },
      ]);
    } finally {
      setIsChatLoading(false);
    }
  };

  // ── Reasoning feed derived from API data ────────────────────────────────────
  const reasoningFeed = React.useMemo<ReasoningEntry[]>(() => {
    if (!data || data.status !== "completed") return [];
    const entries: ReasoningEntry[] = [];
    const base = new Date(data.generated_at ?? Date.now()).getTime();

    const push = (
      agent: string,
      finding: string,
      confidence: number | null,
      accepted: boolean,
      offsetSec: number
    ) => {
      const t = new Date(base - offsetSec * 1000);
      entries.push({
        ts: t.toLocaleTimeString(),
        agent,
        finding,
        confidence,
        accepted,
      });
    };

    if (classifierData?.repoType) {
      push(
        "Classifier Agent",
        `Identified repository type: ${classifierData.repoType}`,
        classifierData.repoTypeConfidence ?? null,
        true,
        28
      );
    }

    const arch = data.refined_agents?.architecture ?? data.agents?.architecture;
    if (arch?.summary) {
      push(
        "Architecture Agent",
        (arch.summary as string).slice(0, 110),
        typeof (arch as any).architecture_score === "number"
          ? Math.round((arch as any).architecture_score)
          : null,
        true,
        20
      );
    }

    const risk = data.agents?.risk;
    if ((risk as any)?.overall_risk) {
      const topName =
        (risk as any).top_risks?.[0]?.name ??
        ((risk as any).top_risks?.[0]?.path ?? "").split("/").pop() ??
        "top file";
      push(
        "Risk Agent",
        `Overall risk: ${(risk as any).overall_risk} — ${topName} analyzed`,
        null,
        true,
        15
      );
    }

    const flow = data.agents?.flow;
    if ((flow as any)?.entrypoints?.[0]) {
      const ep = (flow as any).entrypoints[0];
      const epName = ep.name ?? (ep.path ?? "").split("/").pop() ?? "unknown";
      const flowConf = Math.round(((flow as any).confidence ?? 0) * 100);
      push(
        "Flow Agent",
        `Entrypoint: ${epName} (${Math.round((ep.confidence ?? 0) * 100)}%)`,
        flowConf,
        true,
        10
      );
    }

    const challenges = (data.coordinator as any)?.debate_log?.challenges ?? [];
    for (const ch of (challenges as any[]).slice(0, 2)) {
      push(
        "Critic Agent",
        `Challenged ${ch.challenged}: ${(ch.claim ?? "").slice(0, 90)}`,
        null,
        false,
        5
      );
    }

    if (data.coordinator?.narrative_verdict) {
      push(
        "Coordinator",
        (data.coordinator.narrative_verdict as string).slice(0, 130),
        typeof data.coordinator.health_score === "number"
          ? Math.round(data.coordinator.health_score)
          : null,
        true,
        0
      );
    }

    return entries.reverse();
  }, [data, classifierData]);

  // ── Memory objects ─────────────────────────────────────────────────────────
  const memoryObjects = React.useMemo(() => {
    const items: { label: string; value: string }[] = [];
    if (!data) return items;

    const arch = data.refined_agents?.architecture ?? data.agents?.architecture;
    if (arch?.summary)
      items.push({
        label: "Architecture Summary",
        value: arch.summary as string,
      });
    if (data.coordinator?.summary)
      items.push({
        label: "Repository Summary",
        value: data.coordinator.summary,
      });
    if (classifierData?.repoType)
      items.push({
        label: "Repository Type",
        value: `${classifierData.repoType}${classifierData.repoTypeConfidence != null ? ` (${classifierData.repoTypeConfidence}%)` : ""}`,
      });
    if (classifierData?.architecturePattern)
      items.push({
        label: "Architecture Pattern",
        value: `${classifierData.architecturePattern}${classifierData.architecturePatternConfidence != null ? ` (${classifierData.architecturePatternConfidence}%)` : ""}`,
      });
    if ((data.coordinator as any)?.narrative_verdict)
      items.push({
        label: "Critic Verdict",
        value: (data.coordinator as any).narrative_verdict,
      });
    const domainMods = (classifierData?.domainModules ?? [])
      .map((m: any) => m.name)
      .join(", ");
    if (domainMods) items.push({ label: "Domain Modules", value: domainMods });

    return items;
  }, [data, classifierData]);

  // ── Derived counts ─────────────────────────────────────────────────────────
  const completedCount = agentCards.filter((c) => {
    if (c.key === "classifier") return !!classifierData?.repoType;
    if (c.key === "domain")
      return (classifierData?.domainModules?.length ?? 0) > 0;
    return c.getStatus(data) === "completed";
  }).length;

  const overallStatus: "completed" | "running" | "idle" | "error" = isRunning
    ? "running"
    : data?.status === "completed"
      ? "completed"
      : data?.status === "failed"
        ? "error"
        : "idle";

  // ── Timing strip text ──────────────────────────────────────────────────────
  const timing = data?.timing;

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <div className="space-y-6 pb-16">
      {/* ── Hero header ───────────────────────────────────────────────────── */}
      <div className="rounded-[4px] border border-border/30 bg-white/[0.02] p-6">
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Bot size={16} className="text-info" />
              <h1 className="text-[16px] font-semibold text-foreground">
                AI Agent Command Center
              </h1>
            </div>
            <p className="text-[11px] text-muted">
              {repoName}
              {classifierData?.repoType && (
                <>
                  {" "}
                  ·{" "}
                  <span className="text-info/70">
                    {classifierData.repoType}
                  </span>
                </>
              )}
            </p>
          </div>

          <div className="flex items-center gap-6">
            {/* Agent count */}
            <div className="text-right hidden sm:block">
              <p className="text-[10px] text-muted uppercase tracking-widest">
                Agents
              </p>
              <p className="text-[18px] font-semibold text-foreground tabular-nums">
                {completedCount}
                <span className="text-muted text-[12px] font-normal">
                  /{agentCards.length}
                </span>
              </p>
            </div>

            {/* Overall status */}
            <div className="text-right hidden sm:block">
              <p className="text-[10px] text-muted uppercase tracking-widest">
                Status
              </p>
              <div className="mt-1">
                <StatusBadge status={overallStatus} />
              </div>
            </div>

            {/* Run button */}
            <button
              id="run-analysis-btn"
              onClick={handleRunAnalysis}
              disabled={isRunning}
              className={`flex items-center gap-2 rounded px-4 py-2 text-[12px] font-medium transition-colors ${
                isRunning
                  ? "bg-white/[0.04] text-muted cursor-not-allowed"
                  : "bg-info text-white hover:bg-info/80"
              }`}
            >
              {isRunning ? (
                <>
                  <Loader2 size={13} className="animate-spin" />
                  Analyzing…
                </>
              ) : (
                <>
                  <Play size={13} />
                  Run Full Analysis
                </>
              )}
            </button>
          </div>
        </div>

        {/* Timing strip */}
        {data?.status === "completed" && timing && (
          <div className="mt-4 pt-4 border-t border-border/20 flex flex-wrap items-center gap-x-6 gap-y-1 text-[10px] text-muted">
            <span className="flex items-center gap-1">
              <Clock size={10} /> Pass 1: {timing.pass1_ms}ms
            </span>
            <span className="flex items-center gap-1">
              <Zap size={10} /> Pass 2: {timing.pass2_ms}ms
            </span>
            <span className="flex items-center gap-1">
              <CheckCircle2 size={10} className="text-success" /> Coordinator:{" "}
              {timing.coordinator_ms}ms
            </span>
            {data.duration_ms && (
              <span className="flex items-center gap-1">
                <Activity size={10} /> Total: {data.duration_ms}ms
              </span>
            )}
            {data.generated_at && (
              <span className="ml-auto">
                {new Date(data.generated_at).toLocaleTimeString()}
              </span>
            )}
          </div>
        )}

        {/* Confidence evolution strip */}
        {data?.confidence_evolution?.has_previous && (
          <div
            className={`mt-3 text-[10px] px-3 py-1.5 rounded flex items-center gap-2 border ${
              data.confidence_evolution.trend === "improved"
                ? "bg-success/5 text-success border-success/20"
                : data.confidence_evolution.trend === "declined"
                  ? "bg-warning/5 text-warning border-warning/20"
                  : "bg-white/[0.02] text-muted border-border/20"
            }`}
          >
            <Activity size={10} />
            {data.confidence_evolution.message}
          </div>
        )}
      </div>

      {/* ── Tab bar ───────────────────────────────────────────────────────── */}
      <div className="flex items-center gap-1 border-b border-border/20">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            id={`agents-tab-${tab.key}`}
            onClick={() => setActiveTab(tab.key)}
            className={`flex items-center gap-1.5 px-4 py-2.5 text-[11px] font-medium transition-colors border-b-2 -mb-px ${
              activeTab === tab.key
                ? "border-info text-info"
                : "border-transparent text-muted hover:text-foreground"
            }`}
          >
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      {/* ══════════════════════════════════════════════════════════════════
          TAB: AI Team
      ══════════════════════════════════════════════════════════════════ */}
      {activeTab === "agents" && (
        <div className="space-y-3">
          {/* Coordinator summary banner */}
          {data?.coordinator?.summary && (
            <div className="rounded-[4px] border border-border/20 bg-white/[0.02] px-4 py-3 flex items-start justify-between gap-3">
              <div className="flex items-start gap-2 min-w-0">
                <Network size={13} className="text-info shrink-0 mt-0.5" />
                <p className="text-[12px] text-muted leading-relaxed">
                  {data.coordinator.summary}
                </p>
              </div>
              <CopyButton text={data.coordinator.summary} />
            </div>
          )}

          {/* Agent card list */}
          <div className="space-y-2">
            {agentCards.map((card) => (
              <AgentCardUI
                key={card.key}
                card={card}
                data={data}
                classifierData={classifierData}
                isExpanded={expandedAgent === card.key}
                onToggle={() =>
                  setExpandedAgent(expandedAgent === card.key ? null : card.key)
                }
              />
            ))}
          </div>

          {/* Critic debate panel */}
          {((data?.coordinator as any)?.debate_log?.challenges?.length ?? 0) >
            0 && (
            <div className="rounded-[4px] border border-warning/20 bg-warning/[0.03] p-4 space-y-3">
              <div className="flex items-center gap-2">
                <AlertTriangle size={13} className="text-warning" />
                <p className="text-[11px] font-bold uppercase tracking-widest text-warning">
                  Critic Agent Review
                </p>
              </div>

              {((data!.coordinator as any).debate_log.challenges as any[]).map(
                (ch: any, i: number) => (
                  <div key={i} className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <XCircle size={11} className="text-warning shrink-0" />
                      <p className="text-[10px] font-medium text-warning">
                        {ch.challenger} challenged {ch.challenged}
                      </p>
                      {ch.severity && (
                        <span
                          className={`ml-auto text-[9px] font-bold uppercase px-1.5 py-0.5 rounded ${
                            ch.severity === "high"
                              ? "bg-critical/20 text-critical"
                              : ch.severity === "medium"
                                ? "bg-warning/20 text-warning"
                                : "bg-muted/20 text-muted"
                          }`}
                        >
                          {ch.severity}
                        </span>
                      )}
                    </div>
                    <p className="text-[10px] text-muted/80 pl-5 leading-relaxed">
                      {ch.claim}
                    </p>
                  </div>
                )
              )}

              {(data!.coordinator as any).debate_log.resolution && (
                <div className="pt-2 border-t border-border/20">
                  <p className="text-[10px] text-muted/60 leading-relaxed">
                    {(data!.coordinator as any).debate_log.resolution}
                  </p>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════════
          TAB: Reasoning Feed
      ══════════════════════════════════════════════════════════════════ */}
      {activeTab === "reasoning" && (
        <div className="space-y-2">
          {reasoningFeed.length === 0 ? (
            <div className="text-center py-16 text-muted text-[12px]">
              {isRunning
                ? "Analysis running — reasoning entries will appear here…"
                : "Run analysis to see the agent reasoning timeline."}
            </div>
          ) : (
            reasoningFeed.map((entry, i) => (
              <div
                key={i}
                className={`flex items-start gap-3 rounded-[4px] border px-4 py-3 ${
                  entry.accepted
                    ? "border-border/20 bg-white/[0.01]"
                    : "border-warning/20 bg-warning/[0.02]"
                }`}
              >
                <div className="flex flex-col items-center shrink-0 gap-1 mt-0.5">
                  {entry.accepted ? (
                    <CheckCircle2 size={12} className="text-success" />
                  ) : (
                    <XCircle size={12} className="text-warning" />
                  )}
                  <span className="text-[8px] text-muted tabular-nums">
                    {entry.ts}
                  </span>
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-[10px] font-bold text-muted uppercase tracking-widest">
                    {entry.agent}
                  </p>
                  <p className="text-[11px] text-foreground leading-relaxed mt-0.5">
                    {entry.finding}
                  </p>
                </div>
                {entry.confidence !== null && (
                  <span className="text-[10px] text-muted tabular-nums shrink-0">
                    {entry.confidence}%
                  </span>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════════
          TAB: Ask Agents
      ══════════════════════════════════════════════════════════════════ */}
      {activeTab === "ask" && (
        <div className="space-y-4">
          {/* Suggested questions (shown when no messages yet) */}
          {chatMessages.length === 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {SUGGESTED_QUESTIONS.map((q, i) => (
                <button
                  key={i}
                  onClick={() => setChatInput(q)}
                  className="text-left text-[11px] px-3 py-2.5 rounded border border-border/20 bg-white/[0.01] hover:border-border/40 hover:bg-white/[0.02] text-muted hover:text-foreground transition-colors"
                >
                  {q}
                </button>
              ))}
            </div>
          )}

          {/* Message list */}
          <div className="min-h-[200px] max-h-[500px] overflow-y-auto space-y-3 pr-1">
            {chatMessages.map((msg, i) => (
              <div
                key={i}
                className={`flex gap-3 ${
                  msg.role === "user" ? "flex-row-reverse" : "flex-row"
                }`}
              >
                {/* Avatar */}
                <div
                  className={`h-7 w-7 rounded-full flex items-center justify-center text-[10px] font-bold shrink-0 mt-0.5 ${
                    msg.role === "user"
                      ? "bg-info/20 text-info"
                      : "bg-white/[0.06] text-muted"
                  }`}
                >
                  {msg.role === "user" ? "U" : <Bot size={12} />}
                </div>

                {/* Bubble */}
                <div
                  className={`max-w-[82%] rounded-[4px] px-4 py-3 ${
                    msg.role === "user"
                      ? "bg-white/[0.04] text-foreground"
                      : "bg-white/[0.02] border border-border/40 text-foreground"
                  }`}
                >
                  <p className="text-[12px] leading-relaxed whitespace-pre-wrap">
                    {msg.content}
                  </p>

                  {/* Agent source tags */}
                  {msg.agentSources && msg.agentSources.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {msg.agentSources.map((src, si) => (
                        <span
                          key={si}
                          className="text-[9px] px-1.5 py-0.5 rounded bg-info/10 text-info/70 border border-info/15"
                        >
                          {src}
                        </span>
                      ))}
                    </div>
                  )}

                  {/* Citations */}
                  {msg.citations && msg.citations.length > 0 && (
                    <div className="mt-2 pt-2 border-t border-border/20 space-y-1">
                      <p className="text-[9px] font-bold uppercase tracking-widest text-tertiary">
                        Sources
                      </p>
                      {msg.citations.slice(0, 4).map((c, ci) => (
                        <a
                          key={ci}
                          href={`/repos/${repoId}/files?path=${encodeURIComponent(c.file)}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="block text-[10px] font-mono text-info/60 hover:text-info truncate transition-colors"
                        >
                          {c.file}
                        </a>
                      ))}
                    </div>
                  )}

                  {/* Copy button for assistant messages */}
                  {msg.role === "assistant" &&
                    msg.content !==
                      "Something went wrong. Please try again." && (
                      <div className="mt-2 flex justify-end">
                        <CopyButton text={msg.content} />
                      </div>
                    )}
                </div>
              </div>
            ))}

            {/* Loading indicator */}
            {isChatLoading && (
              <div className="flex gap-3">
                <div className="h-7 w-7 rounded-full bg-white/[0.06] flex items-center justify-center shrink-0 mt-0.5">
                  <Bot size={12} className="text-muted" />
                </div>
                <div className="rounded-[4px] px-4 py-3 bg-white/[0.02] border border-border/40">
                  <Loader2 size={13} className="animate-spin text-muted" />
                </div>
              </div>
            )}
            <div ref={chatBottomRef} />
          </div>

          {/* Input area */}
          <div className="flex items-end gap-2 rounded-[4px] border border-border/40 bg-white/[0.02] px-4 py-3 focus-within:border-info/30 transition-colors">
            <textarea
              id="ask-agents-input"
              rows={1}
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleAsk();
                }
              }}
              placeholder="Ask the agents about this codebase…"
              disabled={isChatLoading}
              className="flex-1 resize-none bg-transparent text-[12px] text-foreground placeholder:text-muted/40 outline-none leading-relaxed"
              style={{ maxHeight: "120px" }}
            />
            <button
              id="ask-agents-send"
              onClick={handleAsk}
              disabled={isChatLoading || !chatInput.trim()}
              className="h-7 w-7 rounded flex items-center justify-center text-info hover:bg-info/10 disabled:opacity-30 disabled:cursor-not-allowed transition-colors shrink-0"
            >
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════════
          TAB: Memory
      ══════════════════════════════════════════════════════════════════ */}
      {activeTab === "memory" && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-[11px] text-muted">
              Persistent knowledge derived from completed analysis runs.
            </p>
            <button
              onClick={handleRunAnalysis}
              disabled={isRunning}
              className="flex items-center gap-1.5 text-[10px] text-muted hover:text-foreground transition-colors disabled:opacity-40"
            >
              <RefreshCw
                size={10}
                className={isRunning ? "animate-spin" : ""}
              />
              Rebuild Memory
            </button>
          </div>

          {memoryObjects.length === 0 ? (
            <div className="text-center py-16 text-[12px] text-muted/50">
              No memory yet. Run analysis to populate.
            </div>
          ) : (
            memoryObjects.map((obj, i) => (
              <div
                key={i}
                className="rounded-[4px] border border-border/20 bg-white/[0.01] p-4 space-y-1"
              >
                <div className="flex items-center justify-between">
                  <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
                    {obj.label}
                  </p>
                  <CopyButton text={obj.value} />
                </div>
                <p className="text-[12px] text-foreground leading-relaxed">
                  {obj.value}
                </p>
              </div>
            ))
          )}
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════════
          TAB: Configure (Marketplace)
      ══════════════════════════════════════════════════════════════════ */}
      {activeTab === "marketplace" && (
        <div className="space-y-3">
          <p className="text-[11px] text-muted">
            Enable or disable agents for the next analysis run.
          </p>
          {Object.entries(marketplace).map(([key, enabled]) => (
            <div
              key={key}
              className="flex items-center justify-between rounded-[4px] border border-border/20 px-4 py-3 hover:bg-white/[0.01] transition-colors"
            >
              <p className="text-[12px] text-foreground">
                {MARKETPLACE_LABELS[key] ?? key}
              </p>
              <button
                id={`marketplace-toggle-${key}`}
                aria-label={`Toggle ${MARKETPLACE_LABELS[key] ?? key}`}
                onClick={() =>
                  setMarketplace((prev) => ({ ...prev, [key]: !prev[key] }))
                }
                className={`h-5 w-9 rounded-full transition-colors flex items-center px-0.5 ${
                  enabled
                    ? "bg-success justify-end"
                    : "bg-white/[0.08] justify-start"
                }`}
              >
                <div className="h-4 w-4 rounded-full bg-white shadow-sm" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
