"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  getSystemHealth,
  triggerSelfHeal,
  type SystemHealthReport,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  AlertTriangle,
  RefreshCw,
  Activity,
  CheckCircle2,
  Zap,
  FileText,
  Brain,
  ChevronDown,
  ChevronRight,
  Clock,
  Shield,
  AlertCircle,
  Wrench,
} from "lucide-react";
import { Button } from "@/components/common/Button";

type Props = {
  repoId: string;
  repoStatus: string;
  isPartial?: boolean;
  autoHeal?: boolean;
  className?: string;
};

function HealthScoreBadge({
  score,
  label,
  color,
}: {
  score: number;
  label: string;
  color: string;
}) {
  const colorCls =
    color === "green"
      ? "text-success border-success/20 bg-success/5"
      : color === "yellow"
        ? "text-warning border-warning/20 bg-warning/5"
        : "text-critical border-critical/20 bg-critical/5";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[10px] font-bold uppercase",
        colorCls
      )}
    >
      <Activity className="h-3 w-3" />
      {score}/100 &middot; {label}
    </span>
  );
}

function SignalRow({
  label,
  value,
  good,
}: {
  label: string;
  value: string;
  good: boolean;
}) {
  return (
    <div className="flex items-center justify-between py-2 border-b border-border last:border-0">
      <span className="text-[12px] text-muted-foreground">{label}</span>
      <span
        className={cn(
          "text-[12px] font-bold tabular-nums",
          good ? "text-success" : "text-warning"
        )}
      >
        {value}
      </span>
    </div>
  );
}

