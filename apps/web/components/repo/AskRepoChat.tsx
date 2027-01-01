"use client";

import React, { useState, useRef, useEffect, useCallback } from "react";
import {
  SendHorizontal,
  Bot,
  User,
  Loader2,
  Brain,
  Database,
  GitBranch,
  Layers,
  Shield,
  Workflow,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Copy,
  Check,
  AlertCircle,
  HelpCircle,
  CheckCircle2,
} from "lucide-react";
import { askRepo } from "@/lib/api";
import type { AskRepoResponse } from "@/lib/types";

// ─── Types ──────────────────────────────────────────────────────────────────

type ResponseState =
  | "SUCCESS"
  | "UNKNOWN"
  | "INSUFFICIENT_EVIDENCE"
  | "INDEXING"
  | "BACKEND_ERROR"
  | "RETRIEVAL_ERROR"
  | "LLM_ERROR";

type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  claims?: Array<{
    text: string;
    state?: string;
    verified: boolean;
    confidence: number;
    evidence: Array<{
      file: string;
      start_line?: number;
      end_line?: number;
      type?: string;
      excerpt?: string;
    }>;
  }>;
  endpoint_inventory?: {
    backend_routes?: Array<{
      method: string;
      effective_path: string;
      framework?: string;
      handler?: string;
      file_path: string;
      start_line: number;
      verification_status?: string;
    }>;
    frontend_proxy_routes?: Array<{
      method: string;
      effective_path: string;
      framework?: string;
      proxy_target?: string | null;
      file_path: string;
      start_line: number;
      verification_status?: string;
    }>;
    frontend_api_routes?: Array<{
      method: string;
      effective_path: string;
      framework?: string;
      file_path: string;
      start_line: number;
    }>;
    counts?: {
      total_declarations: number;
      backend_routes: number;
      frontend_proxy_routes: number;
      frontend_api_routes: number;
      distinct_logical_operations: number;
    };
  } | null;
  symbol_definitions?: Array<{
    qualified_name: string;
    name: string;
    symbol_type: string;
    file: string;
    start_line: number;
    end_line: number;
    is_overload?: boolean;
    is_generated_copy?: boolean;
    inherited_from?: string | null;
    href?: string;
  }>;
  ambiguous_symbol?: boolean;
  mode?: string;
  confidence_label?: string | null;
  response_state?: ResponseState;
  citations?: Array<{
    file?: string | null;
    path?: string | null;
    file_path?: string | null;
    snippet?: string | null;
    score?: number | null;
  }>;
  sources?: Array<{ path: string; score: number }>;
  brain_used?: boolean;
  brain_context_types?: string[];
  debug?: any;
  /** "llm" | "deterministic_fallback" — distinguishes real generation from fallback */
  generation_source?: string | null;
  /** e.g. "ollama", "gemini", "nvidia" */
  llm_provider?: string | null;
  /** model name shown in the UI badge */
  llm_model?: string | null;
};

type Props = {
  repoId: string;
};

// ─── Mode → icon mapping ─────────────────────────────────────────────────────

const MODE_META: Record<
  string,
  { label: string; icon: React.ReactNode; color: string }
> = {
  hybrid: {
    label: "Graph + RAG",
    icon: <Brain size={10} />,
    color: "text-info",
  },
  graph: {
    label: "Graph Retrieval",
    icon: <GitBranch size={10} />,
    color: "text-violet-400",
  },
  rag: {
    label: "Semantic Search",
    icon: <Layers size={10} />,
    color: "text-amber-400",
  },
  api: {
    label: "API Analysis",
    icon: <Workflow size={10} />,
    color: "text-blue-400",
  },
  flow: {
    label: "Flow Tracing",
    icon: <Workflow size={10} />,
    color: "text-orange-400",
  },
  dependency: {
    label: "Dependency Map",
    icon: <GitBranch size={10} />,
    color: "text-cyan-400",
  },
  database: {
    label: "DB Analysis",
    icon: <Database size={10} />,
    color: "text-green-400",
  },
  security: {
    label: "Security Scan",
    icon: <Shield size={10} />,
    color: "text-red-400",
  },
  grounded: {
    label: "Grounded RAG",
    icon: <Brain size={10} />,
    color: "text-info",
  },
  general: { label: "General", icon: <Bot size={10} />, color: "text-muted" },
  not_found: {
    label: "Not found",
    icon: <Bot size={10} />,
    color: "text-muted",
  },
  error: {
    label: "System Error",
    icon: <AlertCircle size={10} />,
    color: "text-critical",
  },
};

