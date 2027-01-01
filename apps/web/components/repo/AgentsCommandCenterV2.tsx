"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import {
  Bot,
  Play,
  RefreshCw,
  Shield,
  GitBranch,
  Workflow,
  Activity,
  Layers,
  Target,
  Brain,
  CheckCircle2,
  XCircle,
  Clock,
  Zap,
  ChevronDown,
  ChevronRight,
  Loader2,
  AlertTriangle,
  BarChart3,
  Network,
  Eye,
  Lock,
  Package,
  Search,
  Terminal,
  Server,
  FileCode,
  Info,
  TrendingUp,
  Database,
} from "lucide-react";
import { getAgents, runAgents, cancelAgents, retryAgents } from "@/lib/api";
import { RawDataViewer } from "@/components/common/RawDataViewer";
import type { AgentAnalysisResult } from "@/lib/types";

// ─── Types ────────────────────────────────────────────────────────────────────

type Severity = "critical" | "high" | "medium" | "low" | "info";
type VerifiedStatus = "verified" | "unverified" | "rejected" | "downgraded";
type SourceLabel = "FACT" | "INFERENCE" | "UNVERIFIED" | "LLM_SUMMARY";

interface EvidenceItem {
  file: string;
  start_line: number;
  end_line: number;
  symbol?: string;
  snippet?: string;
  reason: string;
}

interface Finding {
  id: string;
  agent: string;
  finding: string;
  severity: Severity;
  confidence: number;
  source_label: SourceLabel;
  verified: VerifiedStatus;
  verification_note?: string;
  evidence: EvidenceItem[];
  impact: string;
  recommendation: string;
  tags: string[];
}

interface V2AgentResult {
  status: string;
  agent: string;
  findings: Finding[];
  findings_count?: number;
  severity_counts?: Record<string, number>;
  error?: string;
  [key: string]: any;
}

interface AnalysisStatus {
  repository_scan?: string;
  dependency_graph?: string;
  workflow_analysis?: string;
  security_scan?: string;
  performance_scan?: string;
  reliability_check?: string;
  quality_analysis?: string;
  critic_verification?: string;
  llm_synthesis?: string;
  llm_model?: string;
}

// ─── Constants ────────────────────────────────────────────────────────────────

const SEVERITY_CONFIG: Record<
  Severity,
  { label: string; color: string; bg: string; dot: string }
> = {
  critical: {
    label: "CRITICAL",
    color: "text-red-400",
    bg: "bg-red-500/10 border-red-500/20",
    dot: "bg-red-400",
  },
  high: {
    label: "HIGH",
    color: "text-orange-400",
    bg: "bg-orange-500/10 border-orange-500/20",
    dot: "bg-orange-400",
  },
  medium: {
    label: "MEDIUM",
    color: "text-yellow-400",
    bg: "bg-yellow-500/10 border-yellow-500/20",
    dot: "bg-yellow-400",
  },
  low: {
    label: "LOW",
    color: "text-blue-400",
    bg: "bg-blue-500/10 border-blue-500/20",
    dot: "bg-blue-400",
  },
  info: {
    label: "INFO",
    color: "text-slate-400",
    bg: "bg-slate-500/10 border-slate-500/20",
    dot: "bg-slate-400",
  },
};

const VERIFIED_CONFIG: Record<
  VerifiedStatus,
  { label: string; color: string; icon: React.ReactNode }
> = {
  verified: {
    label: "VERIFIED",
    color: "text-emerald-400",
    icon: <CheckCircle2 size={10} />,
  },
  unverified: {
    label: "UNVERIFIED",
    color: "text-slate-400",
    icon: <Clock size={10} />,
  },
  downgraded: {
    label: "DOWNGRADED",
    color: "text-yellow-400",
    icon: <AlertTriangle size={10} />,
  },
  rejected: {
    label: "REJECTED",
    color: "text-red-400",
    icon: <XCircle size={10} />,
  },
};

const SOURCE_CONFIG: Record<SourceLabel, { label: string; color: string }> = {
  FACT: { label: "FACT", color: "text-emerald-400" },
  INFERENCE: { label: "INFERENCE", color: "text-yellow-400" },
  UNVERIFIED: { label: "UNVERIFIED", color: "text-slate-400" },
  LLM_SUMMARY: { label: "LLM SUMMARY", color: "text-purple-400" },
};

const AGENT_V2_CONFIG: Record<
  string,
  { name: string; icon: React.ReactNode; description: string }
