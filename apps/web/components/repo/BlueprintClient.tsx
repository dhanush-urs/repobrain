"use client";

import React, { useState, useCallback, useMemo } from "react";
import {
  Map,
  RefreshCw,
  Copy,
  Check,
  Download,
  ChevronDown,
  ChevronRight,
  Layers,
  Box,
  GitBranch,
  Workflow,
  Users,
  Wrench,
  Terminal,
  Cpu,
  AlertCircle,
  Shield,
  Search,
  FileCode,
  Database,
  Settings,
  Zap,
  Code,
  Network,
  Globe,
  Activity,
  CheckCircle,
  XCircle,
} from "lucide-react";
import {
  getBlueprint,
  generateBlueprint,
  type BlueprintResult,
} from "@/lib/api";

type Props = { repoId: string };

/* ─── Evidence Types & Helpers ─────────────────────────────────────────────── */

type EvidenceRef = {
  source_type: string;
  file?: string;
  line?: number;
  line_end?: number;
  symbol?: string;
  basis?: string;
  details?: string;
};

function formatEvidence(e: EvidenceRef): string {
  const parts: string[] = [];
  if (e.file) parts.push(e.file.split("/").pop() || e.file);
  if (e.line)
    parts.push(
      `L${e.line}${e.line_end && e.line_end !== e.line ? `-${e.line_end}` : ""}`
    );
  if (e.symbol) parts.push(e.symbol);
  if (e.basis) parts.push(e.basis);
  return parts.join(" · ") || e.source_type;
}

function formatEvidenceArray(evidence: EvidenceRef[]): string {
  return evidence.map(formatEvidence).join("; ");
}

/* ─── Primitives ──────────────────────────────────────────────────────────── */

function Section({
  title,
  icon,
  children,
  defaultOpen = true,
  badge,
}: {
  title: string;
  icon: React.ReactNode;
  children: React.ReactNode;
  defaultOpen?: boolean;
  badge?: string | number;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] overflow-hidden">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center gap-3 px-5 py-4 text-left hover:bg-white/[0.02] transition-colors"
      >
        <span className="text-muted-foreground shrink-0">{icon}</span>
        <span className="font-semibold text-sm flex-1">{title}</span>
        {badge !== undefined && (
          <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-white/[0.06] text-muted-foreground mr-1">
            {badge}
          </span>
        )}
        {open ? (
          <ChevronDown size={14} className="text-muted-foreground" />
        ) : (
          <ChevronRight size={14} className="text-muted-foreground" />
        )}
      </button>
      {open && <div className="px-5 pb-5 pt-1">{children}</div>}
    </div>
  );
}

function CopyBtn({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      onClick={() => {
        navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      }}
      className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors shrink-0"
    >
      {copied ? (
        <Check size={12} className="text-emerald-400" />
      ) : (
        <Copy size={12} />
      )}
      {copied ? "Copied!" : label}
    </button>
  );
}

function Tag({
  children,
  color,
}: {
  children: React.ReactNode;
  color?: string;
}) {
  // Safety: prevent plain objects from being rendered as children (allow arrays & React elements!)
  const safeChildren =
    typeof children === "object" &&
    children !== null &&
    !Array.isArray(children) &&
    !React.isValidElement(children)
      ? JSON.stringify(children)
      : children;
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium border border-white/[0.05] ${color || "bg-white/[0.06] text-muted-foreground"}`}
    >
      {safeChildren}
    </span>
  );
}

function ConfBadge({ label, value }: { label: string; value: number }) {
  const c =
    value >= 80
      ? "text-emerald-400"
      : value >= 55
        ? "text-amber-400"
        : "text-rose-400";
  const bg =
    value >= 80
      ? "bg-emerald-500/10"
      : value >= 55
        ? "bg-amber-500/10"
        : "bg-rose-500/10";
  return (
    <div
      className={`flex items-center justify-between p-2.5 rounded-lg ${bg} border border-white/[0.05]`}
    >
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className={`text-sm font-bold ${c}`}>{value}%</span>
    </div>
  );
}

function SevBadge({ sev }: { sev: string }) {
  const c: Record<string, string> = {
    high: "bg-rose-500/10 text-rose-400 border-rose-500/20",
    medium: "bg-amber-500/10 text-amber-400 border-amber-500/20",
    low: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
    info: "bg-blue-500/10 text-blue-400 border-blue-500/20",
  };
  return <Tag color={c[sev] || c.low}>{sev}</Tag>;
}

/* ─── Repository Overview ──────────────────────────────────────────────────── */

function RepoOverviewSection({ data }: { data: any }) {
  if (!data) return null;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-lg font-bold text-foreground">{data.type}</span>
        <Tag
          color={`${data.type_confidence >= 80 ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" : "bg-amber-500/10 text-amber-400 border-amber-500/20"}`}
        >
          {data.type_confidence}% confidence
        </Tag>
      </div>
      <p className="text-sm text-muted-foreground leading-relaxed">
        {data.description}
      </p>
      {data.type_evidence?.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/50 mb-1.5">
            Evidence
          </p>
          <div className="flex flex-wrap gap-1.5">
            {data.type_evidence.map((e: EvidenceRef, i: number) => (
              <span
                key={i}
                className="text-[11px] font-mono bg-white/[0.04] rounded px-2 py-0.5 text-muted-foreground/70"
              >
                {formatEvidence(e)}
              </span>
            ))}
          </div>
        </div>
      )}
      {data.repository_url && (
        <p className="text-xs font-mono text-muted-foreground/30">
          {data.repository_url}
        </p>
      )}
    </div>
  );
}