const CONFIDENCE_META: Record<string, { cls: string; label: string }> = {
  high: {
    cls: "bg-success/10 text-success border-success/20",
    label: "High confidence",
  },
  medium: {
    cls: "bg-warning/10 text-warning border-warning/20",
    label: "Medium confidence",
  },
  low: {
    cls: "bg-white/[0.04] text-muted border-border/20",
    label: "Low confidence",
  },
  none: {
    cls: "bg-white/[0.04] text-muted border-border/20",
    label: "Unverified",
  },
  unknown: {
    cls: "bg-white/[0.04] text-muted border-border/20",
    label: "Unknown",
  },
};

const RESPONSE_STATE_META: Record<
  ResponseState,
  { label: string; description: string; icon: React.ReactNode; color: string }
> = {
  SUCCESS: {
    label: "Success",
    description: "Answer generated from repository evidence",
    icon: <CheckCircle2 size={10} />,
    color: "text-success",
  },
  UNKNOWN: {
    label: "Unknown",
    description: "No sufficient evidence found in repository",
    icon: <HelpCircle size={10} />,
    color: "text-muted",
  },
  INSUFFICIENT_EVIDENCE: {
    label: "Insufficient Evidence",
    description: "Evidence found but not enough to answer confidently",
    icon: <AlertCircle size={10} />,
    color: "text-warning",
  },
  INDEXING: {
    label: "Indexing",
    description: "Repository is still being indexed",
    icon: <Loader2 size={10} className="animate-spin" />,
    color: "text-info",
  },
  BACKEND_ERROR: {
    label: "Backend Error",
    description: "Server error while processing request",
    icon: <AlertCircle size={10} />,
    color: "text-critical",
  },
  RETRIEVAL_ERROR: {
    label: "Retrieval Error",
    description: "Failed to retrieve relevant information",
    icon: <AlertCircle size={10} />,
    color: "text-critical",
  },
  LLM_ERROR: {
    label: "LLM Error",
    description: "AI model failed to generate response",
    icon: <AlertCircle size={10} />,
    color: "text-critical",
  },
};

// ─── Suggestion chips ─────────────────────────────────────────────────────────

const SUGGESTIONS = [
  "What does this repository do?",
  "How does authentication work?",
  "Which database is used?",
  "Show all API endpoints",
  "What happens when a user makes a request?",
  "Which files have the highest coupling?",
  "How is this architecturally designed?",
  "What are the main services?",
];

// ─── Inline copy button ───────────────────────────────────────────────────────

function InlineCopy({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      onClick={() => {
        navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 1800);
      }}
      className="inline-flex items-center gap-1 text-[9px] text-muted hover:text-foreground transition-colors"
    >
      {copied ? (
        <>
          <Check size={9} className="text-success" />
          Copied
        </>
      ) : (
        <>
          <Copy size={9} />
          Copy
        </>
      )}
    </button>
  );
}

// ─── Evidence panel ───────────────────────────────────────────────────────────