> = {
  repository: {
    name: "Repository Intelligence",
    icon: <Target size={14} />,
    description: "Languages, frameworks, entrypoints, databases",
  },
  architecture: {
    name: "Architecture Analyzer",
    icon: <Layers size={14} />,
    description: "Layers, violations, circular deps, coupling",
  },
  dependency: {
    name: "Dependency + Blast Radius",
    icon: <GitBranch size={14} />,
    description: "Fan-in, fan-out, blast radius from real graph",
  },
  workflow: {
    name: "Workflow Tracer",
    icon: <Workflow size={14} />,
    description: "HTTP routes traced with STATIC/UNVERIFIED labels",
  },
  reliability: {
    name: "Reliability Check",
    icon: <Server size={14} />,
    description: "Tests, CI, Docker, silent exceptions",
  },
  security: {
    name: "Security Scanner",
    icon: <Lock size={14} />,
    description: "Hardcoded secrets, SQL injection, CORS, JWT",
  },
  performance: {
    name: "Performance Analyzer",
    icon: <Zap size={14} />,
    description: "N+1 queries, blocking I/O, unbounded queries",
  },
  quality: {
    name: "Quality Analyzer",
    icon: <BarChart3 size={14} />,
    description: "Untested files, complexity, dead code",
  },
  objective: {
    name: "Objective & Anchors",
    icon: <Search size={14} />,
    description: "User-defined analysis objective with code evidence",
  },
};

// ─── Sub-components ───────────────────────────────────────────────────────────

