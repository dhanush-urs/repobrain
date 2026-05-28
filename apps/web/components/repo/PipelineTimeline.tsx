"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Circle, Loader2, AlertCircle } from "lucide-react";

type PipelineState = {
  id: string;
  current_stage: string;
  stage_status: string;
  stage_metrics: Record<string, any>;
  failure_reason?: string;
  degraded_reason?: string;
};

const STAGES = [
  { id: "init", label: "Queued" },
  { id: "clone", label: "Clone & Scan" },
  { id: "parse", label: "AST Discovery" },
  { id: "semantic", label: "Semantic Enrichment" },
  { id: "graph", label: "Graph Generation" },
  { id: "finalize", label: "Finalize" },
];

export function PipelineTimeline({ repoId }: { repoId: string }) {
  const [pipeline, setPipeline] = useState<PipelineState | null>(null);

  useEffect(() => {
    let active = true;
    const fetchPipeline = async () => {
      try {
        const res = await fetch(`/api/v1/repos/${repoId}/pipeline`);
        if (res.ok) {
          const data = await res.json();
          if (active) setPipeline(data);
        }
      } catch (e) {
        console.error("Failed to fetch pipeline state", e);
      }
    };
    
    fetchPipeline();
    const interval = setInterval(fetchPipeline, 2000);
    return () => { active = false; clearInterval(interval); };
  }, [repoId]);

  if (!pipeline) return null;

  const getStageStatus = (stageId: string) => {
    if (pipeline.stage_metrics?.[stageId]) return "completed";
    if (pipeline.current_stage === stageId) {
      if (pipeline.stage_status === "failed" || pipeline.stage_status === "degraded") return "failed";
      return "running";
    }
    const currentIndex = STAGES.findIndex(s => s.id === pipeline.current_stage);
    const thisIndex = STAGES.findIndex(s => s.id === stageId);
    return thisIndex < currentIndex ? "completed" : "pending";
  };

  return (
    <div className="bg-card border border-border/50 rounded-lg p-4 my-4">
      <h3 className="text-sm font-medium mb-3 text-muted">Distributed Ingestion Pipeline</h3>
      <div className="flex justify-between items-center relative">
        <div className="absolute left-0 right-0 top-1/2 h-0.5 bg-border -z-10 -translate-y-1/2"></div>
        {STAGES.map((stage, idx) => {
          const status = getStageStatus(stage.id);
          const metrics = pipeline.stage_metrics?.[stage.id];
          const duration = metrics?.duration_ms ? `${(metrics.duration_ms / 1000).toFixed(1)}s` : null;

          let Icon = Circle;
          let colorClass = "text-muted-foreground bg-card border-border";
          if (status === "completed") {
            Icon = CheckCircle2;
            colorClass = "text-success bg-card border-card";
          } else if (status === "running") {
            Icon = Loader2;
            colorClass = "text-info bg-card animate-spin";
          } else if (status === "failed") {
            Icon = AlertCircle;
            colorClass = "text-error bg-card border-card";
          }

          return (
            <div key={stage.id} className="flex flex-col items-center gap-1 z-10 bg-card px-2">
              <Icon size={18} className={colorClass} />
              <div className="text-[10px] font-mono whitespace-nowrap">{stage.label}</div>
              {duration && <div className="text-[10px] text-muted-foreground">{duration}</div>}
            </div>
          );
        })}
      </div>
      {(pipeline.failure_reason || pipeline.degraded_reason) && (
        <div className="mt-4 p-2 bg-error/10 text-error text-xs rounded border border-error/20">
          <strong>Degraded/Failed:</strong> {pipeline.failure_reason || pipeline.degraded_reason}
        </div>
      )}
    </div>
  );
}
