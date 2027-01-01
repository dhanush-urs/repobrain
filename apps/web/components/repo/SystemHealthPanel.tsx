"use client";

import { useEffect, useState } from "react";
import { getSystemHealth, type SystemHealthReport } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  Activity,
  GitBranch,
  Workflow,
  FileCode,
  TestTube2,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Info,
  ChevronDown,
  ChevronRight,
} from "lucide-react";

type Props = {
  repoId: string;
  initialHealth?: SystemHealthReport | null;
  className?: string;
  defaultOpen?: boolean;
};

type SignalLevel = "good" | "warn" | "bad" | "unknown";

function levelColor(level: SignalLevel) {
  return {
    good: "text-success",
    warn: "text-warning",
    bad: "text-critical",
    unknown: "text-muted",
  }[level];
}

function levelIcon(level: SignalLevel) {
  const cls = `h-3.5 w-3.5 shrink-0 ${levelColor(level)}`;
  if (level === "good") return <CheckCircle2 className={cls} />;
  if (level === "bad") return <XCircle className={cls} />;
  if (level === "warn") return <AlertTriangle className={cls} />;
  return <Info className={cls} />;
}

function HealthRow({
  icon,
  label,
  value,
  level,
  detail,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  level: SignalLevel;
  detail?: string;
}) {
  return (
    <div className="flex items-start gap-3 py-3 border-b border-border last:border-0">
      <span className="text-muted shrink-0 mt-0.5">{icon}</span>
      <div className="flex-1 min-w-0">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[13px] text-muted-foreground">{label}</span>
          <span
            className={cn(
              "text-[13px] font-bold tabular-nums shrink-0",
              levelColor(level)
            )}
          >
            {value}
          </span>
        </div>
        {detail && (
          <p className="text-meta opacity-70 mt-1 leading-relaxed">{detail}</p>
        )}
      </div>
      {levelIcon(level)}
    </div>
  );
}

function ScoreBar({ score, color }: { score: number; color: string }) {
  const barColor =
    color === "green"
      ? "bg-success"
      : color === "yellow"
        ? "bg-warning"
        : "bg-critical";
  return (
    <div className="flex items-center gap-3">
      <div className="flex-1 h-1.5 rounded bg-accent overflow-hidden">
        <div
          className={cn("h-full transition-all duration-700", barColor)}
          style={{ width: `${Math.max(2, score)}%` }}
        />
      </div>
      <span
        className={cn(
          "text-[12px] font-bold tabular-nums",
          color === "green"
            ? "text-success"
            : color === "yellow"
              ? "text-warning"
              : "text-critical"
        )}
      >
        {score}
      </span>
    </div>
  );
}

export function SystemHealthPanel({
  repoId,
  initialHealth,
  className,
  defaultOpen = false,
}: Props) {
  const [health, setHealth] = useState<SystemHealthReport | null>(
    initialHealth ?? null
  );
  const [loading, setLoading] = useState(!initialHealth);
  const [open, setOpen] = useState(defaultOpen);

  useEffect(() => {
    if (initialHealth) return;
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
  }, [repoId, initialHealth]);

  const signals = health?.signals ?? {};

  const graphLevel: SignalLevel =
    (signals.edge_count ?? 0) === 0
      ? "bad"
      : (signals.graph_density ?? 0) < 0.15
        ? "warn"
        : "good";

  const flowLevel: SignalLevel =
    (signals.flow_confidence ?? 0) === 0
      ? "unknown"
      : (signals.flow_confidence ?? 0) >= 0.7
        ? "good"
        : (signals.flow_confidence ?? 0) >= 0.45
          ? "warn"
          : "bad";

  const indexLevel: SignalLevel =
    (signals.file_count ?? 0) === 0
      ? "bad"
      : (signals.chunk_count ?? 0) === 0
        ? "warn"
        : "good";

  const testLevel: SignalLevel =
    (signals.test_count ?? 0) === 0
      ? "bad"
      : (signals.test_ratio ?? 0) < 0.1
        ? "warn"
        : "good";

  const truthfulStatus = signals.truthful_status ?? "unknown";
  const statusColor =
    truthfulStatus === "ready"
      ? "text-success border-success/20 bg-success/5"
      : truthfulStatus === "degraded"
        ? "text-warning border-warning/20 bg-warning/5"
        : truthfulStatus === "incomplete"
          ? "text-critical border-critical/20 bg-critical/5"
          : "text-muted border-border bg-accent";

  return (
    <div className={cn("surface-flat overflow-hidden", className)}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-6 py-4 hover:bg-accent/50 transition-minimal"
      >
        <div className="flex items-center gap-4">
          <Activity className="h-4 w-4 text-info" />
          <span className="text-section">System Health</span>
          {health && !loading && (
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-bold uppercase",
                statusColor
              )}
            >
              {truthfulStatus}
            </span>
          )}
          {loading && (
            <RefreshCw className="h-3.5 w-3.5 text-muted animate-spin" />
          )}
        </div>
        <div className="flex items-center gap-4">
          {health && !loading && (
            <div className="flex items-center gap-2 w-32">
              <ScoreBar
                score={health.health_score}
                color={health.health_color}
              />
            </div>
          )}
          {open ? (
            <ChevronDown size={16} className="text-muted" />
          ) : (
            <ChevronRight size={16} className="text-muted" />
          )}
        </div>
      </button>

      {open && (
        <div className="px-6 pb-6 border-t border-border">
          {loading && (
            <div className="py-12 text-center text-meta text-muted">
              <RefreshCw className="inline h-4 w-4 animate-spin mr-2" />
              Computing health metrics…
            </div>
          )}

          {health && !loading && (
            <div className="mt-6 space-y-6">
              <p className="text-body italic border-l-2 border-info/30 pl-4 py-1">
                {health.jarvis_message}
              </p>

              <div className="surface-flat bg-accent/10 px-4 py-1">
                <HealthRow
                  icon={<GitBranch size={14} />}
                  label="Graph Health"
                  value={
                    (signals.edge_count ?? 0) === 0
                      ? "Empty"
                      : `${Math.round((signals.graph_density ?? 0) * 100)}% density`
                  }
                  level={graphLevel}
                  detail={
                    graphLevel === "bad" ? "Re-index to build graph" : undefined
                  }
                />
                <HealthRow
                  icon={<Workflow size={14} />}
                  label="Flow Confidence"
                  value={
                    (signals.flow_confidence ?? 0) === 0
                      ? "Unknown"
                      : `${Math.round((signals.flow_confidence ?? 0) * 100)}%`
                  }
                  level={flowLevel}
                />
                <HealthRow
                  icon={<FileCode size={14} />}
                  label="Index Status"
                  value={`${signals.file_count ?? 0} files`}
                  level={indexLevel}
                />
                <HealthRow
                  icon={<TestTube2 size={14} />}
                  label="Test Coverage"
                  value={`${Math.round((signals.test_ratio ?? 0) * 100)}%`}
                  level={testLevel}
                />
              </div>

              <div className="flex items-center justify-between text-meta opacity-60">
                <span>Metric grounded in repository telemetry</span>
                <span className="font-bold uppercase tracking-widest">
                  {health.health_label}
                </span>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
