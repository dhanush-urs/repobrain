"use client";

import React, { useState, useCallback, useMemo } from "react";
import {
  Map, RefreshCw, Copy, Check, Download, ChevronDown, ChevronRight,
  Layers, Box, GitBranch, Workflow, Users, Wrench, Terminal, Cpu,
  AlertCircle, Shield, Search, FileCode, Database, Settings,
  BarChart3, Zap, Code, Network, Globe, Activity,
} from "lucide-react";
import { getBlueprint, generateBlueprint, type BlueprintResult } from "@/lib/api";

type Props = { repoId: string };

// ---------------------------------------------------------------------------
// Primitives
// ---------------------------------------------------------------------------
function Section({ title, icon, children, defaultOpen = true, badge }: {
  title: string; icon: React.ReactNode; children: React.ReactNode;
  defaultOpen?: boolean; badge?: string | number;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] overflow-hidden">
      <button onClick={() => setOpen(o => !o)}
        className="w-full flex items-center gap-3 px-5 py-4 text-left hover:bg-white/[0.02] transition-colors">
        <span className="text-muted-foreground">{icon}</span>
        <span className="font-semibold text-sm flex-1">{title}</span>
        {badge !== undefined && (
          <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-white/[0.06] text-muted-foreground mr-1">{badge}</span>
        )}
        {open ? <ChevronDown size={14} className="text-muted-foreground" /> : <ChevronRight size={14} className="text-muted-foreground" />}
      </button>
      {open && <div className="px-5 pb-5 pt-1">{children}</div>}
    </div>
  );
}

function CopyBtn({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button onClick={() => { navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 2000); }}
      className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors shrink-0">
      {copied ? <Check size={12} className="text-emerald-400" /> : <Copy size={12} />}
      {copied ? "Copied!" : label}
    </button>
  );
}