/* ─── Architecture Analysis ──────────────────────────────────────────────── */

function ArchAnalysisSection({ data }: { data: any }) {
  if (!data) return null;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-base font-bold text-foreground">
          {data.primary_pattern}
        </span>
        <Tag
          color={`${data.confidence >= 80 ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" : "bg-amber-500/10 text-amber-400 border-amber-500/20"}`}
        >
          {data.confidence}%
        </Tag>
        {data.secondary_patterns?.map((p: string) => (
          <Tag key={p}>{p}</Tag>
        ))}
      </div>
      <p className="text-sm text-muted-foreground leading-relaxed">
        {data.description}
      </p>
      {data.evidence?.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/50 mb-1.5">
            Evidence
          </p>
          <div className="flex flex-wrap gap-1.5">
            {data.evidence.map((e: EvidenceRef, i: number) => (
              <span
                key={i}
                className="text-[11px] font-mono bg-white/[0.04] rounded px-2 py-0.5 text-muted-foreground/70"
              >
                {formatEvidence(e)}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/* ─── Tech Stack ─────────────────────────────────────────────────────────── */

function TechStackSection({ data }: { data: Record<string, any> }) {
  const cats = [
    { key: "backend_frameworks", label: "Backend", color: "text-emerald-400" },
    { key: "frontend_frameworks", label: "Frontend", color: "text-blue-400" },
    { key: "databases", label: "Databases", color: "text-amber-400" },
    { key: "ai_ml", label: "AI / ML", color: "text-purple-400" },
    { key: "orm_migrations", label: "ORM", color: "text-orange-400" },
    { key: "task_queues", label: "Task Queues", color: "text-cyan-400" },
    { key: "testing", label: "Testing", color: "text-pink-400" },
    { key: "infrastructure", label: "Infrastructure", color: "text-slate-400" },
  ];
  return (
    <div className="space-y-3">
      {cats.map(({ key, label, color }) => {
        const items: any[] = data[key];
        if (!items?.length) return null;
        return (
          <div key={key} className="flex items-start gap-3">
            <span
              className={`text-[11px] font-bold uppercase tracking-wider w-28 shrink-0 mt-1 ${color}`}
            >
              {label}
            </span>
            <div className="flex flex-wrap gap-1.5">
              {items.map((t: any) => (
                <div key={t.name} className="group relative">
                  <Tag>{t.name}</Tag>
                  {t.evidence?.length > 0 && (
                    <span className="absolute bottom-full left-0 mb-1 hidden group-hover:block text-[10px] bg-black/80 text-white rounded px-2 py-1 whitespace-nowrap z-10">
                      {formatEvidenceArray(t.evidence)}
                    </span>
                  )}
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/* ─── Business Domains ────────────────────────────────────────────────────── */

function BusinessDomainsSection({ data }: { data: any[] }) {
  if (!data?.length)
    return (
      <p className="text-xs text-muted-foreground">
        No business domains detected.
      </p>
    );
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {data.map((d: any, i: number) => (
        <div
          key={i}
          className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01] space-y-2"
        >
          <p className="text-sm font-semibold text-foreground">{d.name}</p>
          <p className="text-xs text-muted-foreground leading-relaxed">
            {d.description}
          </p>
          {d.key_responsibilities?.length > 0 && (
            <ul className="space-y-0.5">
              {d.key_responsibilities
                .slice(0, 3)
                .map((r: string, ri: number) => (
                  <li
                    key={ri}
                    className="text-[11px] text-muted-foreground/70 flex gap-1.5"
                  >
                    <span className="text-muted-foreground/30">•</span>
                    {r}
                  </li>
                ))}
            </ul>
          )}
          <div className="flex flex-wrap gap-1 pt-1">
            {d.api_routes?.slice(0, 3).map((r: string) => (
              <span
                key={r}
                className="text-[10px] font-mono bg-blue-500/10 text-blue-400 rounded px-1.5 py-0.5"
              >
                {r}
              </span>
            ))}
            {d.services?.slice(0, 3).map((s: string) => (
              <span
                key={s}
                className="text-[10px] font-mono bg-emerald-500/10 text-emerald-400 rounded px-1.5 py-0.5"
              >
                {s}
              </span>
            ))}
            {d.tables?.slice(0, 2).map((t: string) => (
              <span
                key={t}
                className="text-[10px] font-mono bg-amber-500/10 text-amber-400 rounded px-1.5 py-0.5"
              >
                DB: {t}
              </span>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

/* ─── Service Architecture ────────────────────────────────────────────────── */

function ServiceArchSection({ data }: { data: any[] }) {
  if (!data?.length)
    return (
      <p className="text-xs text-muted-foreground">No services detected.</p>
    );
  const riskColor: Record<string, string> = {
    high: "bg-rose-500/10 text-rose-400 border-rose-500/20",
    medium: "bg-amber-500/10 text-amber-400 border-amber-500/20",
    low: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
  };
  return (
    <div className="space-y-2">
      {data.map((s: any, i: number) => (
        <div
          key={i}
          className="flex items-start gap-3 p-2.5 rounded-lg border border-white/[0.04] bg-white/[0.01]"
        >
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xs font-semibold text-foreground">
                {s.name}
              </span>
              {s.domain && <Tag>{s.domain}</Tag>}
              {s.risk_level && s.risk_level !== "low" && (
                <Tag color={riskColor[s.risk_level]}>{s.risk_level} risk</Tag>
              )}
            </div>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              {s.purpose}
            </p>
            {s.methods?.length > 0 && (
              <div className="flex flex-wrap gap-1 mt-1">
                {s.methods.slice(0, 5).map((m: string) => (
                  <code
                    key={m}
                    className="text-[10px] bg-white/[0.04] rounded px-1.5 py-0.5 text-muted-foreground/60"
                  >
                    {m}()
                  </code>
                ))}
              </div>
            )}
          </div>
          <span className="text-[10px] font-mono text-muted-foreground/30 shrink-0">
            {s.file?.split("/").slice(-1)[0]}
          </span>
        </div>
      ))}
    </div>
  );
}

/* ─── Core Workflows ─────────────────────────────────────────────────────── */

function WorkflowsSection({ data }: { data: any[] }) {
  if (!data?.length)
    return (
      <p className="text-xs text-muted-foreground">No workflows detected.</p>
    );
  return (
    <div className="space-y-4">
      {data.map((wf: any, i: number) => (
        <div
          key={i}
          className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01] space-y-3"
        >
          <p className="text-sm font-semibold text-foreground">{wf.name}</p>
          <div className="grid grid-cols-1 gap-2 text-xs">
            <div>
              <p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground/50 mb-0.5">
                Trigger
              </p>
              <p className="text-muted-foreground">{wf.trigger}</p>
            </div>
            {wf.actors?.length > 0 && (
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground/50 mb-0.5">
                  Actors
                </p>
                <div className="flex flex-wrap gap-1">
                  {wf.actors.map((a: string) => (
                    <Tag key={a}>{a}</Tag>
                  ))}
                </div>
              </div>
            )}
            <div>
              <p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground/50 mb-0.5">
                Steps
              </p>
              <ol className="space-y-0.5">
                {wf.steps?.map((s: any, si: number) => {
                  const step =
                    typeof s === "string"
                      ? s
                      : `[${s.actor}] ${s.action} — ${s.description}`;
                  return (
                    <li key={si} className="flex gap-2 text-muted-foreground">
                      <span className="text-muted-foreground/30 font-bold w-4 shrink-0">
                        {si + 1}.
                      </span>
                      {step}
                    </li>
                  );
                })}
              </ol>
            </div>
            {wf.failure_points?.length > 0 && (
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wide text-rose-500/60 mb-0.5">
                  Failure Points
                </p>
                <div className="flex flex-wrap gap-1">
                  {wf.failure_points.map((fp: string, fi: number) => (
                    <span
                      key={fi}
                      className="text-[10px] text-rose-400/70 bg-rose-500/5 px-1.5 py-0.5 rounded"
                    >
                      {fp}
                    </span>
                  ))}
                </div>
              </div>
            )}
            <div>
              <p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground/50 mb-0.5">
                Output
              </p>
              <p className="text-muted-foreground">{wf.output}</p>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ─── API Spec ───────────────────────────────────────────────────────────── */

function ApiSpecSection({ data }: { data: any[] }) {
  if (!data?.length)
    return (
      <p className="text-xs text-muted-foreground">No API routes detected.</p>
    );
  const mc: Record<string, string> = {
    GET: "text-emerald-400",
    POST: "text-blue-400",
    PUT: "text-amber-400",
    PATCH: "text-orange-400",
    DELETE: "text-rose-400",
  };
  return (
    <div className="space-y-1.5">
      {data.map((a: any, i: number) => (
        <div
          key={i}
          className="flex items-start gap-2 p-2.5 rounded-lg bg-white/[0.01] border border-white/[0.04]"
        >
          <span
            className={`text-[11px] font-bold w-14 shrink-0 ${mc[a.method] || "text-muted-foreground"}`}
          >
            {a.method}
          </span>
          <div className="flex-1 min-w-0">
            <code className="text-xs font-mono text-foreground/80">
              {a.path}
            </code>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              {a.purpose}
            </p>
            <div className="flex flex-wrap gap-1 mt-1">
              {a.handler && <Tag>{a.handler}</Tag>}
              {a.auth_required && (
                <Tag color="bg-rose-500/10 text-rose-400 border-rose-500/20">
                  🔒 Auth
                </Tag>
              )}
              {a.request_model && (
                <Tag color="bg-blue-500/10 text-blue-400 border-blue-500/20">
                  req: {a.request_model}
                </Tag>
              )}
              {a.response_model && (
                <Tag color="bg-emerald-500/10 text-emerald-400 border-emerald-500/20">
                  res: {a.response_model}
                </Tag>
              )}
              {a.related_service && (
                <Tag color="bg-purple-500/10 text-purple-400 border-purple-500/20">
                  {a.related_service}
                </Tag>
              )}
              {a.related_tables?.map((t: string) => (
                <Tag
                  key={t}
                  color="bg-amber-500/10 text-amber-400 border-amber-500/20"
                >
                  DB: {t}
                </Tag>
              ))}
            </div>
          </div>
          <span className="text-[10px] text-muted-foreground/30 font-mono shrink-0">
            {a.file?.split("/").pop()}
          </span>
        </div>
      ))}
    </div>
  );
}

/* ─── Database Schema ────────────────────────────────────────────────────── */

function DatabaseSection({ data }: { data: any }) {
  if (!data) return null;
  return (
    <div className="space-y-3">
      {data.db_type && <Tag>{data.db_type}</Tag>}
      {data.entity_diagram && (
        <pre className="text-[11px] font-mono text-muted-foreground bg-white/[0.02] rounded-lg p-3 border border-white/[0.05] overflow-auto max-h-64 whitespace-pre-wrap">
          {data.entity_diagram}
        </pre>
      )}
      {data.tables?.length > 0 &&
        data.tables.map((t: any, i: number) => (
          <div
            key={i}
            className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]"
          >
            <div className="flex items-center gap-2 mb-2">
              <span className="text-xs font-semibold font-mono text-foreground">
                {t.name}
              </span>
              <Tag>{t.source_type || "SQL"}</Tag>
            </div>
            {t.columns?.map((c: any, ci: number) => (
              <div key={ci} className="flex items-center gap-2 text-xs">
                <span className="font-mono text-foreground/70 w-24 shrink-0">
                  {c.name}
                </span>
                <span className="font-mono text-amber-400/70">{c.type}</span>
                {c.nullable && (
                  <span className="text-muted-foreground/30 text-[10px]">
                    nullable
                  </span>
                )}
              </div>
            ))}
            {t.relations?.map((r: string, ri: number) => (
              <p key={ri} className="text-[11px] text-muted-foreground/50 mt-1">
                {r}
              </p>
            ))}
          </div>
        ))}
    </div>
  );
}

/* ─── Config Map ─────────────────────────────────────────────────────────── */

function ConfigSection({ data }: { data: any[] }) {
  if (!data?.length)
    return (
      <p className="text-xs text-muted-foreground">
        No environment variables detected.
      </p>
    );
  const catC: Record<string, string> = {
    secret: "bg-rose-500/10 text-rose-400 border-rose-500/20",
    connection: "bg-blue-500/10 text-blue-400 border-blue-500/20",
    runtime: "bg-amber-500/10 text-amber-400 border-amber-500/20",
    config: "bg-slate-500/10 text-slate-400 border-slate-500/20",
  };
  return (
    <div className="space-y-1.5">
      {data.map((e: any, i: number) => (
        <div
          key={i}
          className="flex items-start gap-3 p-2.5 rounded-lg bg-white/[0.01] border border-white/[0.04]"
        >
          <code className="text-xs font-mono text-foreground/80 flex-1">
            {e.name}
          </code>
          <div className="flex gap-1.5 shrink-0">
            <Tag color={catC[e.category] || catC.config}>{e.category}</Tag>
            {e.required && (
              <Tag color="bg-rose-500/10 text-rose-400 border-rose-500/20">
                required
              </Tag>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

/* ─── Security ────────────────────────────────────────────────────────────── */

function SecuritySection({ data }: { data: any }) {
  if (!data) return null;
  return (
    <div className="space-y-4">
      {data.auth_mechanisms?.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/50 mb-2">
            Auth Mechanisms
          </p>
          <div className="flex flex-wrap gap-1.5">
            {data.auth_mechanisms.map((m: string) => (
              <Tag
                key={m}
                color="bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
              >
                {m}
              </Tag>
            ))}
          </div>
        </div>
      )}
      <div className="grid grid-cols-2 gap-2">
        {[
          { label: "CORS Configured", val: data.cors_configured },
          { label: "Rate Limiting", val: data.rate_limiting },
          { label: "Input Validation", val: data.input_validation },
          { label: "Secret Management", val: data.secret_management },
        ].map(({ label, val }) => (
          <div
            key={label}
            className="flex items-center gap-2 p-2 rounded-lg bg-white/[0.02] border border-white/[0.04]"
          >
            {val ? (
              <span className="text-emerald-400 text-xs">✓</span>
            ) : (
              <span className="text-rose-400 text-xs">✗</span>
            )}
            <span className="text-xs text-muted-foreground">{label}</span>
          </div>
        ))}
      </div>
      {data.findings?.length > 0 && (
        <div className="space-y-1.5">
          {data.findings.map((f: any, fi: number) => (
            <div
              key={fi}
              className="flex items-start gap-2 p-2.5 rounded-lg border border-white/[0.04]"
            >
              <SevBadge sev={f.severity} />
              <p className="text-xs text-muted-foreground">{f.issue}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ─── Confidence Report ───────────────────────────────────────────────────── */

function ConfidenceSection({ data }: { data: any }) {
  if (!data) return null;
  const metrics = [
    { key: "repository_type", label: "Repository Type" },
    { key: "architecture", label: "Architecture" },
    { key: "tech_stack", label: "Tech Stack" },
    { key: "services", label: "Services" },
    { key: "workflows", label: "Workflows" },
    { key: "database", label: "Database" },
    { key: "api", label: "APIs" },
    { key: "domains", label: "Domains" },
  ];
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between p-4 rounded-xl bg-white/[0.03] border border-white/[0.07]">
        <div>
          <p className="text-xs text-muted-foreground">Overall Confidence</p>
          <p className="text-3xl font-bold mt-0.5">{data.overall}%</p>
          <p className="text-xs text-muted-foreground/50 mt-1">
            Content coverage: {data.content_coverage}%
          </p>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-2">
        {metrics.map(({ key, label }) => (
          <ConfBadge key={key} label={label} value={data[key] || 0} />
        ))}
      </div>
      {data.note && (
        <p className="text-[11px] text-muted-foreground/40">{data.note}</p>
      )}
    </div>
  );
}

/* ─── Evidence Report ────────────────────────────────────────────────────── */

function EvidenceSection({ data }: { data: any }) {
  if (!data) return null;
  return (
    <div className="space-y-3">
      <div className="flex gap-4">
        <div className="text-center">
          <p className="text-xl font-bold text-emerald-400">
            {data.validated_claims}
          </p>
          <p className="text-[11px] text-muted-foreground">Validated</p>
        </div>
        <div className="text-center">
          <p className="text-xl font-bold text-rose-400">
            {data.rejected_claims}
          </p>
          <p className="text-[11px] text-muted-foreground">Rejected</p>
        </div>
        <div className="text-center">
          <p className="text-xl font-bold">{data.total_claims}</p>
          <p className="text-[11px] text-muted-foreground">Total</p>
        </div>
      </div>
      {data.critic_notes?.length > 0 && (
        <div className="space-y-1">
          {data.critic_notes.map((n: string, i: number) => (
            <div
              key={i}
              className="flex items-start gap-2 text-xs text-muted-foreground p-2 bg-rose-500/5 rounded"
            >
              <span className="text-rose-400 shrink-0">✗</span>
              {n}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ─── Build Plan ─────────────────────────────────────────────────────────── */

function BuildPlanSection({ data }: { data: any[] }) {
  if (!data?.length) return null;
  return (
    <div className="space-y-2">
      {data.map((s: any, i: number) => (
        <div
          key={i}
          className="flex items-start gap-3 p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]"
        >
          <span className="flex items-center justify-center w-6 h-6 rounded-full bg-white/[0.06] text-[11px] font-bold shrink-0">
            {s.step}
          </span>
          <div className="flex-1">
            <p className="text-sm font-semibold">{s.title}</p>
            <p className="text-xs text-muted-foreground mt-0.5 leading-relaxed">
              {s.description}
            </p>
            {s.files_to_create?.length > 0 && (
              <div className="flex flex-wrap gap-1 mt-1.5">
                {s.files_to_create.map((f: string) => (
                  <code
                    key={f}
                    className="text-[10px] font-mono bg-white/[0.04] px-1.5 py-0.5 rounded text-muted-foreground/50"
                  >
                    {f}
                  </code>
                ))}
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

/* ─── Risks ──────────────────────────────────────────────────────────────── */

function RisksSection({ data }: { data: any[] }) {
  if (!data?.length)
    return (
      <p className="text-xs text-emerald-400">No significant risks detected.</p>
    );
  return (
    <div className="space-y-2">
      {data.map((r: any, i: number) => (
        <div
          key={i}
          className="flex items-start gap-3 p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]"
        >
          <SevBadge sev={r.severity} />
          <div>
            <p className="text-xs font-semibold">{r.title}</p>
            <p className="text-xs text-muted-foreground mt-0.5">{r.detail}</p>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ─── Gaps ───────────────────────────────────────────────────────────────── */

function GapsSection({ data }: { data: any[] }) {
  if (!data?.length)
    return <p className="text-xs text-emerald-400">No gaps detected.</p>;
  return (
    <div className="space-y-2">
      {data.map((g: any, i: number) => (
        <div
          key={i}
          className="flex items-start gap-3 p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]"
        >
          <SevBadge sev={g.severity} />
          <div>
            <div className="flex items-center gap-2">
              <p className="text-xs font-semibold">{g.title}</p>
              <Tag>{g.category}</Tag>
            </div>
            <p className="text-xs text-muted-foreground mt-0.5">
              {g.recommendation}
            </p>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ─── Rebuild Prompt ─────────────────────────────────────────────────────── */

type PromptKey =
  | "base_prompt"
  | "cursor_prompt"
  | "kiro_prompt"
  | "claude_prompt"
  | "openai_prompt";
const PROMPT_TABS: { key: PromptKey; label: string }[] = [
  { key: "cursor_prompt", label: "Cursor" },
  { key: "kiro_prompt", label: "Kiro" },
  { key: "claude_prompt", label: "Claude" },
  { key: "openai_prompt", label: "OpenAI" },
  { key: "base_prompt", label: "Base" },
];

function RebuildPromptSection({ data }: { data: any }) {
  const [tab, setTab] = useState<PromptKey>("cursor_prompt");
  const content: string = data?.[tab] || data?.base_prompt || "";
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-1 flex-wrap">
        {PROMPT_TABS.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`text-[11px] font-medium px-2.5 py-1.5 rounded-md transition-colors ${tab === key ? "bg-foreground text-background" : "bg-white/[0.05] text-muted-foreground hover:text-foreground"}`}
          >
            {label}
          </button>
        ))}
        <div className="flex gap-1.5 ml-auto">
          <CopyBtn text={content} label="Copy" />
          <button
            onClick={() => {
              const blob = new Blob([content], { type: "text/plain" });
              const a = Object.assign(document.createElement("a"), {
                href: URL.createObjectURL(blob),
                download: `rebuild-${tab}.txt`,
              });
              a.click();
              URL.revokeObjectURL(a.href);
            }}
            className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors"
          >
            <Download size={11} /> .txt
          </button>
        </div>
      </div>
      <p className="text-[11px] text-muted-foreground/40">
        {data?.prompt_length?.toLocaleString() || content.length} chars
      </p>
      <pre className="text-[11px] font-mono text-muted-foreground bg-white/[0.02] rounded-lg p-4 border border-white/[0.05] overflow-auto max-h-96 whitespace-pre-wrap">
        {content}
      </pre>
    </div>
  );
}

/* ─── Main Export ─────────────────────────────────────────────────────────── */

export function BlueprintClient({ repoId }: Props) {
  const [blueprint, setBlueprint] = useState<BlueprintResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [fetching, setFetching] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [loadingTime, setLoadingTime] = useState(0);

  React.useEffect(() => {
    let interval: NodeJS.Timeout;
    if (loading) {
      setLoadingTime(0);
      interval = setInterval(() => setLoadingTime((t) => t + 1), 1000);
    }
    return () => clearInterval(interval);
  }, [loading]);

  React.useEffect(() => {
    setFetching(true);
    setError(null);
    getBlueprint(repoId)
      .then((b) => {
        setBlueprint(b ? (b as any) : null);
      })
      .catch(() => {
        setError("Could not load saved blueprint.");
      })
      .finally(() => setFetching(false));
  }, [repoId]);

  const handleGenerate = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setBlueprint((await generateBlueprint(repoId)) as any);
    } catch (e: any) {
      setError(e.message || "Generation failed.");
    } finally {
      setLoading(false);
    }
  }, [repoId]);

  const downloadJSON = useCallback(() => {
    if (!blueprint) return;
    const blob = new Blob([JSON.stringify(blueprint, null, 2)], {
      type: "application/json",
    });
    const a = Object.assign(document.createElement("a"), {
      href: URL.createObjectURL(blob),
      download: `blueprint-${repoId}.json`,
    });
    a.click();
    URL.revokeObjectURL(a.href);
  }, [blueprint, repoId]);

  const downloadMD = useCallback(() => {
    if (!blueprint) return;
    const b = blueprint as any;
    const ro = b.repository_overview || {};
    const arch = b.architecture_analysis || {};
    const ts = b.technology_stack || {};
    const lines = [
      `# Blueprint: ${ro.type || "Repository"}`,
      `\n> Generated ${new Date(b.generated_at).toLocaleString()} | Confidence: ${b.confidence_report?.overall || 0}%`,
      `\n## Repository Overview\n${ro.description}`,
      `\n**Type:** ${ro.type} (${ro.type_confidence}%)`,
      `\n## Architecture\n${arch.primary_pattern} — ${arch.description}`,
      `\n## Tech Stack`,
      ...Object.entries(ts)
        .filter(
          ([k]) =>
            ![
              "backend",
              "frontend",
              "database",
              "ai",
              "infrastructure",
            ].includes(k)
        )
        .map(([k, v]) => {
          const items = (v as any[]).filter((i: any) => typeof i === "object");
          return items.length
            ? `\n**${k}:** ${items.map((i: any) => i.name).join(", ")}`
            : "";
        })
        .filter(Boolean),
      `\n## Business Domains`,
      ...(b.business_domains || []).map(
        (d: any) => `\n### ${d.name}\n${d.description}`
      ),
      `\n## Services`,
      ...(b.service_architecture || []).map(
        (s: any) => `- **${s.name}** (${s.domain}): ${s.purpose}`
      ),
      `\n## APIs (${b.api_architecture?.length || 0} endpoints)`,
      ...(b.api_architecture || []).map(
        (a: any) => `- ${a.method} ${a.path} — ${a.purpose}`
      ),
      `\n## Database`,
      b.database_architecture?.entity_diagram || "(no tables)",
      `\n## Rebuild Prompt\n\`\`\`\n${b.rebuild_prompts?.base_prompt || ""}\n\`\`\``,
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/markdown" });
    const a = Object.assign(document.createElement("a"), {
      href: URL.createObjectURL(blob),
      download: `blueprint-${repoId}.md`,
    });
    a.click();
    URL.revokeObjectURL(a.href);
  }, [blueprint, repoId]);

  const sq = search.toLowerCase();
  const show = useCallback(
    (terms: string[]) => !sq || terms.some((t) => t.toLowerCase().includes(sq)),
    [sq]
  );

  const b = blueprint as any;
  const meta = b?.metadata;

  if (fetching)
    return (
      <div className="max-w-4xl mx-auto space-y-4 animate-pulse">
        {[1, 2, 3, 4].map((i) => (
          <div
            key={i}
            className="h-24 rounded-xl bg-white/[0.03] border border-white/[0.05]"
          />
        ))}
      </div>
    );

  const isPartial = b?.generation_mode === "partial";
  const llmStatus = b?.llm_status;

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      {/* Header */}
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="flex items-center gap-3">
          <Map size={20} className="text-muted-foreground" />
          <div>
            <h1 className="text-lg font-semibold">
              Repository Reconstruction Blueprint
            </h1>
            <p className="text-xs text-muted-foreground">
              AI-powered software reverse engineering — rebuild-ready output
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {blueprint && (
            <>
              <button
                onClick={downloadMD}
                className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors"
              >
                <Download size={12} /> .md
              </button>
              <button
                onClick={downloadJSON}
                className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors"
              >
                <Download size={12} /> .json
              </button>
              <button
                onClick={handleGenerate}
                disabled={loading}
                className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors disabled:opacity-50"
              >
                <RefreshCw
                  size={12}
                  className={loading ? "animate-spin" : ""}
                />
                {loading ? "Rebuilding…" : "Regenerate"}
              </button>
            </>
          )}
          {!blueprint && (
            <button
              onClick={handleGenerate}
              disabled={loading}
              className="flex items-center gap-2 text-sm font-semibold px-4 py-2 rounded-lg bg-foreground text-background hover:bg-foreground/90 transition-colors disabled:opacity-50"
            >
              <Map size={14} />
              {loading ? "Generating…" : "Generate Blueprint"}
            </button>
          )}
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="flex items-start gap-3 p-4 rounded-xl border border-rose-500/20 bg-rose-500/5 text-rose-400">
          <AlertCircle size={16} className="shrink-0 mt-0.5" />
          <div>
            <p className="text-sm font-semibold">Generation failed</p>
            <p className="text-xs mt-0.5 text-rose-400/70">{error}</p>
          </div>
        </div>
      )}

      {/* Loading */}
      {loading && !blueprint && (
        <div className="flex flex-col items-center py-20 gap-4">
          <div className="relative">
            <Map size={40} className="text-muted-foreground/30" />
            <RefreshCw
              size={18}
              className="absolute -top-1 -right-1 text-muted-foreground animate-spin"
            />
          </div>
          <div className="text-center">
            <p className="text-sm font-semibold">Analyzing repository…</p>
            <p className="text-xs text-muted-foreground mt-1">
              Running 10-agent pipeline: classifier → tech stack → architecture
              → domains → services → workflows → DB → APIs → security → critic
            </p>
            {loadingTime > 15 && (
              <p className="text-[11px] text-amber-500/80 mt-3 animate-pulse">
                LLM synthesis is taking longer than expected... ({loadingTime}s)
              </p>
            )}
          </div>
        </div>
      )}

      {/* Empty */}
      {!blueprint && !loading && (
        <div className="flex flex-col items-center py-20 gap-4 rounded-xl border border-white/[0.05] bg-white/[0.01]">
          <Map size={40} className="text-muted-foreground/30" />
          <div className="text-center">
            <p className="text-sm font-semibold">No blueprint generated yet</p>
            <p className="text-xs text-muted-foreground mt-1">
              Generate a complete reconstruction blueprint — detailed enough to
              rebuild this system
            </p>
          </div>
        </div>
      )}

      {/* Blueprint */}
      {blueprint && (
        <>
          {/* Stale Banner (after reindex or schema upgrade) */}
          {b?.stale && (
            <div className="flex items-start justify-between gap-3 p-4 rounded-xl border border-amber-500/25 bg-amber-500/5 text-amber-300">
              <div className="flex items-start gap-2.5">
                <AlertCircle size={16} className="shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold">Blueprint is outdated</p>
                  <p className="text-xs mt-0.5 text-amber-300/80">
                    The repository was reindexed or updated since this blueprint
                    was saved. Regenerate to refresh evidence and commit
                    metadata.
                  </p>
                </div>
              </div>
              <button
                onClick={handleGenerate}
                disabled={loading}
                className="shrink-0 text-xs font-semibold px-3 py-1.5 rounded-md bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/30"
              >
                {loading ? "Rebuilding…" : "Regenerate"}
              </button>
            </div>
          )}
          {/* Partial State Warning */}
          {isPartial && (
            <div className="flex items-start gap-3 p-4 rounded-xl border border-amber-500/20 bg-amber-500/5 text-amber-400">
              <AlertCircle size={16} className="shrink-0 mt-0.5" />
              <div>
                <p className="text-sm font-semibold">
                  Partial Blueprint Generated
                </p>
                <p className="text-xs mt-0.5 text-amber-400/70">
                  {llmStatus?.status === "timeout"
                    ? `LLM synthesis timed out after ${llmStatus.duration_ms / 1000}s. The blueprint contains deterministic structural data, but AI narratives are missing. You can try regenerating later.`
                    : "LLM synthesis failed. Structural data was preserved, but AI narrative generation was skipped."}
                </p>
              </div>
            </div>
          )}

          {/* Meta bar */}
          <div className="flex flex-wrap gap-2 text-[11px] text-muted-foreground items-center">
            {meta && (
              <>
                <Tag>{meta.total_files} files</Tag>
                <Tag>{meta.apis_detected} APIs</Tag>
                <Tag>{meta.domains_detected} domains</Tag>
                <Tag>{meta.services_detected} services</Tag>
                <Tag>{meta.tables_detected} tables</Tag>
                <Tag>
                  {b.confidence_report?.overall ?? meta.overall_confidence ?? 0}
                  % confidence
                </Tag>
                <Tag>
                  {b.generation_mode === "llm_enhanced"
                    ? "AI-enhanced"
                    : "Deterministic"}
                </Tag>
              </>
            )}
            <span className="ml-auto text-muted-foreground/30">
              {new Date(b.generated_at).toLocaleString()}
            </span>
          </div>

          {/* Search */}
          <div className="relative">
            <Search
              size={13}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground/40"
            />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search sections…"
              className="w-full pl-8 pr-4 py-2 text-xs rounded-lg bg-white/[0.03] border border-white/[0.06] text-foreground placeholder:text-muted-foreground/40 focus:outline-none focus:border-white/[0.15]"
            />
          </div>

          {show(["confidence", "accuracy", "coverage"]) && (
            <Section
              title="Blueprint Confidence"
              icon={<Activity size={15} />}
              badge={`${b.confidence_report?.overall || 0}%`}
            >
              <ConfidenceSection data={b.confidence_report} />
            </Section>
          )}
          {show(["overview", "type", "repository", "what", "purpose"]) && (
            <Section
              title="1. Repository Overview"
              icon={<Box size={15} />}
              badge={b.repository_overview?.type}
            >
              <RepoOverviewSection data={b.repository_overview} />
            </Section>
          )}
          {show([
            "architecture",
            "pattern",
            "layered",
            "agent",
            "plugin",
            "event",
            "clean",
          ]) && (
            <Section
              title="2. Architecture Analysis"
              icon={<Layers size={15} />}
              badge={b.architecture_analysis?.primary_pattern}
            >
              <ArchAnalysisSection data={b.architecture_analysis} />
            </Section>
          )}
          {show([
            "tech",
            "stack",
            "framework",
            "language",
            "database",
            "backend",
            "frontend",
            "ai",
          ]) && (
            <Section title="3. Technology Stack" icon={<Cpu size={15} />}>
              <TechStackSection data={b.technology_stack || {}} />
            </Section>
          )}
          {show(["domain", "business", "capability", "area"]) && (
            <Section
              title="4. Business Domains"
              icon={<GitBranch size={15} />}
              badge={b.business_domains?.length}
            >
              <BusinessDomainsSection data={b.business_domains || []} />
            </Section>
          )}
          {show(["service", "manager", "handler", "controller", "engine"]) && (
            <Section
              title="5. Service Architecture"
              icon={<Zap size={15} />}
              badge={b.service_architecture?.length}
            >
              <ServiceArchSection data={b.service_architecture || []} />
            </Section>
          )}
          {show(["workflow", "flow", "trigger", "step", "process", "how"]) && (
            <Section
              title="6. Core Workflows"
              icon={<Workflow size={15} />}
              badge={b.core_workflows?.length}
            >
              <WorkflowsSection data={b.core_workflows || []} />
            </Section>
          )}
          {show([
            "api",
            "endpoint",
            "route",
            "http",
            "method",
            "post",
            "get",
          ]) && (
            <Section
              title="7. API Specification"
              icon={<Globe size={15} />}
              badge={b.api_architecture?.length}
            >
              <ApiSpecSection data={b.api_architecture || []} />
            </Section>
          )}
          {show([
            "database",
            "table",
            "column",
            "schema",
            "sql",
            "orm",
            "entity",
          ]) && (
            <Section
              title="8. Database Schema"
              icon={<Database size={15} />}
              badge={b.database_architecture?.total_tables}
            >
              <DatabaseSection data={b.database_architecture} />
            </Section>
          )}
          {show([
            "config",
            "env",
            "variable",
            "secret",
            "key",
            "environment",
          ]) && (
            <Section
              title="9. Configuration Map"
              icon={<Settings size={15} />}
              badge={b.environment_variables?.length}
              defaultOpen={false}
            >
              <ConfigSection data={b.environment_variables || []} />
            </Section>
          )}
          {show([
            "security",
            "auth",
            "jwt",
            "oauth",
            "cors",
            "rate",
            "protect",
          ]) && (
            <Section
              title="10. Security Considerations"
              icon={<Shield size={15} />}
              defaultOpen={false}
            >
              <SecuritySection data={b.security_considerations} />
            </Section>
          )}
          {show([
            "build",
            "plan",
            "step",
            "reconstruct",
            "implement",
            "create",
          ]) && (
            <Section
              title="11. Reconstruction Build Plan"
              icon={<Wrench size={15} />}
              badge={b.build_plan?.length}
            >
              <BuildPlanSection data={b.build_plan || []} />
            </Section>
          )}
          {show([
            "risk",
            "issue",
            "problem",
            "test",
            "coverage",
            "coupling",
          ]) && (
            <Section
              title="12. Repository Risks"
              icon={<AlertCircle size={15} />}
              badge={b.repository_risks?.length}
              defaultOpen={false}
            >
              <RisksSection data={b.repository_risks || []} />
            </Section>
          )}
          {show(["gap", "missing", "documentation", "monitoring", "ci"]) && (
            <Section
              title="13. Gap Analysis"
              icon={<Search size={15} />}
              badge={b.gap_analysis?.length}
              defaultOpen={false}
            >
              <GapsSection data={b.gap_analysis || []} />
            </Section>
          )}
          {show([
            "prompt",
            "rebuild",
            "cursor",
            "kiro",
            "claude",
            "ai",
            "reconstruct",
          ]) && (
            <Section
              title="14. AI Rebuild Prompts"
              icon={<Terminal size={15} />}
              defaultOpen={false}
              badge={`${(b.rebuild_prompts?.prompt_length || 0).toLocaleString()} chars`}
            >
              <RebuildPromptSection data={b.rebuild_prompts} />
            </Section>
          )}
          {show(["evidence", "critic", "validated", "rejected", "claims"]) && (
            <Section
              title="Evidence Report"
              icon={<FileCode size={15} />}
              defaultOpen={false}
              badge={`${b.evidence_report?.validated_claims || 0}v/${b.evidence_report?.rejected_claims || 0}r`}
            >
              <EvidenceSection data={b.evidence_report} />
            </Section>
          )}
        </>
      )}
    </div>
  );
}