function SeverityBar({ counts }: { counts: Record<string, number> }) {
  const order: Severity[] = ["critical", "high", "medium", "low", "info"];
  const total = order.reduce((s, k) => s + (counts[k] || 0), 0);
  if (total === 0)
    return <span className="text-xs text-slate-500">No findings</span>;
  return (
    <div className="flex items-center gap-2">
      {order.map((sev) => {
        const count = counts[sev] || 0;
        if (count === 0) return null;
        const cfg = SEVERITY_CONFIG[sev];
        return (
          <span
            key={sev}
            className={`flex items-center gap-1 text-[10px] font-semibold ${cfg.color}`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot}`} />
            {count}
          </span>
        );
      })}
      <span className="text-[10px] text-slate-500 ml-1">= {total} total</span>
    </div>
  );
}

function SourceBadge({ label }: { label: SourceLabel }) {
  const cfg = SOURCE_CONFIG[label] || SOURCE_CONFIG.UNVERIFIED;
  return (
    <span
      className={`text-[9px] font-bold uppercase tracking-widest px-1.5 py-0.5 rounded border border-current/20 ${cfg.color}`}
    >
      {cfg.label}
    </span>
  );
}

function VerifiedBadge({ status }: { status: VerifiedStatus }) {
  const cfg = VERIFIED_CONFIG[status] || VERIFIED_CONFIG.unverified;
  return (
    <span
      className={`flex items-center gap-0.5 text-[9px] font-bold uppercase tracking-widest ${cfg.color}`}
    >
      {cfg.icon}
      {cfg.label}
    </span>
  );
}

function SeverityBadge({ severity }: { severity: Severity }) {
  const cfg = SEVERITY_CONFIG[severity] || SEVERITY_CONFIG.info;
  return (
    <span
      className={`text-[9px] font-bold uppercase tracking-widest px-1.5 py-0.5 rounded border ${cfg.bg} ${cfg.color}`}
    >
      {cfg.label}
    </span>
  );
}

function FindingCard({ finding }: { finding: Finding }) {
  const [expanded, setExpanded] = useState(false);
  if (finding.verified === "rejected") return null;

  return (
    <div
      className={`border rounded-lg overflow-hidden ${finding.verified === "verified" ? "border-white/10" : "border-white/5"}`}
    >
      {/* Header */}
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-start gap-3 p-3 text-left hover:bg-white/[0.03] transition-colors"
      >
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1 flex-wrap">
            <SeverityBadge severity={finding.severity} />
            <VerifiedBadge status={finding.verified} />
            <SourceBadge label={finding.source_label} />
            <span className="text-[9px] text-slate-500 ml-auto">
              confidence {finding.confidence}%
            </span>
          </div>
          <p className="text-xs text-slate-200 leading-snug font-medium">
            {finding.finding}
          </p>
        </div>
        {expanded ? (
          <ChevronDown
            size={12}
            className="text-slate-400 mt-1 flex-shrink-0"
          />
        ) : (
          <ChevronRight
            size={12}
            className="text-slate-400 mt-1 flex-shrink-0"
          />
        )}
      </button>

      {/* Expanded body */}
      {expanded && (
        <div className="border-t border-white/5 p-3 space-y-3 bg-black/20">
          {/* Impact */}
          <div>
            <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
              Impact
            </p>
            <p className="text-xs text-slate-300">{finding.impact}</p>
          </div>

          {/* Recommendation */}
          <div>
            <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
              Recommendation
            </p>
            <p className="text-xs text-slate-300">{finding.recommendation}</p>
          </div>

          {/* Evidence */}
          {finding.evidence?.length > 0 && (
            <div>
              <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
                Evidence
              </p>
              {finding.evidence.map((ev, i) => (
                <div
                  key={i}
                  className="bg-black/30 rounded p-2 mb-1.5 border border-white/5"
                >
                  <div className="flex items-center gap-2 mb-1">
                    <FileCode
                      size={10}
                      className="text-slate-400 flex-shrink-0"
                    />
                    <span className="text-[10px] text-blue-400 font-mono truncate">
                      {ev.file}
                    </span>
                    {ev.start_line > 0 && (
                      <span className="text-[9px] text-slate-500 flex-shrink-0">
                        L{ev.start_line}
                        {ev.end_line !== ev.start_line ? `–${ev.end_line}` : ""}
                      </span>
                    )}
                  </div>
                  {ev.snippet && (
                    <pre className="text-[10px] text-slate-300 font-mono bg-black/40 rounded p-1.5 mt-1 overflow-x-auto whitespace-pre-wrap max-h-24">
                      {ev.snippet}
                    </pre>
                  )}
                  <p className="text-[10px] text-slate-400 mt-1 italic">
                    {ev.reason}
                  </p>
                </div>
              ))}
            </div>
          )}

          {/* Tags */}
          {finding.tags?.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {finding.tags.map((tag) => (
                <span
                  key={tag}
                  className="text-[9px] px-1.5 py-0.5 rounded bg-white/[0.04] text-slate-400 border border-white/5"
                >
                  {tag}
                </span>
              ))}
            </div>
          )}

          {/* Verification note */}
          {finding.verification_note && (
            <p className="text-[10px] text-slate-500 italic border-t border-white/5 pt-2">
              Critic: {finding.verification_note}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function AgentV2Panel({
  agentKey,
  result,
}: {
  agentKey: string;
  result: V2AgentResult;
}) {
  const [expanded, setExpanded] = useState(false);
  const cfg = AGENT_V2_CONFIG[agentKey];
  const findings = (result.findings || []).filter(
    (f) => f.verified !== "rejected"
  );
  const counts = result.severity_counts || {};
  const total = findings.length;
  const isError = result.status === "error" || result.status === "timeout";

  return (
    <div className="border border-white/10 rounded-xl overflow-hidden">
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center gap-3 p-4 text-left hover:bg-white/[0.03] transition-colors"
      >
        <div className="w-8 h-8 rounded-lg bg-white/[0.05] flex items-center justify-center text-slate-300 flex-shrink-0">
          {cfg?.icon || <Bot size={14} />}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-0.5">
            <span className="text-sm font-semibold text-slate-100">
              {cfg?.name || agentKey}
            </span>
            {isError ? (
              <span className="text-[9px] font-bold uppercase text-red-400">
                ERROR
              </span>
            ) : (
              <span className="text-[9px] font-bold uppercase text-emerald-400">
                DONE
              </span>
            )}
          </div>
          <p className="text-[11px] text-slate-400">{cfg?.description}</p>
        </div>
        <div className="flex items-center gap-3 flex-shrink-0">
          {!isError && <SeverityBar counts={counts} />}
          {expanded ? (
            <ChevronDown size={14} className="text-slate-400" />
          ) : (
            <ChevronRight size={14} className="text-slate-400" />
          )}
        </div>
      </button>

      {expanded && (
        <div className="border-t border-white/5 p-4 space-y-2">
          {isError && (
            <p className="text-xs text-red-400 bg-red-500/10 rounded p-2 border border-red-500/20">
              {result.error || "Agent failed"}
            </p>
          )}

          {/* Repository agent: show structured data */}
          {agentKey === "repository" && !isError && (
            <RepositoryIntelligencePanel result={result} />
          )}

          {/* Reliability agent: show checks */}
          {agentKey === "reliability" && !isError && (
            <ReliabilityChecksPanel result={result} />
          )}

          {/* Workflow agent: show workflows */}
          {agentKey === "workflow" && !isError && (
            <WorkflowPanel result={result} />
          )}

          {/* All agents: show findings */}
          {findings.length === 0 && !isError && (
            <p className="text-xs text-slate-500 text-center py-3">
              No actionable findings
            </p>
          )}
          {findings.slice(0, 15).map((f) => (
            <FindingCard key={f.id} finding={f} />
          ))}
          {findings.length > 15 && (
            <p className="text-[10px] text-slate-500 text-center py-1">
              +{findings.length - 15} more findings
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function RepositoryIntelligencePanel({ result }: { result: V2AgentResult }) {
  const langs: any[] = result.languages || [];
  const frameworks: any[] = result.frameworks || [];
  const entrypoints: any[] = result.entrypoints || [];
  const databases: any[] = result.databases || [];

  return (
    <div className="space-y-3 mb-3">
      {langs.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
            Languages
          </p>
          <div className="flex flex-wrap gap-1.5">
            {langs.map((l) => (
              <span
                key={l.name}
                className="text-[10px] px-2 py-0.5 rounded-full bg-blue-500/10 border border-blue-500/20 text-blue-300"
              >
                {l.name} {l.pct}%
              </span>
            ))}
          </div>
        </div>
      )}
      {frameworks.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
            Frameworks <span className="text-slate-500">(evidence-backed)</span>
          </p>
          <div className="space-y-1">
            {frameworks.slice(0, 6).map((fw) => (
              <div
                key={fw.name}
                className="flex items-center gap-2 text-[10px]"
              >
                <span className="text-slate-200 font-medium w-24">
                  {fw.name}
                </span>
                <span className="text-slate-500 font-mono truncate">
                  {fw.evidence_file}:{fw.evidence_line}
                </span>
                <span className="text-emerald-400 ml-auto">
                  {fw.confidence}%
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
      {databases.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
            Databases
          </p>
          <div className="flex flex-wrap gap-1.5">
            {databases.map((db) => (
              <span
                key={db.name}
                className="text-[10px] px-2 py-0.5 rounded-full bg-purple-500/10 border border-purple-500/20 text-purple-300"
              >
                {db.name}
              </span>
            ))}
          </div>
        </div>
      )}
      {entrypoints.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
            Entrypoints
          </p>
          <div className="space-y-1">
            {entrypoints.slice(0, 4).map((ep, i) => (
              <div
                key={i}
                className="text-[10px] font-mono text-slate-300 flex items-center gap-2"
              >
                <Terminal size={9} className="text-slate-400 flex-shrink-0" />
                <span className="truncate">{ep.path}</span>
                <span className="text-slate-500 text-[9px] flex-shrink-0">
                  {ep.type}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function ReliabilityChecksPanel({ result }: { result: V2AgentResult }) {
  const checks: any[] = result.checks || [];
  const overall: string = result.overall || "UNKNOWN";

  const overallColor =
    overall === "HEALTHY"
      ? "text-emerald-400"
      : overall === "DEGRADED"
        ? "text-yellow-400"
        : overall === "BROKEN"
          ? "text-red-400"
          : "text-slate-400";

  const statusIcon = (s: string) => {
    if (s === "PASS")
      return <CheckCircle2 size={10} className="text-emerald-400" />;
    if (s === "FAIL") return <XCircle size={10} className="text-red-400" />;
    if (s === "WARN")
      return <AlertTriangle size={10} className="text-yellow-400" />;
    return <Clock size={10} className="text-slate-400" />;
  };

  return (
    <div className="mb-3">
      <div className={`text-sm font-bold mb-3 ${overallColor}`}>
        Overall: {overall}
      </div>
      <div className="space-y-1.5">
        {checks.map((c, i) => (
          <div key={i} className="flex items-start gap-2 text-[10px]">
            <div className="mt-0.5 flex-shrink-0">{statusIcon(c.status)}</div>
            <div className="flex-1">
              <span className="text-slate-200 font-medium">{c.name}</span>
              {c.status !== "SANDBOX_UNAVAILABLE" && (
                <span className="text-slate-500 ml-2">{c.evidence}</span>
              )}
              {c.status === "SANDBOX_UNAVAILABLE" && (
                <span className="text-slate-600 ml-2 italic">
                  sandbox unavailable
                </span>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function WorkflowPanel({ result }: { result: V2AgentResult }) {
  const workflows: any[] = result.workflows || [];

  const evTypeColor = (t: string) => {
    if (t === "STATIC_IMPORT") return "text-emerald-400";
    if (t === "ROUTE_DEFINED") return "text-blue-400";
    if (t === "FUNCTION_CALL") return "text-purple-400";
    return "text-slate-500";
  };

  if (workflows.length === 0) return null;

  return (
    <div className="mb-3 space-y-3">
      {workflows.slice(0, 5).map((wf) => (
        <div key={wf.id} className="border border-white/5 rounded-lg p-2.5">
          <div className="flex items-center gap-2 mb-2">
            <Workflow size={10} className="text-slate-400" />
            <span className="text-[11px] font-semibold text-slate-200">
              {wf.name}
            </span>
            <span
              className={`text-[9px] ml-auto font-bold uppercase ${
                wf.confidence === "high"
                  ? "text-emerald-400"
                  : wf.confidence === "medium"
                    ? "text-yellow-400"
                    : "text-red-400"
              }`}
            >
              {wf.confidence} confidence
            </span>
          </div>
          <div className="space-y-1">
            {(wf.steps || []).slice(0, 6).map((step: any, i: number) => (
              <div key={i} className="flex items-center gap-2 text-[10px]">
                <span className="text-slate-600 w-4 flex-shrink-0">
                  {step.step}.
                </span>
                <span className="font-mono text-slate-300 truncate flex-1">
                  {step.file?.split("/").slice(-2).join("/")}
                </span>
                <span
                  className={`text-[9px] font-bold flex-shrink-0 ${evTypeColor(step.evidence_type)}`}
                >
                  {step.evidence_type}
                </span>
              </div>
            ))}
          </div>
        </div>
      ))}
      {workflows.length > 5 && (
        <p className="text-[10px] text-slate-500 text-center">
          +{workflows.length - 5} more workflows
        </p>
      )}
      <p className="text-[9px] text-slate-600 italic">
        STATIC_IMPORT = code-verified · ROUTE_DEFINED = code-verified ·
        UNVERIFIED = inferred only
      </p>
    </div>
  );
}

function AnalysisStatusPanel({ status }: { status: AnalysisStatus }) {
  const checks: [string, string | undefined][] = [
    ["Repository scan", status.repository_scan],
    ["Dependency graph", status.dependency_graph],
    ["Workflow analysis", status.workflow_analysis],
    ["Security scan", status.security_scan],
    ["Performance scan", status.performance_scan],
    ["Reliability check", status.reliability_check],
    ["Quality analysis", status.quality_analysis],
    ["Critic verification", status.critic_verification],
    ["LLM synthesis", status.llm_synthesis],
  ];

  return (
    <div className="border border-white/10 rounded-xl p-4 bg-white/[0.02]">
      <p className="text-[10px] font-bold uppercase tracking-widest text-slate-400 mb-3">
        Analysis Status
      </p>
      <div className="space-y-1.5">
        {checks.map(([label, state]) => {
          const isOk = state === "completed";
          const isDegraded = state === "degraded";
          const isErr =
            state === "error" || state === "timeout" || state === "failed";
          return (
            <div key={label} className="flex items-center justify-between">
              <span className="text-[11px] text-slate-300">{label}</span>
              {isOk ? (
                <span className="text-[10px] font-semibold text-emerald-400 flex items-center gap-1">
                  <CheckCircle2 size={10} /> Done
                </span>
              ) : isDegraded ? (
                <span className="text-[10px] font-semibold text-yellow-400 flex items-center gap-1">
                  <AlertTriangle size={10} /> Degraded
                  {state === "degraded" &&
                    status.llm_model &&
                    label === "LLM synthesis" && (
                      <span className="text-[9px] text-slate-500 ml-1">
                        ({status.llm_model})
                      </span>
                    )}
                </span>
              ) : isErr ? (
                <span className="text-[10px] font-semibold text-red-400 flex items-center gap-1">
                  <XCircle size={10} /> {state}
                </span>
              ) : (
                <span className="text-[10px] text-slate-500">—</span>
              )}
            </div>
          );
        })}
      </div>
      {status.llm_model && status.llm_synthesis === "completed" && (
        <p className="text-[9px] text-slate-500 mt-2 pt-2 border-t border-white/5">
          LLM: {status.llm_model} via Ollama
        </p>
      )}
    </div>
  );
}

function CriticSummaryPanel({ critic }: { critic: any }) {
  if (!critic || critic.status === "skipped") return null;
  return (
    <div className="border border-white/10 rounded-xl p-4 bg-white/[0.02]">
      <p className="text-[10px] font-bold uppercase tracking-widest text-slate-400 mb-3 flex items-center gap-1.5">
        <CheckCircle2 size={11} /> Critic Verification
      </p>
      <div className="grid grid-cols-4 gap-2">
        {[
          {
            label: "Verified",
            value: critic.verified_count,
            color: "text-emerald-400",
          },
          {
            label: "Downgraded",
            value: critic.downgraded_count,
            color: "text-yellow-400",
          },
          {
            label: "Rejected",
            value: critic.rejected_count,
            color: "text-red-400",
          },
          {
            label: "Unverified",
            value: critic.unverified_count,
            color: "text-slate-400",
          },
        ].map((item) => (
          <div key={item.label} className="text-center">
            <div className={`text-xl font-bold ${item.color}`}>
              {item.value ?? 0}
            </div>
            <div className="text-[9px] text-slate-500 uppercase">
              {item.label}
            </div>
          </div>
        ))}
      </div>
      {critic.verification_rate !== undefined && (
        <p className="text-[10px] text-slate-400 text-center mt-2">
          {critic.verification_rate}% of findings verified
        </p>
      )}
    </div>
  );
}

// ─── Main Component ───────────────────────────────────────────────────────────

export default function AgentsCommandCenterV2({ repoId }: { repoId: string }) {
  const [data, setData] = useState<AgentAnalysisResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [objective, setObjective] = useState("");
  const [anchorsText, setAnchorsText] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"v2" | "legacy">("v2");
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const pollStartTime = useRef<number | null>(null);

  const fetchData = useCallback(async () => {
    try {
      const result = await getAgents(repoId);
      setData(result);
      if (result?.status === "running") {
        if (!pollStartTime.current) {
          pollStartTime.current = Date.now();
        }
        if (Date.now() - pollStartTime.current > 180000) {
          // 3 minute watchdog
          setRunning(false);
          if (pollRef.current) {
            clearInterval(pollRef.current);
            pollRef.current = null;
          }
        } else {
          setRunning(true);
          // Auto-start polling if not already polling
          if (!pollRef.current) {
            pollRef.current = setInterval(fetchData, 4000);
          }
        }
      } else {
        setRunning(false);
        if (pollRef.current) {
          clearInterval(pollRef.current);
          pollRef.current = null;
        }
      }
    } catch (e) {
      console.error("getAgents failed", e);
    }
  }, [repoId]);

  useEffect(() => {
    fetchData();
    return () => {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [fetchData]);

  const handleRun = async (force = false) => {
    setActionError(null);
    setRunning(true);
    setLoading(true);
    pollStartTime.current = Date.now();
    const anchors = anchorsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      const resp = await runAgents(repoId, {
        objective: objective.trim() || undefined,
        anchors,
        force,
        include_llm: true,
      });
      if (resp.status === "failed") {
        setActionError(resp.message || "Failed to start analysis.");
        setRunning(false);
        return;
      }
      await fetchData();
      if (pollRef.current) clearInterval(pollRef.current);
      pollRef.current = setInterval(fetchData, 3000);
    } catch (e) {
      console.error("runAgents failed", e);
      setActionError("Could not start analysis. Please retry.");
      setRunning(false);
    } finally {
      setLoading(false);
    }
  };

  const handleCancel = async () => {
    setActionError(null);
    try {
      await cancelAgents(repoId);
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
      setRunning(false);
      await fetchData();
    } catch {
      setActionError("Could not cancel analysis.");
    }
  };

  const handleRetry = async () => {
    setActionError(null);
    setRunning(true);
    setLoading(true);
    pollStartTime.current = Date.now();
    const anchors = anchorsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      await retryAgents(repoId, {
        objective: objective.trim() || undefined,
        anchors: anchors.length ? anchors : undefined,
        force: true,
        include_llm: true,
      });
      await fetchData();
      if (pollRef.current) clearInterval(pollRef.current);
      pollRef.current = setInterval(fetchData, 3000);
    } catch {
      setActionError("Could not retry analysis.");
      setRunning(false);
    } finally {
      setLoading(false);
    }
  };

  const v2Results: Record<string, V2AgentResult> =
    (data as any)?.agents_v2 || {};
  const analysisStatus: AnalysisStatus = (data as any)?.analysis_status || {};
  const criticResult = (data as any)?.critic;
  const statusStr = String(data?.status || "idle");
  const isCompleted = statusStr === "completed";
  const isPartial = statusStr === "partial";
  const isFailed = statusStr === "failed";
  const isCancelled = statusStr === "cancelled";
  const isTimedOut = statusStr === "timed_out";
  const hasResults =
    isCompleted ||
    isPartial ||
    ((isFailed || isTimedOut || isCancelled) &&
      Object.keys(v2Results).length > 0);
  const progress = (data as any)?.progress;

  const totalFindings = Object.values(v2Results).reduce(
    (sum, r) => sum + (r.findings_count || r.findings?.length || 0),
    0
  );
  const allSeverityCounts: Record<string, number> = {};
  Object.values(v2Results).forEach((r) => {
    Object.entries(r.severity_counts || {}).forEach(([k, v]) => {
      allSeverityCounts[k] = (allSeverityCounts[k] || 0) + (v as number);
    });
  });

  return (
    <div className="h-full flex flex-col bg-[#0a0a0f] text-slate-100 font-sans">
      {/* Header */}
      <div className="border-b border-white/10 p-4 flex items-center gap-3">
        <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-violet-500/20 to-blue-500/20 flex items-center justify-center">
          <Brain size={16} className="text-violet-400" />
        </div>
        <div className="flex-1">
          <h2 className="text-sm font-bold text-slate-100">
            Agent Intelligence Center
          </h2>
          <p className="text-[11px] text-slate-400">
            8 specialized agents · evidence-backed findings · Critic
            verification
          </p>
        </div>
        <div className="flex items-center gap-2">
          {running && (
            <>
              <span className="flex items-center gap-1.5 text-[11px] text-blue-400 animate-pulse">
                <Loader2 size={12} className="animate-spin" />
                Analyzing…
              </span>
              <button
                onClick={handleCancel}
                className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-red-500/30 bg-red-500/10 hover:bg-red-500/20 text-red-300 transition-colors"
              >
                <XCircle size={12} />
                Cancel
              </button>
            </>
          )}
          {(isPartial || isFailed || isTimedOut || isCancelled) && !running && (
            <button
              onClick={handleRetry}
              disabled={loading}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-amber-500/30 bg-amber-500/10 hover:bg-amber-500/20 text-amber-300 transition-colors"
            >
              <RefreshCw size={12} />
              Retry
            </button>
          )}
          <button
            onClick={fetchData}
            className="p-1.5 rounded-lg hover:bg-white/[0.06] text-slate-400 hover:text-slate-200 transition-colors"
            title="Refresh"
          >
            <RefreshCw size={14} />
          </button>
          <button
            onClick={() => handleRun(true)}
            disabled={running || loading}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-violet-600 hover:bg-violet-500 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {loading ? (
              <Loader2 size={12} className="animate-spin" />
            ) : (
              <Play size={12} />
            )}
            {running ? "Running…" : "Run Analysis"}
          </button>
        </div>
      </div>

      {/* User-defined Objective & Anchor Controls */}
      <div className="border-b border-white/5 px-4 py-2.5 flex flex-col sm:flex-row gap-2 bg-white/[0.01]">
        <input
          type="text"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          placeholder="Optional analysis objective (e.g. Inspect dispatch flow for BaseCommand.main)"
          className="flex-1 bg-black/30 border border-white/10 rounded-lg px-3 py-1.5 text-xs text-slate-200 placeholder:text-slate-500 outline-none focus:border-violet-500/50"
        />
        <input
          type="text"
          value={anchorsText}
          onChange={(e) => setAnchorsText(e.target.value)}
          placeholder="Optional anchor symbols/files (comma-separated)"
          className="sm:w-72 bg-black/30 border border-white/10 rounded-lg px-3 py-1.5 text-xs text-slate-200 placeholder:text-slate-500 outline-none focus:border-violet-500/50"
        />
      </div>
      {actionError && (
        <div className="px-4 py-2 text-xs text-red-400 bg-red-500/5 border-b border-red-500/20">
          {actionError}
        </div>
      )}

      {/* Summary bar */}
      {hasResults && totalFindings > 0 && (
        <div className="border-b border-white/5 px-4 py-2.5 flex items-center gap-4">
          <span className="text-xs font-semibold text-slate-300">
            {totalFindings} total findings
          </span>
          <SeverityBar counts={allSeverityCounts} />
          {criticResult?.verified_count !== undefined && (
            <span className="text-[10px] text-emerald-400 ml-auto flex items-center gap-1">
              <CheckCircle2 size={9} />
              {criticResult.verified_count} verified by Critic
            </span>
          )}
        </div>
      )}

      {/* Body */}
      <div className="flex-1 overflow-y-auto">
        {!hasResults && !running && (
          <div className="flex flex-col items-center justify-center h-full text-center p-8">
            <div className="w-14 h-14 rounded-2xl bg-violet-500/10 flex items-center justify-center mb-4">
              <Bot size={28} className="text-violet-400" />
            </div>
            <h3 className="text-base font-semibold text-slate-200 mb-2">
              No analysis yet
            </h3>
            <p className="text-sm text-slate-400 max-w-xs mb-5">
              Run the Agent System V2 to get evidence-backed findings from 8
              specialized agents.
            </p>
            <button
              onClick={() => handleRun(true)}
              className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold bg-violet-600 hover:bg-violet-500 transition-colors"
            >
              <Play size={14} />
              {isCancelled || isTimedOut || isFailed
                ? "Retry Analysis"
                : "Run Analysis"}
            </button>
          </div>
        )}

        {running && !hasResults && (
          <div className="flex flex-col items-center justify-center h-48 gap-3">
            <Loader2 size={24} className="animate-spin text-violet-400" />
            <p className="text-sm text-slate-400">
              {progress
                ? `Running ${progress.completed_agents + progress.failed_agents} / ${progress.total_agents} agents…`
                : "Running 8 specialized agents…"}
            </p>
            {progress && (
              <div className="w-48 h-1.5 bg-white/10 rounded-full overflow-hidden mt-1">
                <div
                  className="h-full bg-violet-500 transition-all duration-300"
                  style={{
                    width: `${((progress.completed_agents + progress.failed_agents) / progress.total_agents) * 100}%`,
                  }}
                />
              </div>
            )}
            <p className="text-xs text-slate-500 mt-2">
              This typically takes 15–45 seconds
            </p>
          </div>
        )}

        {hasResults && (
          <div className="p-4 space-y-3">
            {isPartial && (
              <div className="border border-orange-500/30 rounded-xl p-3 bg-orange-500/10 text-xs text-orange-400 flex items-start gap-2 mb-3">
                <AlertTriangle size={14} className="mt-0.5 flex-shrink-0" />
                <span>
                  Analysis completed partially. Some agents timed out or failed
                  — incomplete runs are never marked complete. Click Retry to
                  re-run.
                </span>
              </div>
            )}
            {isTimedOut && (
              <div className="border border-amber-500/30 rounded-xl p-3 bg-amber-500/10 text-xs text-amber-300 flex items-start gap-2 mb-3">
                <Clock size={14} className="mt-0.5 flex-shrink-0" />
                <span>
                  {(data as any)?.error ||
                    "Analysis timed out or was interrupted. Click Retry to run again."}
                </span>
              </div>
            )}
            {isCancelled && (
              <div className="border border-slate-500/30 rounded-xl p-3 bg-slate-500/10 text-xs text-slate-300 flex items-start gap-2 mb-3">
                <XCircle size={14} className="mt-0.5 flex-shrink-0" />
                <span>
                  Analysis was cancelled before completion. Click Retry or Run
                  Analysis to start a new run.
                </span>
              </div>
            )}
            {isFailed && (
              <div className="border border-red-500/30 rounded-xl p-3 bg-red-500/10 text-xs text-red-400 flex items-start gap-2 mb-3">
                <AlertTriangle size={14} className="mt-0.5 flex-shrink-0" />
                <span>Analysis failed. Click Retry to run again.</span>
              </div>
            )}

            {/* Analysis Status */}
            <AnalysisStatusPanel status={analysisStatus} />

            {/* Critic Summary */}
            <CriticSummaryPanel critic={criticResult} />

            {/* V2 Agents */}
            <div className="space-y-2">
              <p className="text-[10px] font-bold uppercase tracking-widest text-slate-500 px-1">
                Specialized Agents — Evidence-Backed Findings
              </p>
              {Object.entries(v2Results).map(([key, result]) => (
                <AgentV2Panel key={key} agentKey={key} result={result} />
              ))}
            </div>

            {/* LLM unavailable notice */}
            {analysisStatus.llm_synthesis === "degraded" && (
              <div className="border border-yellow-500/20 rounded-xl p-3 bg-yellow-500/5 text-xs text-yellow-400 flex items-start gap-2">
                <AlertTriangle size={12} className="mt-0.5 flex-shrink-0" />
                <span>
                  Local LLM unavailable — showing verified repository analysis.
                  Deterministic findings are complete and accurate.
                </span>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