function EvidencePanel({
  msg,
  repoId,
  onRetry,
}: {
  msg: Message;
  repoId: string;
  onRetry?: () => void;
}) {
  const [open, setOpen] = useState(false);

  // For error states, don't show normal evidence panel
  const responseState = msg.response_state;
  const isErrorState =
    responseState &&
    ["BACKEND_ERROR", "RETRIEVAL_ERROR", "LLM_ERROR", "INDEXING"].includes(
      responseState
    );

  // For UNKNOWN/INSUFFICIENT_EVIDENCE, show minimal info
  const isUnknownState =
    responseState &&
    ["UNKNOWN", "INSUFFICIENT_EVIDENCE"].includes(responseState);

  if (isErrorState && responseState) {
    const stateMeta = RESPONSE_STATE_META[responseState];
    return (
      <div className="mt-3 pt-2 border-t border-border/20">
        <div
          className={`flex items-center gap-2 p-3 rounded border ${stateMeta.color} bg-${stateMeta.color.replace("text-", "")}/10`}
        >
          {stateMeta.icon}
          <div className="flex-1">
            <p className="text-[11px] font-medium">{stateMeta.label}</p>
            <p className="text-[10px] text-muted mt-0.5">
              {stateMeta.description}
            </p>
          </div>
          <button
            onClick={() => onRetry?.()}
            disabled={!onRetry}
            className="px-2.5 py-1.5 text-[10px] font-medium rounded border border-current hover:bg-current/10 transition-colors disabled:opacity-50"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (isUnknownState && responseState) {
    const stateMeta = RESPONSE_STATE_META[responseState];
    return (
      <div className="mt-3 pt-2 border-t border-border/20">
        <div
          className={`flex items-center gap-2 p-3 rounded border ${stateMeta.color} bg-${stateMeta.color.replace("text-", "")}/10`}
        >
          {stateMeta.icon}
          <div className="flex-1">
            <p className="text-[11px] font-medium">{stateMeta.label}</p>
            <p className="text-[10px] text-muted mt-0.5">
              {stateMeta.description}
            </p>
          </div>
        </div>
      </div>
    );
  }

  const allSources: Array<{
    path: string;
    line?: number | null;
    score?: number | null;
    isPseudo?: boolean;
  }> = [];
  const seenSrcKeys = new Set<string>();
  const pushSource = (
    rawPath: string,
    line?: number | null,
    score?: number | null
  ) => {
    const p = (rawPath || "").trim();
    if (!p) return;
    const key = `${p}:${line ?? ""}`;
    if (seenSrcKeys.has(key)) return;
    seenSrcKeys.add(key);
    const isPseudo =
      p.startsWith("[") ||
      p.endsWith("]") ||
      (!p.includes("/") && !p.includes("."));
    allSources.push({ path: p, line: line ?? null, score, isPseudo });
  };
  for (const c of msg.citations ?? []) {
    const p = c.file ?? c.file_path ?? c.path ?? "";
    const ln = (c as any).line ?? (c as any).start_line ?? null;
    pushSource(p, ln, c.score);
  }
  for (const s of msg.sources ?? []) {
    pushSource(
      s.path,
      (s as any).line ?? (s as any).start_line ?? null,
      s.score
    );
  }

  const hasEvidence = allSources.length > 0 || msg.brain_used || msg.mode;
  if (!hasEvidence) return null;

  const mode = msg.mode ?? "general";
  const modeMeta = MODE_META[mode] ?? MODE_META.general;
  const confKey = msg.confidence_label ?? "none";
  const confMeta = CONFIDENCE_META[confKey] ?? CONFIDENCE_META.none;

  return (
    <div className="mt-3 pt-2 border-t border-border/20">
      {/* Collapsed strip */}
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center justify-between w-full text-left gap-2"
        aria-expanded={open}
        id={`evidence-toggle-${repoId}`}
      >
        <div className="flex items-center gap-2 flex-wrap">
          {/* Mode badge */}
          <span
            className={`flex items-center gap-1 text-[9px] font-medium ${modeMeta.color}`}
          >
            {modeMeta.icon} {modeMeta.label}
          </span>
          {/* Confidence badge */}
          <span
            className={`text-[9px] font-bold uppercase tracking-widest px-1.5 py-0.5 rounded border ${confMeta.cls}`}
          >
            {confMeta.label}
          </span>
          {/* ── Generation source badge (LLM vs. Fallback) ────────────────── */}
          {msg.generation_source === "llm" ? (
            <span className="flex items-center gap-1 text-[9px] font-bold px-1.5 py-0.5 rounded border bg-emerald-500/10 text-emerald-400 border-emerald-500/25">
              ✦ LLM GENERATED
              {msg.llm_provider && (
                <span className="opacity-70 font-normal">
                  · {msg.llm_provider}
                  {msg.llm_model ? ` · ${msg.llm_model}` : ""}
                </span>
              )}
            </span>
          ) : msg.generation_source === "deterministic_fallback" ? (
            <span
              className="flex items-center gap-1 text-[9px] font-bold px-1.5 py-0.5 rounded border bg-amber-500/10 text-amber-400 border-amber-500/25"
              title="LLM unavailable — showing structured repository data"
            >
              ⚠ DEGRADED MODE
              {msg.llm_provider && (
                <span className="opacity-70 font-normal">
                  · {msg.llm_provider} unavailable
                </span>
              )}
            </span>
          ) : null}
          {/* Brain badge */}
          {msg.brain_used && (
            <span className="flex items-center gap-1 text-[9px] text-violet-400">
              <Brain size={9} /> Brain
            </span>
          )}
          {/* Source count */}
          {allSources.length > 0 && (
            <span className="text-[9px] text-muted">
              {allSources.length} source{allSources.length > 1 ? "s" : ""}
            </span>
          )}
        </div>
        {allSources.length > 0 &&
          (open ? (
            <ChevronUp size={11} className="text-muted shrink-0" />
          ) : (
            <ChevronDown size={11} className="text-muted shrink-0" />
          ))}
      </button>

      {/* Expanded sources */}
      {open && allSources.length > 0 && (
        <div className="mt-2 space-y-1">
          <p className="text-[9px] font-bold uppercase tracking-widest text-tertiary mb-1.5">
            Sources
          </p>
          {allSources.slice(0, 10).map((src, i) =>
            src.isPseudo ? (
              <div
                key={i}
                className="flex items-center justify-between gap-2 py-0.5"
              >
                <span className="text-[10px] font-mono text-muted/80 truncate">
                  {src.path}
                </span>
                {src.score != null && (
                  <span className="text-[9px] text-muted tabular-nums shrink-0">
                    {Math.round((src.score as number) * 100)}%
                  </span>
                )}
              </div>
            ) : (
              <a
                key={i}
                href={
                  src.line != null && src.line > 0
                    ? `/repos/${repoId}/files?path=${encodeURIComponent(src.path)}&line=${encodeURIComponent(String(src.line))}`
                    : `/repos/${repoId}/files?path=${encodeURIComponent(src.path)}`
                }
                className="flex items-center justify-between gap-2 py-0.5 group"
              >
                <span className="text-[10px] font-mono text-info/70 hover:text-info truncate transition-colors flex items-center gap-1">
                  <ExternalLink
                    size={8}
                    className="shrink-0 opacity-0 group-hover:opacity-100"
                  />
                  {src.line != null && src.line > 0
                    ? `${src.path}:${src.line}`
                    : src.path}
                </span>
                {src.score != null && (
                  <span className="text-[9px] text-muted tabular-nums shrink-0">
                    {Math.round((src.score as number) * 100)}%
                  </span>
                )}
              </a>
            )
          )}
          {msg.brain_context_types && msg.brain_context_types.length > 0 && (
            <div className="pt-1.5 flex items-center gap-1.5 flex-wrap">
              <span className="text-[9px] text-muted">Repository Brain:</span>
              {msg.brain_context_types.map((t) => (
                <span
                  key={t}
                  className="text-[9px] px-1.5 py-0.5 rounded bg-violet-500/10 text-violet-400 border border-violet-500/20"
                >
                  {t}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ─── Message body renderer ────────────────────────────────────────────────────

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderInlineMarkdown(raw: string, repoId?: string): string {
  // Strip accidental literal "[None]" placeholders before escaping
  const cleaned = (raw || "")
    .replace(/\s*\[None\]/g, "")
    .replace(/\bNone\b(?=\s*$)/g, "");
  return escapeHtml(cleaned)
    .replace(/`([^`]+)`/g, (_match, p1) => {
      const isFile =
        repoId &&
        !p1.includes("$") &&
        !p1.includes("{") &&
        !p1.includes(" ") &&
        !p1.startsWith("/") &&
        (/^[\w\-\.\/\[\]]+\.[a-zA-Z0-9]+(?::\d+)?$/.test(p1) ||
          p1.includes("/"));
      if (isFile) {
        const [fp, ln] = p1.split(":");
        const href = ln
          ? `/repos/${encodeURIComponent(repoId)}/files?path=${encodeURIComponent(fp)}&line=${encodeURIComponent(ln)}`
          : `/repos/${encodeURIComponent(repoId)}/files?path=${encodeURIComponent(fp)}`;
        return `<a href="${href}" class="px-1 py-0.5 rounded bg-black/20 font-mono text-[11px] text-info hover:underline break-all">${p1}</a>`;
      }
      return `<code class="px-1 py-0.5 rounded bg-black/20 font-mono text-[11px] break-all">${p1}</code>`;
    })
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*]+)\*/g, '<em class="opacity-80">$1</em>')
    .replace(
      /(^|\s)_([^_]+)_(\s|$|[.,;:])/g,
      '$1<em class="opacity-80">$2</em>$3'
    );
}

function ClaimsSection({
  claims,
  repoId,
}: {
  claims: NonNullable<Message["claims"]>;
  repoId?: string;
}) {
  // Filter out intro headings ending in ":" so they never render as verification cards
  const substantive = claims.filter((c) => {
    const t = (c.text || "").trim();
    return t.length > 0 && !t.endsWith(":");
  });
  const [expanded, setExpanded] = useState(substantive.length <= 3);
  if (substantive.length === 0) return null;

  const verifiedCount = substantive.filter((c) => c.verified).length;
  const inferredCount = substantive.length - verifiedCount;
  const heading =
    inferredCount === 0
      ? "Static Evidence-Backed Claims"
      : verifiedCount === 0
        ? "Inferred / Unverified Claims"
        : "Claim Evidence Breakdown";

  return (
    <div className="mt-3 border-t border-border/20 pt-2.5">
      <button
        type="button"
        onClick={() => setExpanded((e) => !e)}
        className="flex w-full items-center justify-between text-left"
      >
        <span className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
          {heading}{" "}
          <span className="font-normal normal-case tracking-normal text-muted">
            ({verifiedCount} supported
            {inferredCount > 0 ? ` · ${inferredCount} inferred/unverified` : ""}
            )
          </span>
        </span>
        {expanded ? (
          <ChevronUp size={11} className="text-muted" />
        ) : (
          <ChevronDown size={11} className="text-muted" />
        )}
      </button>
      {expanded && (
        <div className="mt-2 space-y-1.5">
          {substantive.map((claim, idx) => {
            const uniqueEvidence = Array.from(
              new Map(
                (claim.evidence || [])
                  .filter((ev) => ev && ev.file)
                  .map((ev) => [`${ev.file}:${ev.start_line ?? ""}`, ev])
              ).values()
            ).slice(0, 4);
            return (
              <div
                key={idx}
                className="flex flex-col gap-1 rounded bg-black/15 px-2.5 py-2 border border-border/15"
              >
                <div className="flex items-start gap-2">
                  {claim.verified ? (
                    <Check size={12} className="text-success mt-0.5 shrink-0" />
                  ) : (
                    <AlertCircle
                      size={12}
                      className="text-warning/80 mt-0.5 shrink-0"
                    />
                  )}
                  <span
                    className="text-[11px] text-foreground/90 leading-snug break-words min-w-0"
                    dangerouslySetInnerHTML={{
                      __html: renderInlineMarkdown(claim.text, repoId),
                    }}
                  />
                </div>
                {uniqueEvidence.length > 0 && (
                  <div className="pl-5 flex items-center gap-1.5 flex-wrap">
                    <span className="text-[9px] text-muted">Evidence:</span>
                    {uniqueEvidence.map((ev, eIdx) => {
                      const isPseudo =
                        ev.file.startsWith("[") && ev.file.endsWith("]");
                      const label = ev.start_line
                        ? `${ev.file}:${ev.start_line}`
                        : ev.file;
                      if (isPseudo || !repoId) {
                        return (
                          <span
                            key={eIdx}
                            className="text-[9px] font-mono bg-white/[0.04] px-1.5 py-0.5 rounded text-muted max-w-full truncate"
                          >
                            {label}
                          </span>
                        );
                      }
                      const href = `/repos/${encodeURIComponent(repoId)}/files?path=${encodeURIComponent(ev.file)}${ev.start_line ? `&line=${ev.start_line}` : ""}`;
                      return (
                        <a
                          key={eIdx}
                          href={href}
                          className="text-[9px] font-mono bg-info/[0.08] hover:bg-info/[0.16] px-1.5 py-0.5 rounded text-info/90 hover:text-info max-w-full truncate transition-colors"
                          title={ev.excerpt || label}
                        >
                          {label}
                        </a>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function EndpointTable({
  inventory,
  repoId,
}: {
  inventory: NonNullable<Message["endpoint_inventory"]>;
  repoId?: string;
}) {
  const backend = inventory.backend_routes || [];
  const proxies = [
    ...(inventory.frontend_proxy_routes || []),
    ...(inventory.frontend_api_routes || []),
  ];
  if (backend.length === 0 && proxies.length === 0) return null;
  const counts = inventory.counts;
  return (
    <div className="mt-3 space-y-2 border-t border-border/20 pt-2.5">
      <div className="flex items-center justify-between flex-wrap gap-1">
        <p className="text-[10px] font-bold uppercase tracking-widest text-info/80">
          Verified Route Inventory
        </p>
        {counts && (
          <span className="text-[10px] text-muted">
            {counts.distinct_logical_operations} logical op
            {counts.distinct_logical_operations === 1 ? "" : "s"} ·{" "}
            {counts.backend_routes} backend · {counts.frontend_proxy_routes}{" "}
            proxy
          </span>
        )}
      </div>
      <div className="overflow-x-auto rounded border border-border/25">
        <table className="w-full text-left text-[10px]">
          <thead className="bg-white/[0.03] text-muted uppercase tracking-wider">
            <tr>
              <th className="px-2 py-1.5">Method</th>
              <th className="px-2 py-1.5">Path</th>
              <th className="px-2 py-1.5">Role / Framework</th>
              <th className="px-2 py-1.5">Handler / Target</th>
              <th className="px-2 py-1.5">Source</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border/15 font-mono">
            {backend.map((r, i) => (
              <tr key={`be-${i}`} className="hover:bg-white/[0.02]">
                <td className="px-2 py-1.5 text-emerald-400 font-semibold whitespace-nowrap">
                  {r.method}
                </td>
                <td className="px-2 py-1.5 text-foreground break-all">
                  {r.effective_path}
                </td>
                <td className="px-2 py-1.5 font-sans text-muted whitespace-nowrap">
                  Backend · {r.framework || "HTTP"}
                </td>
                <td className="px-2 py-1.5 text-foreground/80 break-all">
                  {r.handler || "Handler not resolved"}
                </td>
                <td className="px-2 py-1.5 whitespace-nowrap">
                  {repoId ? (
                    <a
                      className="text-info hover:underline"
                      href={`/repos/${encodeURIComponent(repoId)}/files?path=${encodeURIComponent(r.file_path)}&line=${r.start_line}`}
                    >
                      {r.file_path}:{r.start_line}
                    </a>
                  ) : (
                    `${r.file_path}:${r.start_line}`
                  )}
                </td>
              </tr>
            ))}
            {proxies.map((r, i) => (
              <tr key={`px-${i}`} className="hover:bg-white/[0.02]">
                <td className="px-2 py-1.5 text-sky-400 font-semibold whitespace-nowrap">
                  {r.method}
                </td>
                <td className="px-2 py-1.5 text-foreground break-all">
                  {r.effective_path}
                </td>
                <td className="px-2 py-1.5 font-sans text-muted whitespace-nowrap">
                  Proxy · {r.framework || "Frontend"}
                </td>
                <td className="px-2 py-1.5 text-foreground/80 break-all">
                  {"proxy_target" in r && r.proxy_target
                    ? `→ ${r.proxy_target}`
                    : "Frontend handler"}
                </td>
                <td className="px-2 py-1.5 whitespace-nowrap">
                  {repoId ? (
                    <a
                      className="text-info hover:underline"
                      href={`/repos/${encodeURIComponent(repoId)}/files?path=${encodeURIComponent(r.file_path)}&line=${r.start_line}`}
                    >
                      {r.file_path}:{r.start_line}
                    </a>
                  ) : (
                    `${r.file_path}:${r.start_line}`
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function MessageBody({
  content,
  claims,
  symbolDefinitions,
  endpointInventory,
  ambiguousSymbol,
  repoId,
}: {
  content: string;
  claims?: Message["claims"];
  symbolDefinitions?: Message["symbol_definitions"];
  endpointInventory?: Message["endpoint_inventory"];
  ambiguousSymbol?: boolean;
  repoId?: string;
}) {
  const lines = content.split("\n");
  const nodes: React.ReactNode[] = [];
  let codeLines: string[] = [];
  let inCode = false;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith("```")) {
      if (inCode) {
        nodes.push(
          <pre
            key={i}
            className="mt-1 mb-1 px-3 py-2.5 rounded-[4px] bg-black/30 border border-border/40 text-[11px] font-mono text-foreground/90 overflow-x-auto whitespace-pre"
          >
            {codeLines.join("\n")}
          </pre>
        );
        codeLines = [];
        inCode = false;
      } else {
        inCode = true;
      }
    } else if (inCode) {
      codeLines.push(line);
    } else {
      const rendered = renderInlineMarkdown(line, repoId);

      if (line.startsWith("**") && line.endsWith("**") && line.length < 80) {
        nodes.push(
          <p
            key={i}
            className="text-[12px] font-bold text-foreground mt-2 first:mt-0"
            dangerouslySetInnerHTML={{ __html: rendered }}
          />
        );
      } else if (/^[-*•]\s/.test(line)) {
        nodes.push(
          <div key={i} className="flex gap-2 items-start">
            <span className="mt-1.5 h-1 w-1 rounded-full bg-muted/50 shrink-0" />
            <span
              className="text-[12px] leading-relaxed"
              dangerouslySetInnerHTML={{
                __html: rendered.replace(/^[-*•]\s/, ""),
              }}
            />
          </div>
        );
      } else if (line.trim() === "") {
        nodes.push(<div key={i} className="h-1" />);
      } else {
        nodes.push(
          <p
            key={i}
            className="text-[12px] leading-relaxed"
            dangerouslySetInnerHTML={{ __html: rendered }}
          />
        );
      }
    }
  }

  return (
    <div className="space-y-1">
      {nodes}
      {symbolDefinitions && symbolDefinitions.length > 0 && (
        <div className="mt-3 space-y-1.5 border-t border-border/20 pt-2.5">
          <p className="text-[10px] font-bold uppercase tracking-widest text-info/80">
            {ambiguousSymbol
              ? "Verified Symbol Definitions (Multiple Matches — Select Target)"
              : "Verified Symbol Definitions"}
          </p>
          {symbolDefinitions.slice(0, 8).map((sd, sIdx) => {
            const href =
              sd.href ||
              (repoId
                ? `/repos/${encodeURIComponent(repoId)}/files?path=${encodeURIComponent(sd.file)}&line=${sd.start_line}`
                : "#");
            return (
              <a
                key={`${sd.file}-${sd.qualified_name}-${sd.start_line}-${sIdx}`}
                href={href}
                className="flex items-center justify-between gap-2 rounded border border-info/20 bg-info/[0.04] px-2.5 py-1.5 text-[11px] hover:bg-info/[0.09] transition-colors"
              >
                <span className="font-mono text-foreground truncate">
                  {sd.qualified_name}{" "}
                  <span className="text-muted text-[10px]">
                    ({sd.symbol_type}
                    {sd.is_overload ? ", overload" : ""}
                    {sd.is_generated_copy ? ", copy" : ""}
                    {sd.inherited_from
                      ? `, inherited from ${sd.inherited_from}`
                      : ""}
                    )
                  </span>
                </span>
                <span
                  className="font-mono text-[10px] text-info shrink-0 max-w-[46%] truncate"
                  title={`${sd.file}:${sd.start_line}-${sd.end_line}`}
                >
                  {sd.file}:{sd.start_line}-{sd.end_line}
                </span>
              </a>
            );
          })}
        </div>
      )}
      {endpointInventory && (
        <EndpointTable inventory={endpointInventory} repoId={repoId} />
      )}
      {claims && claims.length > 0 && (
        <ClaimsSection claims={claims} repoId={repoId} />
      )}
    </div>
  );
}

// ─── Main component ───────────────────────────────────────────────────────────

export function AskRepoChat({ repoId }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const userScrolledUpRef = useRef(false);

  const handleScroll = useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    userScrolledUpRef.current = distanceFromBottom > 120;
  }, []);

  useEffect(() => {
    if (!userScrolledUpRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages]);

  const submit = useCallback(
    async (question?: string) => {
      const q = (question ?? input).trim();
      if (!q || loading) return;

      setInput("");
      setMessages((prev) => [
        ...prev,
        { id: crypto.randomUUID(), role: "user", content: q },
      ]);
      setLoading(true);

      try {
        const result: AskRepoResponse = await askRepo(repoId, {
          question: q,
          top_k: 20,
        });
        const responseState =
          (result as any).response_state ??
          (result.mode === "error"
            ? "BACKEND_ERROR"
            : result.mode === "not_found"
              ? "UNKNOWN"
              : "SUCCESS");

        setMessages((prev) => [
          ...prev,
          {
            id: crypto.randomUUID(),
            role: "assistant",
            content: result.answer || "No answer available.",
            claims: responseState === "SUCCESS" ? result.claims : [],
            symbol_definitions: (result as any).symbol_definitions ?? [],
            endpoint_inventory: (result as any).endpoint_inventory ?? null,
            ambiguous_symbol: Boolean((result as any).ambiguous_symbol),
            mode: result.mode,
            confidence_label:
              responseState === "SUCCESS"
                ? (result.confidence_label ?? null)
                : "none",
            response_state: responseState,
            citations:
              responseState === "SUCCESS" ? (result.citations ?? []) : [],
            sources: responseState === "SUCCESS" ? (result.sources ?? []) : [],
            brain_used:
              responseState === "SUCCESS"
                ? (result.brain_used ?? false)
                : false,
            brain_context_types:
              responseState === "SUCCESS"
                ? (result.brain_context_types ?? [])
                : [],
            debug: result.debug,
            generation_source:
              responseState === "SUCCESS"
                ? (result.generation_source ?? null)
                : null,
            llm_provider:
              responseState === "SUCCESS" ? (result.provider ?? null) : null,
            llm_model:
              responseState === "SUCCESS" ? (result.llm_model ?? null) : null,
          },
        ]);
      } catch {
        setMessages((prev) => [
          ...prev,
          {
            id: crypto.randomUUID(),
            role: "assistant",
            content: "Something went wrong. Please try again.",
            mode: "error",
            confidence_label: "none",
            response_state: "BACKEND_ERROR",
            citations: [],
            sources: [],
          },
        ]);
      } finally {
        setLoading(false);
      }
    },
    [input, loading, repoId]
  );

  const handleKey = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <div className="flex flex-col gap-3 min-h-[calc(100vh-190px)]">
      {/* Suggestion chips — only before first message */}
      {messages.length === 0 && (
        <div className="space-y-3">
          <div className="flex flex-col items-center gap-2 py-8 text-center">
            <Brain size={24} className="text-info/40" />
            <p className="text-[13px] font-medium text-foreground">
              Ask the Repository Brain
            </p>
            <p className="text-[11px] text-muted/60">
              Powered by canonical intelligence, Graph-RAG fusion, and
              claim-level evidence verification
            </p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
            {SUGGESTIONS.map((s, i) => (
              <button
                key={i}
                id={`ask-suggestion-${i}`}
                onClick={() => submit(s)}
                className="text-left text-[11px] px-3 py-2 rounded border border-border/20 bg-white/[0.01] hover:border-border/40 text-muted hover:text-foreground transition-colors leading-snug"
              >
                {s}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Message thread */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 min-h-[160px] max-h-[calc(100vh-260px)] overflow-y-auto space-y-4 pr-1"
      >
        {messages.map((msg, idx) => (
          <div
            key={msg.id}
            className={`flex gap-3 ${msg.role === "user" ? "flex-row-reverse" : "flex-row"}`}
          >
            <div
              className={`h-7 w-7 rounded-full flex items-center justify-center shrink-0 mt-0.5 ${
                msg.role === "user"
                  ? "bg-info/20 text-info"
                  : "bg-white/[0.05] text-muted"
              }`}
            >
              {msg.role === "user" ? <User size={12} /> : <Bot size={12} />}
            </div>

            <div
              data-testid={
                msg.role === "assistant" ? "ask-repo-response" : undefined
              }
              className={`max-w-[84%] rounded-[4px] px-4 py-3 ${
                msg.role === "user"
                  ? "bg-white/[0.04] text-foreground"
                  : "bg-white/[0.02] border border-border/40 text-foreground"
              }`}
            >
              <MessageBody
                content={msg.content}
                claims={msg.claims}
                symbolDefinitions={msg.symbol_definitions}
                endpointInventory={msg.endpoint_inventory}
                ambiguousSymbol={msg.ambiguous_symbol}
                repoId={repoId}
              />
              {msg.role === "assistant" && (
                <>
                  <EvidencePanel
                    msg={msg}
                    repoId={repoId}
                    onRetry={
                      idx > 0 && messages[idx - 1]?.role === "user"
                        ? () => submit(messages[idx - 1].content)
                        : undefined
                    }
                  />
                  <div className="mt-2 flex justify-end">
                    <InlineCopy text={msg.content} />
                  </div>
                </>
              )}
            </div>
          </div>
        ))}

        {loading && (
          <div className="flex gap-3">
            <div className="h-7 w-7 rounded-full bg-white/[0.05] flex items-center justify-center shrink-0 mt-0.5">
              <Bot size={12} className="text-muted" />
            </div>
            <div className="rounded-[4px] px-4 py-3 bg-white/[0.02] border border-border/40 flex items-center gap-2">
              <Loader2 size={13} className="animate-spin text-muted" />
              <span className="text-[11px] text-muted">
                Analyzing repository…
              </span>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input bar */}
      <div
        id="ask-repo-input-bar"
        className="flex items-end gap-2 rounded-[4px] border border-border/40 bg-white/[0.02] px-4 py-3 focus-within:border-info/30 transition-colors"
      >
        <textarea
          id="ask-repo-textarea"
          data-testid="ask-repo-input"
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKey}
          placeholder="Ask anything about this codebase…"
          disabled={loading}
          className="flex-1 resize-none bg-transparent text-[12px] text-foreground placeholder:text-muted/40 outline-none leading-relaxed"
          style={{ maxHeight: "120px" }}
        />
        <button
          id="ask-repo-submit"
          data-testid="ask-repo-submit"
          onClick={() => submit()}
          disabled={loading || !input.trim()}
          className="h-7 w-7 rounded flex items-center justify-center text-info hover:bg-info/10 disabled:opacity-30 disabled:cursor-not-allowed transition-colors shrink-0"
          aria-label="Send question"
        >
          <SendHorizontal size={14} />
        </button>
      </div>
    </div>
  );
}