export function RepoRecoveryPanel({
  repoId,
  repoStatus,
  isPartial = false,
  autoHeal = false,
  className,
}: Props) {
  const [health, setHealth] = useState<SystemHealthReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [healing, setHealing] = useState(false);
  const [healResult, setHealResult] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(true);

  const isFailed = repoStatus === "failed";
  const isDegraded = isFailed || isPartial;

  useEffect(() => {
    let mounted = true;
    async function load() {
      setLoading(true);
      try {
        const h = await getSystemHealth(repoId);
        if (mounted) setHealth(h);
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
  }, [repoId]);

  useEffect(() => {
    if (!autoHeal || !isFailed || healing || healResult) return;
    const t = setTimeout(() => handleSelfHeal(), 1200);
    return () => clearTimeout(t);
  }, [autoHeal, isFailed]);

  const handleSelfHeal = useCallback(async () => {
    setHealing(true);
    setHealResult(null);
    try {
      const result = await triggerSelfHeal(repoId);
      if (result) {
        setHealth(result);
        setHealResult(result.message ?? "Recovery initiated.");
      } else {
        setHealResult("Self-heal request failed.");
      }
    } catch {
      setHealResult("Self-heal request failed.");
    } finally {
      setHealing(false);
    }
  }, [repoId]);

  const handleReindex = useCallback(async () => {
    setHealing(true);
    setHealResult(null);
    try {
      const res = await fetch(`/api/v1/repos/${repoId}/reindex`, {
        method: "POST",
      });
      if (res.ok) {
        setHealResult("Full re-index queued.");
      } else {
        setHealResult("Re-index request failed.");
      }
    } catch {
      setHealResult("Re-index request failed.");
    } finally {
      setHealing(false);
    }
  }, [repoId]);

  const signals = health?.signals ?? {};
  const issues = health?.issues ?? [];
  const canHeal = health?.can_self_heal ?? false;

  return (
    <div
      className={cn(
        "surface-flat overflow-hidden",
        isFailed
          ? "border-critical/30"
          : isPartial
            ? "border-orange-500/30"
            : "border-warning/30",
        className
      )}
    >
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className={cn(
          "w-full flex items-center justify-between px-6 py-4 text-left transition-minimal",
          isFailed
            ? "bg-critical/5 hover:bg-critical/10"
            : isPartial
              ? "bg-orange-500/5 hover:bg-orange-500/10"
              : "bg-warning/5 hover:bg-warning/10"
        )}
      >
        <div className="flex items-center gap-4">
          <div
            className={cn(
              "h-8 w-8 rounded flex items-center justify-center border",
              isFailed
                ? "bg-critical/10 text-critical border-critical/20"
                : isPartial
                  ? "bg-orange-500/10 text-orange-500 border-orange-500/20"
                  : "bg-warning/10 text-warning border-warning/20"
            )}
          >
            {isFailed ? <AlertTriangle size={16} /> : <Wrench size={16} />}
          </div>
          <div>
            <p className="text-section">
              {isFailed
                ? "System Recovery Required"
                : isPartial
                  ? "Partial Analysis Available"
                  : "System Diagnostics"}
            </p>
            <p className="text-meta opacity-70 mt-0.5">
              {loading
                ? "Analyzing system state…"
                : (health?.jarvis_message ?? "Checking system health…")}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-4">
          {health && !loading && (
            <HealthScoreBadge
              score={health.health_score}
              label={health.health_label}
              color={health.health_color}
            />
          )}
          {loading && (
            <RefreshCw size={14} className="text-muted animate-spin" />
          )}
          {expanded ? (
            <ChevronDown size={16} className="text-muted" />
          ) : (
            <ChevronRight size={16} className="text-muted" />
          )}
        </div>
      </button>

      {expanded && (
        <div className="px-6 pb-6 space-y-6 border-t border-border">
          {healResult && (
            <div
              className={cn(
                "mt-6 flex items-start gap-3 rounded border px-4 py-3",
                healResult.includes("failed")
                  ? "border-critical/20 bg-critical/5 text-critical"
                  : "border-success/20 bg-success/5 text-success"
              )}
            >
              {healResult.includes("failed") ? (
                <AlertCircle size={14} className="mt-0.5 shrink-0" />
              ) : (
                <CheckCircle2 size={14} className="mt-0.5 shrink-0" />
              )}
              <p className="text-[13px]">{healResult}</p>
            </div>
          )}

          <div className="grid gap-8 md:grid-cols-2">
            <div>
              <p className="text-meta font-bold uppercase tracking-widest text-muted mb-3">
                System Status
              </p>
              <div className="surface-flat bg-accent/10 px-4 py-1 mb-4">
                <SignalRow
                  label="Indexing"
                  value={signals.indexing_status ?? "unknown"}
                  good={["ready", "indexed"].includes(
                    signals.indexing_status ?? ""
                  )}
                />
                <SignalRow
                  label="Files"
                  value={`${signals.file_count ?? 0}`}
                  good={(signals.file_count ?? 0) > 0}
                />
                <SignalRow
                  label="Confidence"
                  value={
                    isPartial
                      ? "70% Available"
                      : `${Math.round((signals.flow_confidence ?? 0) * 100)}%`
                  }
                  good={
                    isPartial ? false : (signals.flow_confidence ?? 0) >= 0.6
                  }
                />
              </div>

              {isPartial && (
                <div className="mt-4">
                  <p className="text-meta font-bold uppercase tracking-widest text-muted mb-2">
                    Analysis Capabilities
                  </p>
                  <ul className="space-y-1.5 text-[12px] font-mono">
                    <li className="flex items-center gap-2 text-success">
                      <CheckCircle2 size={12} /> Repository cloned
                    </li>
                    <li className="flex items-center gap-2 text-success">
                      <CheckCircle2 size={12} /> File scan complete
                    </li>
                    <li className="flex items-center gap-2 text-success">
                      <CheckCircle2 size={12} /> Language detection
                    </li>
                    <li className="flex items-center gap-2 text-success">
                      <CheckCircle2 size={12} /> Framework detection
                    </li>
                    <li className="flex items-center gap-2 text-success">
                      <CheckCircle2 size={12} /> Stack detection
                    </li>
                    <li className="flex items-center gap-2 text-critical">
                      <AlertTriangle size={12} /> Semantic analysis disabled
                    </li>
                    <li className="flex items-center gap-2 text-critical">
                      <AlertTriangle size={12} /> Embeddings disabled
                    </li>
                    <li className="flex items-center gap-2 text-critical">
                      <AlertTriangle size={12} /> Impact graph disabled
                    </li>
                  </ul>
                </div>
              )}
            </div>

            {issues.length > 0 && (
              <div>
                <p className="text-meta font-bold uppercase tracking-widest text-muted mb-3">
                  Detected Issues
                </p>
                <ul className="space-y-2">
                  {issues.map((issue, i) => (
                    <li
                      key={i}
                      className="flex items-start gap-2 text-[12px] text-muted-foreground"
                    >
                      <AlertTriangle
                        size={12}
                        className="text-warning shrink-0 mt-1"
                      />
                      {issue}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div>
            <div className="flex flex-wrap gap-2">
              {canHeal && (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={handleSelfHeal}
                  disabled={healing}
                >
                  {healing ? (
                    <RefreshCw size={14} className="animate-spin mr-2" />
                  ) : (
                    <Brain size={14} className="mr-2" />
                  )}
                  Self-Heal
                </Button>
              )}
              <Button
                variant="outline"
                size="sm"
                onClick={handleReindex}
                disabled={healing}
              >
                <RefreshCw size={14} className="mr-2" />
                Retry Index
              </Button>
              <Link href={`/repos/${repoId}/refresh-jobs`}>
                <Button variant="ghost" size="sm">
                  <FileText size={14} className="mr-2" />
                  View Logs
                </Button>
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
