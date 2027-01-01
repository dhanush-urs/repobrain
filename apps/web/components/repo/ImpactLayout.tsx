"use client";

import React, { useState } from "react";
import { cn } from "@/lib/utils";
import {
  Zap,
  Search,
  FileCode,
  Play,
  ChevronDown,
  RefreshCw,
  Workflow,
  AlertTriangle,
  GitBranch,
} from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/common/Button";
import { Card } from "@/components/common/Card";
import { SystemSignals } from "@/components/repo/SystemSignals";
import type { SystemSignal } from "@/components/repo/SystemSignals";

type ImpactResult = {
  status?: string;
  summary?: string;
  impact_summary?: string;
  risk_level?: string;
  total_impacted?: number;
  high_impact?: ImpactNode[];
  medium_impact?: ImpactNode[];
  low_impact?: ImpactNode[];
  possible_runtime_impact?: ImpactNode[];
  execution_impact?: {
    paths_affected?: number;
    critical_flows?: string[];
  };
  likely_breakages?: string[];
  next_steps?: string[];
  confidence?: number;
  blast_radius?: {
    direct_dependents: number;
    transitive_dependents: number;
    affected_files: number;
    affected_symbols: number;
    affected_endpoints: number;
    affected_tests: number;
  };
  is_entrypoint?: boolean;
};

type ImpactNode = {
  file?: string;
  function?: string;
  line?: number;
  risk_score?: number;
  reason?: string;
  edge_type?: string;
  status?: string;
  basis?: string;
  target_symbol?: string;
  verified?: boolean;
};

type Props = {
  repoId: string;
  initialTarget?: string;
  signals?: SystemSignal[];
  signalHint?: string;
  signalHintHref?: string;
  repoStatus?: string;
  repoStage?: string;
};

