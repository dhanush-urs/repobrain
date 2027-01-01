"use client";

import { Activity, Clock, Cpu, Database, Network } from "lucide-react";
import type { Repository } from "@/lib/types";

function MetricCard({
  label,
  value,
  unit,
  icon: Icon,
  highlight = false,
}: {
  label: string;
  value: string | number;
  unit?: string;
  icon: any;
  highlight?: boolean;
}) {
  return (
    <div
      className={`surface-flat p-4 flex flex-col gap-2 ${highlight ? "border-success/30 bg-success/5" : ""}`}
    >
      <div className="flex items-center gap-2 text-muted-foreground text-[12px]">
        <Icon size={14} />
        <span className="uppercase tracking-widest font-bold">{label}</span>
      </div>
      <div className="flex items-baseline gap-1 mt-1">
        <span className="text-xl font-bold font-mono tracking-tight">
          {value}
        </span>
        {unit && (
          <span className="text-xs text-muted-foreground ml-1">{unit}</span>
        )}
      </div>
    </div>
  );
}

export function RepoObservabilityDashboard({ repo }: { repo: Repository }) {
  const hasDiagnostics =
    repo.indexing_duration_sec != null ||
    repo.file_count_processed != null ||
    repo.memory_peak_mb != null ||
    repo.parser_language != null;

  if (!hasDiagnostics) return null;

  return (
    <div className="space-y-4">
      <h2 className="text-section flex items-center gap-2">
        <Activity className="h-4 w-4 text-muted" />
        Indexing Observability & Diagnostics
      </h2>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {repo.indexing_duration_sec != null && (
          <MetricCard
            label="Duration"
            value={
              repo.indexing_duration_sec < 60
                ? repo.indexing_duration_sec.toFixed(1)
                : (repo.indexing_duration_sec / 60).toFixed(1)
            }
            unit={repo.indexing_duration_sec < 60 ? "sec" : "min"}
            icon={Clock}
          />
        )}
        {repo.memory_peak_mb != null && (
          <MetricCard
            label="Peak Memory"
            value={repo.memory_peak_mb.toFixed(0)}
            unit="MB"
            icon={Cpu}
          />
        )}
        {repo.file_count_processed != null && (
          <MetricCard
            label="Files Processed"
            value={repo.file_count_processed}
            icon={Database}
            highlight={repo.file_count_processed > 0}
          />
        )}
        {repo.parser_language != null && (
          <MetricCard
            label="Parser Language"
            value={repo.parser_language}
            icon={Network}
          />
        )}
      </div>
    </div>
  );
}