function Tag({ children, color }: { children: React.ReactNode; color?: string }) {
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium border border-white/[0.05] ${color || "bg-white/[0.06] text-muted-foreground"}`}>
      {children}
    </span>
  );
}

function SeverityBadge({ severity }: { severity: string }) {
  const colors: Record<string, string> = {
    high: "bg-rose-500/10 text-rose-400 border-rose-500/20",
    medium: "bg-amber-500/10 text-amber-400 border-amber-500/20",
    low: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
  };
  return <Tag color={colors[severity] || colors.low}>{severity}</Tag>;
}

function ConfBadge({ value, label }: { value: number; label: string }) {
  const color = value >= 80 ? "text-emerald-400" : value >= 55 ? "text-amber-400" : "text-rose-400";
  const bg = value >= 80 ? "bg-emerald-500/10" : value >= 55 ? "bg-amber-500/10" : "bg-rose-500/10";
  return (
    <div className={`flex items-center justify-between p-2.5 rounded-lg ${bg} border border-white/[0.05]`}>
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className={`text-sm font-bold ${color}`}>{value}%</span>
    </div>
  );
}

function MonoBlock({ children, maxH = "max-h-64" }: { children: string; maxH?: string }) {
  return (
    <pre className={`text-[11px] font-mono text-muted-foreground whitespace-pre-wrap leading-relaxed bg-white/[0.02] rounded-lg p-3.5 border border-white/[0.05] overflow-auto ${maxH}`}>
      {children}
    </pre>
  );
}

// ---------------------------------------------------------------------------
// Section Components
// ---------------------------------------------------------------------------

function OverviewSection({ data }: { data: any }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Tag>{data.project_type}</Tag>
        <Tag>{data.architecture_style}</Tag>
        <Tag>{data.primary_language}</Tag>
        {data.detection_confidence && <Tag>Confidence: {data.detection_confidence}</Tag>}
      </div>
      <p className="text-sm text-muted-foreground leading-relaxed">{data.description}</p>
      {data.repository_url && <p className="text-xs font-mono text-muted-foreground/40">{data.repository_url}</p>}
    </div>
  );
}

function TechStackSection({ data }: { data: Record<string, string[]> }) {
  const cats: Record<string, { label: string; color: string }> = {
    frontend:       { label: "Frontend",        color: "text-blue-400" },
    backend:        { label: "Backend",         color: "text-emerald-400" },
    database:       { label: "Database",        color: "text-amber-400" },
    ai:             { label: "AI / ML",         color: "text-purple-400" },
    infrastructure: { label: "Infrastructure",  color: "text-slate-400" },
  };
  return (
    <div className="space-y-3">
      {Object.entries(cats).map(([key, { label, color }]) => {
        const items = data[key];
        if (!items?.length) return null;
        return (
          <div key={key} className="flex items-start gap-3">
            <span className={`text-[11px] font-bold uppercase tracking-wider w-24 shrink-0 mt-0.5 ${color}`}>{label}</span>
            <div className="flex flex-wrap gap-1.5">{items.map(i => <Tag key={i}>{i}</Tag>)}</div>
          </div>
        );
      })}
    </div>
  );
}

function ArchitectureSection({ data }: { data: any }) {
  return (
    <div className="space-y-4">
      <Tag>{data.style}</Tag>
      <p className="text-sm text-muted-foreground leading-relaxed whitespace-pre-line">{data.explanation}</p>
      {data.layers?.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/60">Layers</p>
          {data.layers.map((l: any, i: number) => (
            <div key={i} className="flex items-start gap-3 p-2.5 rounded-lg bg-white/[0.02] border border-white/[0.04]">
              <span className="text-[11px] font-bold text-muted-foreground/40 w-5 shrink-0">{i + 1}</span>
              <div className="flex-1 min-w-0">
                <span className="text-xs font-semibold">{l.name}</span>
                <span className="text-xs text-muted-foreground ml-2">— {l.responsibility}</span>
              </div>
              <span className="text-[10px] text-muted-foreground/40 shrink-0">{l.file_count} files</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function ModulesSection({ data }: { data: any[] }) {
  return (
    <div className="space-y-3">
      {data.map((m, i) => (
        <div key={i} className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01] space-y-2">
          <div className="flex items-start justify-between gap-2">
            <div>
              <span className="text-sm font-semibold">{m.name}</span>
              <span className="text-[10px] font-mono text-muted-foreground/40 ml-2">{m.directory}</span>
            </div>
            <div className="flex gap-1.5 shrink-0 flex-wrap">
              <Tag>{m.file_count} files</Tag>
              {m.has_tests && <Tag color="bg-emerald-500/10 text-emerald-400 border-emerald-500/20">✓ tests</Tag>}
              {m.risk_level && m.risk_level !== "unknown" && <SeverityBadge severity={m.risk_level} />}
            </div>
          </div>
          <p className="text-xs text-muted-foreground">{m.purpose}</p>
          {m.responsibilities?.length > 0 && (
            <ul className="text-xs text-muted-foreground/70 space-y-0.5 pl-2">
              {m.responsibilities.map((r: string, ri: number) => <li key={ri}>• {r}</li>)}
            </ul>
          )}
          {m.key_files?.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {m.key_files.map((f: string) => (
                <span key={f} className="text-[10px] font-mono bg-white/[0.04] rounded px-1.5 py-0.5 text-muted-foreground/50">
                  {f.split("/").slice(-2).join("/")}
                </span>
              ))}
            </div>
          )}
          {m.languages?.length > 0 && <div className="flex gap-1">{m.languages.map((l: string) => <Tag key={l}>{l}</Tag>)}</div>}
        </div>
      ))}
    </div>
  );
}

function WorkflowsSection({ data }: { data: any[] }) {
  return (
    <div className="space-y-4">
      {data.map((wf, i) => (
        <div key={i} className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01] space-y-3">
          <h4 className="text-sm font-semibold">{wf.name}</h4>
          <div className="grid grid-cols-1 gap-2 text-xs">
            <div><p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground/50 mb-0.5">Trigger</p>
              <p className="text-muted-foreground">{wf.trigger}</p></div>
            <div><p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground/50 mb-0.5">Steps</p>
              <ol className="space-y-0.5">
                {wf.steps?.map((s: string, si: number) => (
                  <li key={si} className="flex gap-2 text-muted-foreground">
                    <span className="text-muted-foreground/30 font-bold w-4 shrink-0">{si+1}.</span>{s}
                  </li>
                ))}
              </ol>
            </div>
            {wf.failure_points?.length > 0 && (
              <div><p className="text-[10px] font-bold uppercase tracking-wide text-rose-500/60 mb-0.5">Failure Points</p>
                <div className="flex flex-wrap gap-1">{wf.failure_points.map((fp: string, fi: number) => (
                  <span key={fi} className="text-[10px] text-rose-400/70 bg-rose-500/5 px-1.5 py-0.5 rounded">{fp}</span>
                ))}</div>
              </div>
            )}
            <div><p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground/50 mb-0.5">Output</p>
              <p className="text-muted-foreground">{wf.output}</p></div>
          </div>
        </div>
      ))}
    </div>
  );
}

function ApiSpecSection({ data }: { data: any[] }) {
  const methodColor: Record<string, string> = {
    GET:"text-emerald-400", POST:"text-blue-400", PUT:"text-amber-400",
    PATCH:"text-orange-400", DELETE:"text-rose-400", WS:"text-purple-400",
  };
  return (
    <div className="space-y-2">
      {data.length === 0 && <p className="text-xs text-muted-foreground">No API routes detected. Ensure the repository is indexed.</p>}
      {data.map((api, i) => (
        <div key={i} className="flex items-start gap-3 p-2.5 rounded-lg bg-white/[0.01] border border-white/[0.04]">
          <span className={`text-[11px] font-bold w-14 shrink-0 ${methodColor[api.method] || "text-muted-foreground"}`}>{api.method}</span>
          <div className="flex-1 min-w-0">
            <code className="text-xs text-foreground font-mono">{api.path}</code>
            <div className="flex flex-wrap gap-1 mt-1">
              {api.handler && <Tag>{api.handler}</Tag>}
              {api.framework && <Tag>{api.framework}</Tag>}
              {api.request_model && <Tag color="bg-blue-500/10 text-blue-400 border-blue-500/20">req: {api.request_model}</Tag>}
              {api.response_model && <Tag color="bg-emerald-500/10 text-emerald-400 border-emerald-500/20">res: {api.response_model}</Tag>}
              {api.dependencies?.map((d: string) => <Tag key={d} color="bg-purple-500/10 text-purple-400 border-purple-500/20">dep: {d}</Tag>)}
            </div>
          </div>
          <span className="text-[10px] text-muted-foreground/30 font-mono shrink-0">{api.file?.split("/").slice(-1)[0]}</span>
        </div>
      ))}
    </div>
  );
}

function DataModelsSection({ data }: { data: any[] }) {
  return (
    <div className="space-y-3">
      {data.length === 0 && <p className="text-xs text-muted-foreground">No data models detected.</p>}
      {data.map((m, i) => (
        <div key={i} className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]">
          <div className="flex items-center gap-2 mb-2">
            <span className="text-sm font-semibold">{m.name}</span>
            <Tag>{m.type}</Tag>
            <span className="text-[10px] font-mono text-muted-foreground/30">{m.file?.split("/").slice(-1)[0]}</span>
          </div>
          {m.fields?.length > 0 && (
            <div className="space-y-0.5">
              {m.fields.map((f: any, fi: number) => (
                <div key={fi} className="flex items-center gap-2 text-xs">
                  <span className="font-mono text-foreground/80 w-32 shrink-0">{f.name}</span>
                  <span className="font-mono text-blue-400/70">{f.type}</span>
                  {!f.required && <span className="text-muted-foreground/40 text-[10px]">optional</span>}
                </div>
              ))}
            </div>
          )}
          {m.relations?.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              <span className="text-[10px] text-muted-foreground/40">→</span>
              {m.relations.map((r: string) => <Tag key={r} color="bg-amber-500/10 text-amber-400 border-amber-500/20">{r}</Tag>)}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function ConfigSection({ data }: { data: any[] }) {
  const catColors: Record<string, string> = {
    secret: "bg-rose-500/10 text-rose-400 border-rose-500/20",
    connection: "bg-blue-500/10 text-blue-400 border-blue-500/20",
    runtime: "bg-amber-500/10 text-amber-400 border-amber-500/20",
    config: "bg-slate-500/10 text-slate-400 border-slate-500/20",
  };
  return (
    <div className="space-y-2">
      {data.length === 0 && <p className="text-xs text-muted-foreground">No environment variables detected.</p>}
      {data.map((e, i) => (
        <div key={i} className="flex items-start gap-3 p-2.5 rounded-lg bg-white/[0.01] border border-white/[0.04]">
          <code className="text-xs font-mono text-foreground/80 flex-1">{e.name}</code>
          <div className="flex items-center gap-1.5 shrink-0">
            <Tag color={catColors[e.category] || catColors.config}>{e.category}</Tag>
            {e.required && <Tag color="bg-rose-500/10 text-rose-400 border-rose-500/20">required</Tag>}
          </div>
          {e.used_by?.length > 0 && (
            <span className="text-[10px] text-muted-foreground/30 font-mono shrink-0">{e.used_by.slice(0,2).join(", ")}</span>
          )}
        </div>
      ))}
    </div>
  );
}

function DependencySection({ data }: { data: any }) {
  const files: any[] = data?.file_dependencies || [];
  const external: any[] = data?.top_external_packages || [];
  return (
    <div className="space-y-4">
      {external.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/50 mb-2">Top External Packages</p>
          <div className="flex flex-wrap gap-1.5">
            {external.map((p: any) => <Tag key={p.package}>{p.package} ({p.usage_count})</Tag>)}
          </div>
        </div>
      )}
      <div>
        <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/50 mb-2">File Dependency Map (Top 10)</p>
        <div className="space-y-2">
          {files.slice(0,10).map((f: any, i: number) => (
            <div key={i} className="p-2.5 rounded-lg bg-white/[0.01] border border-white/[0.04] space-y-1">
              <code className="text-xs font-mono text-foreground/80">{f.file?.split("/").slice(-2).join("/")}</code>
              {f.imports?.length > 0 && (
                <div className="flex flex-wrap gap-1 pl-3">
                  <span className="text-[10px] text-muted-foreground/40">imports:</span>
                  {f.imports.map((im: string) => (
                    <span key={im} className="text-[10px] font-mono text-blue-400/60">{im.split("/").slice(-1)[0]}</span>
                  ))}
                </div>
              )}
              {f.imported_by?.length > 0 && (
                <div className="flex flex-wrap gap-1 pl-3">
                  <span className="text-[10px] text-muted-foreground/40">imported by:</span>
                  {f.imported_by.map((im: string) => (
                    <span key={im} className="text-[10px] font-mono text-emerald-400/60">{im.split("/").slice(-1)[0]}</span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function CallGraphSection({ data }: { data: any[] }) {
  if (!data?.length) return <p className="text-xs text-muted-foreground">No function call relationships detected. Requires function-level symbol data.</p>;
  return (
    <div className="space-y-2">
      {data.map((n, i) => (
        <div key={i} className="p-2.5 rounded-lg bg-white/[0.01] border border-white/[0.04]">
          <div className="flex items-center gap-2 mb-1">
            <code className="text-xs font-semibold text-foreground/80">{n.caller}()</code>
            <span className="text-[10px] font-mono text-muted-foreground/30">{n.caller_file?.split("/").slice(-1)[0]}</span>
          </div>
          <div className="flex flex-wrap gap-2 pl-4">
            {n.callees?.map((c: any, ci: number) => (
              <div key={ci} className="flex items-center gap-1">
                <span className="text-muted-foreground/30 text-[10px]">→</span>
                <code className="text-[11px] font-mono text-blue-400/70">{c.name}()</code>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function DatabaseSection({ data }: { data: any }) {
  const tables: any[] = data?.tables || [];
  return (
    <div className="space-y-3">
      {data?.db_type && <Tag>{data.db_type}</Tag>}
      {tables.length === 0 && <p className="text-xs text-muted-foreground mt-2">No database tables detected.</p>}
      {tables.map((t: any, i: number) => (
        <div key={i} className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]">
          <div className="flex items-center gap-2 mb-2">
            <span className="text-sm font-semibold font-mono">{t.name}</span>
            <span className="text-[10px] font-mono text-muted-foreground/30">{t.source?.split("/").slice(-1)[0]}</span>
          </div>
          {t.columns?.length > 0 && (
            <div className="space-y-0.5">
              {t.columns.map((c: any, ci: number) => (
                <div key={ci} className="flex items-center gap-2 text-xs">
                  <span className="font-mono text-foreground/70 w-24 shrink-0">{c.name}</span>
                  <span className="font-mono text-amber-400/70">{c.type}</span>
                  {c.nullable && <span className="text-muted-foreground/30 text-[10px]">nullable</span>}
                </div>
              ))}
            </div>
          )}
          {t.relations?.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              <span className="text-[10px] text-muted-foreground/40">FK:</span>
              {t.relations.map((r: string, ri: number) => <Tag key={ri} color="bg-amber-500/10 text-amber-400 border-amber-500/20">{r}</Tag>)}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function IntegrationSection({ data }: { data: any[] }) {
  if (!data?.length) return <p className="text-xs text-muted-foreground">No frontend-backend mappings detected.</p>;
  const methodColor: Record<string, string> = { GET:"text-emerald-400", POST:"text-blue-400", PUT:"text-amber-400", DELETE:"text-rose-400", WS:"text-purple-400" };
  return (
    <div className="space-y-3">
      {data.map((m: any, i: number) => (
        <div key={i} className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]">
          <div className="flex items-center gap-2 mb-2">
            <span className="text-sm font-semibold">{m.component}</span>
            <span className="text-[10px] font-mono text-muted-foreground/30">{m.file?.split("/").slice(-2).join("/")}</span>
          </div>
          <div className="space-y-1">
            {m.api_calls?.map((c: any, ci: number) => (
              <div key={ci} className="flex items-center gap-2 pl-2">
                <span className="text-muted-foreground/30">→</span>
                <span className={`text-[11px] font-bold ${methodColor[c.method] || "text-muted-foreground"}`}>{c.method}</span>
                <code className="text-[11px] font-mono text-muted-foreground/70">{c.url}</code>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function RisksSection({ data }: { data: any[] }) {
  if (!data?.length) return <p className="text-xs text-muted-foreground text-emerald-400">No risks detected.</p>;
  return (
    <div className="space-y-2">
      {data.map((r: any, i: number) => (
        <div key={i} className="flex items-start gap-3 p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]">
          <SeverityBadge severity={r.severity} />
          <div className="flex-1">
            <p className="text-xs font-semibold">{r.title}</p>
            <p className="text-xs text-muted-foreground mt-0.5">{r.detail}</p>
            {r.files?.length > 0 && (
              <div className="flex flex-wrap gap-1 mt-1">
                {r.files.map((f: string) => <code key={f} className="text-[10px] font-mono text-muted-foreground/40">{f.split("/").slice(-1)[0]}</code>)}
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

function GapsSection({ data }: { data: any[] }) {
  if (!data?.length) return <p className="text-xs text-emerald-400">No gaps detected.</p>;
  return (
    <div className="space-y-2">
      {data.map((g: any, i: number) => (
        <div key={i} className="flex items-start gap-3 p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]">
          <SeverityBadge severity={g.severity} />
          <div className="flex-1">
            <div className="flex items-center gap-2">
              <p className="text-xs font-semibold">{g.title}</p>
              <Tag>{g.category}</Tag>
            </div>
            <p className="text-xs text-muted-foreground mt-0.5">{g.recommendation}</p>
          </div>
        </div>
      ))}
    </div>
  );
}

function ConfidenceSection({ data }: { data: any }) {
  if (!data) return null;
  const metrics = [
    { key: "architecture", label: "Architecture" },
    { key: "api",          label: "API Contracts" },
    { key: "schema",       label: "Data Schemas" },
    { key: "workflow",     label: "Workflows" },
    { key: "database",     label: "Database" },
  ];
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between p-4 rounded-xl bg-white/[0.03] border border-white/[0.07]">
        <div>
          <p className="text-xs text-muted-foreground">Overall Confidence</p>
          <p className="text-3xl font-bold mt-0.5">{data.overall}%</p>
          <p className="text-xs text-muted-foreground/60 mt-1 capitalize">{data.overall_label} confidence</p>
        </div>
        <div className="text-right">
          <p className="text-xs text-muted-foreground">Content Coverage</p>
          <p className="text-xl font-semibold mt-0.5">{data.content_coverage}%</p>
        </div>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {metrics.map(({ key, label }) => (
          <ConfBadge key={key} value={data[key] || 0} label={label} />
        ))}
      </div>
      {data.note && <p className="text-[11px] text-muted-foreground/50">{data.note}</p>}
    </div>
  );
}

function BuildPlanSection({ data }: { data: any[] }) {
  return (
    <div className="space-y-2">
      {data?.map((s: any, i: number) => (
        <div key={i} className="flex items-start gap-3 p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]">
          <span className="flex items-center justify-center w-6 h-6 rounded-full bg-white/[0.06] text-[11px] font-bold shrink-0">{s.step}</span>
          <div className="flex-1">
            <p className="text-sm font-semibold">{s.title}</p>
            <p className="text-xs text-muted-foreground mt-0.5 leading-relaxed">{s.description}</p>
            {s.files_to_create?.length > 0 && (
              <div className="flex flex-wrap gap-1 mt-1.5">
                {s.files_to_create.map((f: string) => (
                  <code key={f} className="text-[10px] font-mono bg-white/[0.04] px-1.5 py-0.5 rounded text-muted-foreground/50">{f}</code>
                ))}
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

function OnboardingSection({ data }: { data: any }) {
  return (
    <div className="space-y-4">
      {data.notes && <p className="text-sm text-muted-foreground leading-relaxed">{data.notes}</p>}
      {data.recommended_reading_order?.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/50 mb-2">Reading Order</p>
          <ol className="space-y-1">
            {data.recommended_reading_order.map((f: string, i: number) => (
              <li key={i} className="flex items-start gap-2 text-xs text-muted-foreground">
                <span className="text-muted-foreground/30 font-bold w-5 shrink-0">{i+1}.</span>
                <span className="font-mono">{f}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
      {data.recommended_modules?.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/50 mb-1.5">Start With These Modules</p>
          <div className="flex flex-wrap gap-1.5">{data.recommended_modules.map((m: string) => <Tag key={m}>{m}</Tag>)}</div>
        </div>
      )}
      {data.high_attention_files?.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-amber-500/60 mb-1.5">High-Risk Files</p>
          {data.high_attention_files.map((f: string, i: number) => (
            <div key={i} className="text-xs font-mono text-amber-400/70 bg-amber-400/5 px-2 py-1 rounded mb-1">{f}</div>
          ))}
        </div>
      )}
    </div>
  );
}

function SystemComponentsSection({ data }: { data: any }) {
  const cats = [
    { key: "services", label: "Services" },
    { key: "apis", label: "APIs" },
    { key: "databases", label: "Databases" },
    { key: "storage", label: "Storage" },
    { key: "background_jobs", label: "Background Jobs" },
  ];
  return (
    <div className="space-y-4">
      {cats.map(({ key, label }) => {
        const items: any[] = data?.[key];
        if (!items?.length) return null;
        return (
          <div key={key}>
            <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/50 mb-1.5">{label}</p>
            <div className="space-y-1">
              {items.map((item: any, i: number) => (
                <div key={i} className="flex items-start gap-2 text-xs p-2 rounded-md bg-white/[0.02]">
                  <span className="font-semibold">{item.name}</span>
                  {(item.purpose || item.path || item.type) && (
                    <span className="text-muted-foreground">— {item.purpose || item.path || item.type}</span>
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

type PromptKey = "base_prompt" | "cursor_prompt" | "kiro_prompt" | "claude_prompt" | "openai_prompt";
const PROMPT_TABS: { key: PromptKey; label: string }[] = [
  { key: "cursor_prompt", label: "Cursor" },
  { key: "kiro_prompt", label: "Kiro" },
  { key: "claude_prompt", label: "Claude" },
  { key: "openai_prompt", label: "OpenAI" },
  { key: "base_prompt", label: "Base" },
];

function RebuildPromptSection({ data }: { data: any }) {
  const [tab, setTab] = useState<PromptKey>("cursor_prompt");
  const content = data?.[tab] || "";
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-1 flex-wrap">
        {PROMPT_TABS.map(({ key, label }) => (
          <button key={key} onClick={() => setTab(key)}
            className={`text-[11px] font-medium px-2.5 py-1.5 rounded-md transition-colors ${tab === key ? "bg-foreground text-background" : "bg-white/[0.05] text-muted-foreground hover:text-foreground"}`}>
            {label}
          </button>
        ))}
        <div className="flex gap-1.5 ml-auto">
          <CopyBtn text={content} label="Copy Prompt" />
          <button onClick={() => {
            const blob = new Blob([content], { type: "text/plain" });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url; a.download = `rebuild-prompt-${tab}.txt`; a.click();
            URL.revokeObjectURL(url);
          }} className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors">
            <Download size={11} /> Download
          </button>
        </div>
      </div>
      <div className="flex items-center gap-2 text-[11px] text-muted-foreground/50">
        <span>{data?.prompt_length?.toLocaleString() || 0} characters</span>
      </div>
      <MonoBlock maxH="max-h-96">{content}</MonoBlock>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main export
// ---------------------------------------------------------------------------

export function BlueprintClient({ repoId }: Props) {
  const [blueprint, setBlueprint] = useState<BlueprintResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [fetching, setFetching] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  React.useEffect(() => {
    getBlueprint(repoId).then(b => { if (b) setBlueprint(b); }).catch(() => {}).finally(() => setFetching(false));
  }, [repoId]);

  const handleGenerate = useCallback(async () => {
    setLoading(true); setError(null);
    try { setBlueprint(await generateBlueprint(repoId)); }
    catch (e: any) { setError(e.message || "Generation failed."); }
    finally { setLoading(false); }
  }, [repoId]);

  const downloadJSON = useCallback(() => {
    if (!blueprint) return;
    const blob = new Blob([JSON.stringify(blueprint, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `blueprint-${repoId}.json`; a.click();
    URL.revokeObjectURL(url);
  }, [blueprint, repoId]);

  const downloadMarkdown = useCallback(() => {
    if (!blueprint) return;
    const b = blueprint as any;
    const lines = [
      `# Repository Blueprint: ${b.project_overview?.project_type || "Project"}`,
      `\nGenerated: ${new Date(b.generated_at).toLocaleString()}`,
      `Mode: ${b.generation_mode} | Confidence: ${b.metadata?.overall_confidence}%`,
      `\n## Project Overview\n${b.project_overview?.description}`,
      `\n## Technology Stack\n${Object.entries(b.technology_stack || {}).map(([k,v]) => `**${k}:** ${(v as string[]).join(", ")}`).join("\n")}`,
      `\n## Architecture\n${b.architecture_overview?.explanation}`,
      `\n## API Endpoints (${b.api_specification?.length || 0})\n${(b.api_specification || []).map((a:any) => `- ${a.method} ${a.path} → ${a.handler}`).join("\n")}`,
      `\n## Data Models\n${(b.data_models || []).map((m:any) => `### ${m.name} (${m.type})\n${m.fields?.map((f:any) => `- ${f.name}: ${f.type}`).join("\n")}`).join("\n\n")}`,
      `\n## Database Schema\n${(b.database_schema?.tables || []).map((t:any) => `### ${t.name}\n${t.columns?.map((c:any) => `- ${c.name}: ${c.type}`).join("\n")}`).join("\n\n")}`,
      `\n## Risks\n${(b.repository_risks || []).map((r:any) => `- [${r.severity}] ${r.title}: ${r.detail}`).join("\n")}`,
      `\n## Build Plan\n${(b.build_plan || []).map((s:any) => `### Step ${s.step}: ${s.title}\n${s.description}`).join("\n\n")}`,
      `\n## AI Rebuild Prompt\n\`\`\`\n${b.rebuild_prompts?.base_prompt || b.coding_prompt || ""}\n\`\`\``,
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `blueprint-${repoId}.md`; a.click();
    URL.revokeObjectURL(url);
  }, [blueprint, repoId]);

  const meta = (blueprint as any)?.metadata;

  // Search filter for section visibility
  const sq = search.toLowerCase();
  const show = useCallback((terms: string[]) =>
    !sq || terms.some(t => t.toLowerCase().includes(sq)), [sq]);

  if (fetching) {
    return (
      <div className="max-w-4xl mx-auto space-y-4 animate-pulse">
        {[1,2,3,4].map(i => <div key={i} className="h-24 rounded-xl bg-white/[0.03] border border-white/[0.05]" />)}
      </div>
    );
  }

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <Map size={20} className="text-muted-foreground" />
          <div>
            <h1 className="text-lg font-semibold">Repository Reconstruction Blueprint</h1>
            <p className="text-xs text-muted-foreground">Detailed enough for an AI agent to rebuild 80–90% of this codebase</p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0 flex-wrap justify-end">
          {blueprint && (
            <>
              <CopyBtn text={JSON.stringify(blueprint, null, 2)} label="Copy JSON" />
              <button onClick={downloadMarkdown}
                className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors">
                <Download size={12} /> .md
              </button>
              <button onClick={downloadJSON}
                className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors">
                <Download size={12} /> .json
              </button>
              <button onClick={handleGenerate} disabled={loading}
                className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors disabled:opacity-50">
                <RefreshCw size={12} className={loading ? "animate-spin" : ""} />
                {loading ? "Rebuilding..." : "Regenerate"}
              </button>
            </>
          )}
          {!blueprint && (
            <button onClick={handleGenerate} disabled={loading}
              className="flex items-center gap-2 text-sm font-semibold px-4 py-2 rounded-lg bg-foreground text-background hover:bg-foreground/90 transition-colors disabled:opacity-50">
              <Map size={14} />{loading ? "Generating Blueprint..." : "Generate Blueprint"}
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-3 p-4 rounded-xl border border-rose-500/20 bg-rose-500/5 text-sm text-rose-400">
          <AlertCircle size={16} className="shrink-0 mt-0.5" />
          <div><p className="font-semibold">Generation failed</p><p className="text-xs mt-0.5 text-rose-400/70">{error}</p></div>
        </div>
      )}

      {loading && !blueprint && (
        <div className="flex flex-col items-center justify-center py-20 gap-4">
          <div className="relative">
            <Map size={40} className="text-muted-foreground/30" />
            <RefreshCw size={18} className="absolute -top-1 -right-1 text-muted-foreground animate-spin" />
          </div>
          <div className="text-center space-y-1">
            <p className="text-sm font-semibold">Analyzing repository...</p>
            <p className="text-xs text-muted-foreground">Extracting APIs, schemas, dependencies, risks, and architecture</p>
          </div>
        </div>
      )}

      {!blueprint && !loading && (
        <div className="flex flex-col items-center justify-center py-20 gap-4 rounded-xl border border-white/[0.05] bg-white/[0.01]">
          <Map size={40} className="text-muted-foreground/30" />
          <div className="text-center">
            <p className="text-sm font-semibold">No blueprint generated yet</p>
            <p className="text-xs text-muted-foreground mt-1">Generate a full architecture reconstruction blueprint for this repository</p>
          </div>
        </div>
      )}

      {blueprint && (
        <>
          {/* Meta bar */}
          <div className="flex flex-wrap gap-2 text-[11px] text-muted-foreground items-center">
            {meta && <>
              <Tag>{meta.total_files} files</Tag>
              <Tag>{meta.total_edges} edges</Tag>
              <Tag>{meta.apis_detected} APIs</Tag>
              <Tag>{meta.models_detected} models</Tag>
              <Tag>{meta.tables_detected} tables</Tag>
              <Tag>{meta.overall_confidence}% confidence</Tag>
              <Tag>{(blueprint as any).generation_mode === "llm_enhanced" ? "AI-enhanced" : "Deterministic"}</Tag>
            </>}
            <span className="ml-auto text-muted-foreground/30">
              {new Date((blueprint as any).generated_at).toLocaleString()}
            </span>
          </div>

          {/* Search */}
          <div className="relative">
            <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground/40" />
            <input value={search} onChange={e => setSearch(e.target.value)}
              placeholder="Search sections..."
              className="w-full pl-8 pr-4 py-2 text-xs rounded-lg bg-white/[0.03] border border-white/[0.06] text-foreground placeholder:text-muted-foreground/40 focus:outline-none focus:border-white/[0.15]" />
          </div>

          {/* Confidence — always visible */}
          {show(["confidence","accuracy","coverage","reliable"]) && (
            <Section title="Blueprint Confidence" icon={<Activity size={15} />} badge={`${(blueprint as any).confidence_report?.overall || 0}%`}>
              <ConfidenceSection data={(blueprint as any).confidence_report} />
            </Section>
          )}

          {show(["overview","project","type","description"]) && (
            <Section title="1. Project Overview" icon={<Box size={15} />}>
              <OverviewSection data={(blueprint as any).project_overview} />
            </Section>
          )}
          {show(["tech","stack","framework","language","database","frontend","backend"]) && (
            <Section title="2. Technology Stack" icon={<Cpu size={15} />}>
              <TechStackSection data={(blueprint as any).technology_stack} />
            </Section>
          )}
          {show(["architecture","layer","structure","pattern","monolith","microservice"]) && (
            <Section title="3. Architecture Overview" icon={<Layers size={15} />}>
              <ArchitectureSection data={(blueprint as any).architecture_overview} />
            </Section>
          )}
          {show(["module","component","directory","folder","purpose"]) && (
            <Section title="4. Major Modules" icon={<Box size={15} />} badge={(blueprint as any).major_modules?.length}>
              <ModulesSection data={(blueprint as any).major_modules || []} />
            </Section>
          )}
          {show(["workflow","flow","trigger","step","process"]) && (
            <Section title="5. Core Workflows" icon={<Workflow size={15} />} badge={(blueprint as any).core_workflows?.length}>
              <WorkflowsSection data={(blueprint as any).core_workflows || []} />
            </Section>
          )}
          {show(["system","service","component","api","job","storage","queue"]) && (
            <Section title="6. System Components" icon={<GitBranch size={15} />} defaultOpen={false}>
              <SystemComponentsSection data={(blueprint as any).system_components} />
            </Section>
          )}
          {show(["onboard","developer","read","guide","start"]) && (
            <Section title="7. Developer Onboarding" icon={<Users size={15} />}>
              <OnboardingSection data={(blueprint as any).onboarding_guide} />
            </Section>
          )}
          {show(["api","endpoint","route","http","method","post","get","handler"]) && (
            <Section title="8. API Specification" icon={<Globe size={15} />} badge={(blueprint as any).api_specification?.length}>
              <ApiSpecSection data={(blueprint as any).api_specification || []} />
            </Section>
          )}
          {show(["model","schema","class","pydantic","prisma","interface","type","field"]) && (
            <Section title="9. Data Models" icon={<Code size={15} />} badge={(blueprint as any).data_models?.length}>
              <DataModelsSection data={(blueprint as any).data_models || []} />
            </Section>
          )}
          {show(["config","env","variable","secret","key","environment"]) && (
            <Section title="10. Configuration Map" icon={<Settings size={15} />} badge={(blueprint as any).configuration_map?.length}>
              <ConfigSection data={(blueprint as any).configuration_map || []} />
            </Section>
          )}
          {show(["dependency","import","package","module","dep"]) && (
            <Section title="11. Dependency Graph" icon={<Network size={15} />} defaultOpen={false}>
              <DependencySection data={(blueprint as any).dependency_graph} />
            </Section>
          )}
          {show(["function","call","graph","caller","callee"]) && (
            <Section title="12. Function Call Graph" icon={<Zap size={15} />} defaultOpen={false} badge={(blueprint as any).function_call_graph?.length}>
              <CallGraphSection data={(blueprint as any).function_call_graph || []} />
            </Section>
          )}
          {show(["database","table","column","schema","sql","postgres","mysql"]) && (
            <Section title="13. Database Schema" icon={<Database size={15} />} badge={(blueprint as any).database_schema?.total_tables}>
              <DatabaseSection data={(blueprint as any).database_schema} />
            </Section>
          )}
          {show(["frontend","backend","mapping","fetch","axios","api call"]) && (
            <Section title="14. Frontend–Backend Map" icon={<FileCode size={15} />} defaultOpen={false} badge={(blueprint as any).frontend_backend_map?.length}>
              <IntegrationSection data={(blueprint as any).frontend_backend_map || []} />
            </Section>
          )}
          {show(["build","plan","step","reconstruct","implement"]) && (
            <Section title="15. Reconstruction Build Plan" icon={<Wrench size={15} />} badge={(blueprint as any).build_plan?.length}>
              <BuildPlanSection data={(blueprint as any).build_plan || []} />
            </Section>
          )}
          {show(["risk","issue","problem","test","coverage","circular","coupling"]) && (
            <Section title="16. Repository Risks" icon={<Shield size={15} />} badge={(blueprint as any).repository_risks?.length}>
              <RisksSection data={(blueprint as any).repository_risks || []} />
            </Section>
          )}
          {show(["gap","missing","documentation","validation","monitoring"]) && (
            <Section title="17. Gap Analysis" icon={<AlertCircle size={15} />} badge={(blueprint as any).gap_analysis?.length}>
              <GapsSection data={(blueprint as any).gap_analysis || []} />
            </Section>
          )}
          {show(["prompt","rebuild","cursor","kiro","claude","ai","reconstruct"]) && (
            <Section title="18. AI Rebuild Prompts" icon={<Terminal size={15} />} defaultOpen={false}
              badge={`${(blueprint as any).rebuild_prompts?.prompt_length?.toLocaleString() || 0} chars`}>
              <RebuildPromptSection data={(blueprint as any).rebuild_prompts} />
            </Section>
          )}
        </>
      )}
    </div>
  );
}