export function ImpactLayout({
  repoId,
  initialTarget = "",
  signals,
  signalHint,
  signalHintHref,
  repoStatus,
  repoStage,
}: Props) {
  const [simulating, setSimulating] = useState(false);
  const [result, setResult] = useState<ImpactResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState(initialTarget);
  const [repoFiles, setRepoFiles] = useState<{ path: string }[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const wrapperRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    fetch(`/api/v1/repos/${repoId}/files`)
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((data) => {
        console.log("DATA:", data);
        setRepoFiles(data?.items || []);
      })
      .catch(() => {});
  }, [repoId]);

  const isReady =
    !repoStatus || ["ready", "embedded", "analyzed"].includes(repoStatus);

  React.useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        wrapperRef.current &&
        !wrapperRef.current.contains(event.target as Node)
      ) {
        setShowSuggestions(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const safeRepoFiles = Array.isArray(repoFiles) ? repoFiles : [];
  const filteredFiles = query
    ? safeRepoFiles
        .filter((f) => f?.path?.toLowerCase().includes(query.toLowerCase()))
        .slice(0, 8)
    : safeRepoFiles.slice(0, 8);

  async function handleSimulate(targetValue?: string) {
    const val = (targetValue !== undefined ? targetValue : query).trim();
    if (!val) return;
    setSimulating(true);
    setError(null);
    setResult(null);

    try {
      const looksLikeFile =
        val.includes("/") ||
        /\.(py|js|jsx|ts|tsx|mjs|cjs|java|go|rs|rb|php|css|scss|html|json|ya?ml|md|sql|sh)$/i.test(
          val
        );
      const res = await fetch(`/api/v1/repos/${repoId}/impact-simulate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target: {
            type: looksLikeFile ? "file" : "function",
            value: val,
          },
        }),
      });

      if (!res.ok) {
        throw new Error(
          `Impact analysis request failed (HTTP ${res.status}). Please retry.`
        );
      }

      const data: ImpactResult = await res.json();
      setResult(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to run impact simulation"
      );
    } finally {
      setSimulating(false);
    }
  }

  React.useEffect(() => {
    if (initialTarget && initialTarget.trim()) {
      handleSimulate(initialTarget.trim());
    }
  }, [initialTarget]);

  const allImpacted = [
    ...(result?.high_impact ?? []),
    ...(result?.medium_impact ?? []),
    ...(result?.low_impact ?? []),
  ];

  const overallRisk = React.useMemo(() => {
    if (result?.status === "TARGET_NOT_FOUND") return "UNKNOWN";
    if (result?.risk_level) {
      return result.risk_level.toUpperCase();
    }
    if ((result?.high_impact?.length ?? 0) > 0) return "HIGH";
    if ((result?.medium_impact?.length ?? 0) > 0) return "MEDIUM";
    if ((result?.blast_radius?.direct_dependents ?? 0) >= 3) return "MEDIUM";
    if (result?.is_entrypoint) return "MEDIUM";
    if (
      result?.total_impacted === 0 &&
      (result?.likely_breakages?.length ?? 0) > 0
    )
      return "HIGH";
    return "LOW";
  }, [result]);

  const pathsAffected = result?.execution_impact?.paths_affected ?? 0;
  const criticalFlows = result?.execution_impact?.critical_flows ?? [];

  return (
    <div className="flex justify-center">
      <div className="w-full max-w-5xl space-y-6">
        <header className="secondary-focus">
          <h1 className="text-title">Impact</h1>
          <p className="text-body">
            Structural dependency chain — files and modules affected by changes
          </p>
        </header>

        {/* System signals */}
        {signals && signals.length > 0 && (
          <SystemSignals
            signals={signals}
            hint={signalHint}
            hintHref={signalHintHref}
          />
        )}

        {!isReady && (
          <div className="flex items-center gap-3 rounded-[4px] border border-warning/20 bg-warning/5 px-4 py-3 text-meta text-warning mb-4">
            <AlertTriangle size={14} className="shrink-0" />
            Impact analysis unavailable until repository analysis is complete (
            {repoStage || repoStatus}).
          </div>
        )}

        {/* INPUT */}
        <div
          className={cn(
            "flex items-center gap-2 transition-all duration-500 mb-4",
            !result
              ? "p-4 rounded-[4px] bg-white/[0.03] primary-focus"
              : "secondary-focus opacity-60"
          )}
        >
          <div className="relative flex-1" ref={wrapperRef}>
            <Search
              size={14}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
            />
            <input
              type="text"
              placeholder="Enter file path or function name..."
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setShowSuggestions(true);
              }}
              onFocus={() => setShowSuggestions(true)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  setShowSuggestions(false);
                  handleSimulate();
                }
              }}
              className="w-full bg-white/[0.03] border border-border rounded-[4px] px-8 py-1.5 text-meta outline-none focus:border-white/10 transition-minimal"
            />
            {showSuggestions && filteredFiles.length > 0 && (
              <div className="absolute top-full left-0 right-0 mt-1 bg-[#1a1a1a] border border-border rounded-[4px] overflow-hidden z-50 shadow-xl max-h-48 overflow-y-auto">
                {filteredFiles.map((f) => (
                  <div
                    key={f.path}
                    className="px-3 py-1.5 text-meta cursor-pointer hover:bg-white/5 truncate"
                    onClick={() => {
                      setQuery(f.path);
                      setShowSuggestions(false);
                    }}
                  >
                    {f.path}
                  </div>
                ))}
              </div>
            )}
          </div>
          <Button
            variant="primary"
            onClick={() => handleSimulate()}
            disabled={simulating || !query.trim() || !isReady}
            className="px-4 h-8 text-meta font-medium"
          >
            {simulating ? (
              <RefreshCw size={14} className="animate-spin mr-2" />
            ) : (
              <Play size={14} className="mr-2" />
            )}
            Simulate
          </Button>
        </div>

        {/* ERROR */}
        {error && (
          <div className="flex items-center gap-3 rounded-[4px] border border-critical/20 bg-critical/5 px-4 py-3 text-meta text-critical">
            <AlertTriangle size={14} className="shrink-0" />
            {error}
          </div>
        )}

        {/* RESULTS */}
        {result && (
          <div className="space-y-6 animate-in slide-in-from-top-4 duration-500">
            {/* SUMMARY */}
            <Card
              className={cn(
                "border bg-opacity-5 p-8 primary-focus mb-10 shadow-none",
                result.status === "TARGET_NOT_FOUND"
                  ? "border-critical/20 bg-critical text-critical"
                  : result.total_impacted === 0 &&
                      !(
                        result.likely_breakages &&
                        result.likely_breakages.length > 0
                      )
                    ? "border-success/20 bg-success text-success"
                    : result.total_impacted === 0 &&
                        result.likely_breakages &&
                        result.likely_breakages.length > 0
                      ? "border-critical/20 bg-critical text-critical"
                      : "border-warning/20 bg-warning text-warning"
              )}
            >
              <div className="flex flex-col md:flex-row md:items-center justify-between gap-6">
                <div className="space-y-2">
                  <p className="text-[16px] font-medium tracking-tight text-foreground leading-snug">
                    {result.summary ||
                      `Changing ${query} affects ${result.total_impacted ?? 0} component${(result.total_impacted ?? 0) !== 1 ? "s" : ""}.`}
                  </p>
                  <div className="flex items-center gap-4 text-meta text-secondary flex-wrap">
                    <span className="flex items-center gap-1.5">
                      <FileCode size={12} />
                      {result.total_impacted ?? 0} component
                      {(result.total_impacted ?? 0) !== 1 ? "s" : ""} impacted
                    </span>
                    {pathsAffected > 0 && (
                      <span className="flex items-center gap-1.5">
                        <Workflow size={12} />
                        {pathsAffected} execution path
                        {pathsAffected !== 1 ? "s" : ""} affected
                      </span>
                    )}
                    {criticalFlows.length > 0 && (
                      <span className="font-medium ml-2 opacity-80">
                        — {criticalFlows.slice(0, 2).join(", ")}
                      </span>
                    )}
                  </div>
                  {result.blast_radius && result.total_impacted !== 0 && (
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-meta text-muted mt-2">
                      <span>
                        Direct: {result.blast_radius.direct_dependents}
                      </span>
                      <span>
                        Transitive: {result.blast_radius.transitive_dependents}
                      </span>
                      <span>Files: {result.blast_radius.affected_files}</span>
                      <span>
                        Symbols: {result.blast_radius.affected_symbols}
                      </span>
                      <span>
                        Endpoints: {result.blast_radius.affected_endpoints}
                      </span>
                      <span>Tests: {result.blast_radius.affected_tests}</span>
                    </div>
                  )}
                  {result.confidence !== undefined && (
                    <p className="text-meta text-muted mt-2">
                      Confidence:{" "}
                      {Math.round(
                        result.confidence <= 1
                          ? result.confidence * 100
                          : result.confidence
                      )}
                      % — derived from static analysis
                    </p>
                  )}
                </div>
                <div className="flex flex-col items-center px-6 py-3 rounded-[4px] bg-background border border-border shadow-none shrink-0">
                  <span className="text-meta font-medium uppercase tracking-widest text-muted mb-1">
                    Risk Level
                  </span>
                  <span
                    className={cn(
                      "text-2xl font-medium tracking-tighter",
                      overallRisk === "HIGH"
                        ? "text-critical"
                        : overallRisk === "MEDIUM"
                          ? "text-warning"
                          : overallRisk === "UNKNOWN"
                            ? "text-critical"
                            : "text-success"
                    )}
                  >
                    {overallRisk}
                  </span>
                </div>
              </div>
            </Card>

            {/* ENTRY-POINT BANNER */}
            {result.is_entrypoint && (
              <div className="flex items-start gap-3 rounded-[4px] border border-warning/20 bg-warning/5 px-4 py-3 text-meta text-warning">
                <AlertTriangle size={14} className="shrink-0 mt-0.5" />
                <span>
                  <strong>Entry-point file detected.</strong> Nothing imports
                  this file — it is the application root. The components below
                  are what <em>it depends on</em>; breaking or deleting this
                  file will cascade to all of them.
                </span>
              </div>
            )}

            {/* IMPACTED COMPONENTS */}
            {allImpacted.length > 0 ? (
              <div className="space-y-4 secondary-focus">
                <h2 className="text-meta font-medium uppercase tracking-widest text-muted">
                  Impacted Components
                </h2>
                <div className="space-y-3">
                  {allImpacted.slice(0, 8).map((item, i) => {
                    const isHigh =
                      (result.high_impact ?? []).some(
                        (h) =>
                          h.file === item.file && h.function === item.function
                      ) || (item.risk_score ?? 0) >= 6.0;
                    const isMed =
                      !isHigh &&
                      ((result.medium_impact ?? []).some(
                        (m) =>
                          m.file === item.file && m.function === item.function
                      ) ||
                        (item.risk_score ?? 0) >= 3.5);
                    const tone = isHigh
                      ? "critical"
                      : isMed
                        ? "warning"
                        : "info";
                    const tag = isHigh ? "High" : isMed ? "Medium" : "Low";
                    const fileName =
                      item.file?.split("/").pop() ?? item.file ?? "unknown";

                    return (
                      <details
                        key={i}
                        className={cn(
                          "group border rounded-[4px] overflow-hidden transition-all duration-120",
                          isHigh
                            ? "border-critical/30 bg-critical/[0.01]"
                            : "border-border bg-white/[0.01]"
                        )}
                      >
                        <summary className="flex items-center justify-between px-4 py-3 cursor-pointer hover:bg-white/[0.03] transition-minimal list-none">
                          <div className="flex items-center gap-4 min-w-0">
                            <FileCode
                              size={16}
                              className={cn(
                                "shrink-0",
                                isHigh ? "text-critical" : "text-muted"
                              )}
                            />
                            <div className="truncate">
                              <span className="text-section font-medium text-foreground">
                                {fileName}
                              </span>
                              {item.function && (
                                <span className="text-meta text-muted ml-2 font-mono">
                                  {item.function}
                                  {item.line ? `:${item.line}` : ""}
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="flex items-center gap-3 shrink-0">
                            <span
                              className={cn(
                                "text-meta font-medium uppercase px-2 py-0.5 rounded-full",
                                tone === "critical"
                                  ? "bg-critical/10 text-critical"
                                  : tone === "warning"
                                    ? "bg-warning/10 text-warning"
                                    : "bg-white/5 text-muted"
                              )}
                            >
                              {tag}
                            </span>
                            {item.risk_score !== undefined && (
                              <span className="text-meta text-muted tabular-nums">
                                {item.risk_score.toFixed(1)}/10
                              </span>
                            )}
                            <ChevronDown
                              size={14}
                              className="text-muted group-open:rotate-180 transition-minimal"
                            />
                          </div>
                        </summary>
                        <div className="px-4 pb-4 pt-1 border-t border-border space-y-2">
                          {item.reason && (
                            <p className="text-body text-secondary">
                              {item.reason}
                            </p>
                          )}
                          {item.file && (
                            <p className="text-meta text-muted font-mono">
                              {item.file}
                              {item.line ? `:${item.line}` : ""}
                            </p>
                          )}
                          {item.edge_type && (
                            <p className="text-meta text-muted">
                              Relationship:{" "}
                              <span className="font-medium">
                                {item.edge_type}
                              </span>
                              {item.verified === false && (
                                <span className="ml-2 text-muted/60">
                                  (inferred from import)
                                </span>
                              )}
                            </p>
                          )}
                          {/* Cross-page actions */}
                          <div className="flex flex-wrap gap-2 pt-2 border-t border-border">
                            {item.file && (
                              <Link
                                href={`/repos/${repoId}/flows?mode=file&query=${encodeURIComponent(item.file)}&source=impact&from=${encodeURIComponent(item.file)}`}
                              >
                                <Button
                                  variant="secondary"
                                  size="xs"
                                  className="gap-1.5 text-meta"
                                >
                                  <Workflow size={11} />
                                  Trace execution
                                </Button>
                              </Link>
                            )}
                            {item.file && (
                              <Link
                                href={`/repos/${repoId}/graph?source=impact&from=${encodeURIComponent(item.file)}`}
                              >
                                <Button
                                  variant="secondary"
                                  size="xs"
                                  className="gap-1.5 text-meta"
                                >
                                  <GitBranch size={11} />
                                  View in graph
                                </Button>
                              </Link>
                            )}
                            {item.function && item.file && (
                              <Link
                                href={`/repos/${repoId}/ask?q=${encodeURIComponent(`Explain ${item.function} in ${item.file}`)}&source=impact&from=${encodeURIComponent(item.file)}`}
                              >
                                <Button
                                  variant="secondary"
                                  size="xs"
                                  className="gap-1.5 text-meta"
                                >
                                  <Search size={11} />
                                  Ask about this
                                </Button>
                              </Link>
                            )}
                          </div>
                        </div>
                      </details>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div className="space-y-2 secondary-focus">
                <p className="text-[13px] text-muted">
                  No impacted components found.
                </p>
                <p className="text-[11px] text-muted/60">
                  Impact is traced through static import/dependency chains.
                  Dynamic calls and runtime-only dependencies are not detected.
                </p>
              </div>
            )}

            {/* POSSIBLE RUNTIME / POLYMORPHIC RELATIONSHIPS */}
            {(result.possible_runtime_impact?.length ?? 0) > 0 && (
              <div className="space-y-3 secondary-focus">
                <h2 className="text-meta font-medium uppercase tracking-widest text-warning/80">
                  Possible Runtime / Inheritance Relationships (Unconfirmed)
                </h2>
                <p className="text-meta text-muted">
                  These relationships involve dynamic dispatch, method
                  overrides, inheritance, or structural interface satisfaction
                  and are kept separate from statically verified direct callers.
                </p>
                <div className="space-y-2">
                  {(result.possible_runtime_impact ?? [])
                    .slice(0, 12)
                    .map((item, idx) => (
                      <div
                        key={idx}
                        className="rounded-[4px] border border-warning/20 bg-warning/[0.03] px-4 py-3 space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2 flex-wrap">
                          <div className="text-meta font-mono text-foreground">
                            {item.function || item.file}
                            {item.line ? `:${item.line}` : ""}
                            {item.target_symbol
                              ? ` -> ${item.target_symbol}`
                              : ""}
                          </div>
                          <span className="text-[10px] font-medium uppercase px-2 py-0.5 rounded-full bg-warning/10 text-warning">
                            {item.status ||
                              (item.verified ? "VERIFIED" : "DYNAMIC_POSSIBLE")}
                          </span>
                        </div>
                        {item.file && (
                          <p className="text-meta text-muted font-mono">
                            {item.file}
                          </p>
                        )}
                        {item.reason && (
                          <p className="text-meta text-secondary">
                            {item.reason}
                          </p>
                        )}
                      </div>
                    ))}
                </div>
              </div>
            )}

            {/* LIKELY BREAKAGES */}
            {(result.likely_breakages?.length ?? 0) > 0 && (
              <div className="space-y-2 secondary-focus">
                <h2 className="text-meta font-medium uppercase tracking-widest text-muted">
                  Likely Breakages
                </h2>
                <ul className="space-y-1.5">
                  {(result.likely_breakages ?? []).map((b, i) => (
                    <li
                      key={i}
                      className="flex items-start gap-2 text-body text-secondary"
                    >
                      <AlertTriangle
                        size={12}
                        className="text-warning shrink-0 mt-0.5"
                      />
                      {b}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* NEXT STEPS */}
            {(result.next_steps?.length ?? 0) > 0 && (
              <div className="space-y-2 secondary-focus">
                <h2 className="text-meta font-medium uppercase tracking-widest text-muted">
                  Next Steps
                </h2>
                <ol className="space-y-1.5">
                  {(result.next_steps ?? []).map((s, i) => (
                    <li
                      key={i}
                      className="flex items-start gap-2 text-body text-secondary"
                    >
                      <span className="text-meta text-muted tabular-nums shrink-0">
                        {i + 1}.
                      </span>
                      {s}
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
