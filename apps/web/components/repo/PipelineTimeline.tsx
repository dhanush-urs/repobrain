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
  { id: "embed", label: "Embeddings" },
  { id: "finalize", label: "Finalize" },
];

function fmt(ms?: number | null): string | null {
  if (ms == null || ms <= 0) return null;
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

export function PipelineTimeline({ repoId }: { repoId: string }) {
  const [pipeline, setPipeline] = useState<PipelineState | null>(null);
  const [hidden, setHidden] = useState(false);

  useEffect(() => {
    let active = true;
    const fetch_ = async () => {
      try {
        const res = await fetch(`/api/v1/repos/${repoId}/pipeline`);
        if (res.ok) {
          const data = await res.json();
          if (active) setPipeline(data);
        }
      } catch {}
    };
    fetch_();
    const id = setInterval(fetch_, 3000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [repoId]);

  if (!pipeline) return null;

  // Auto-hide once everything is complete and there's no error
  const allDone = STAGES.filter((s) => s.id !== "init").every(
    (s) => pipeline.stage_metrics?.[s.id]
  );
  const hasError = !!pipeline.failure_reason || !!pipeline.degraded_reason;

  // Collapse-able: hidden when all done and no errors (user can re-open)
  if (hidden && allDone && !hasError)
    return (
      <button
        onClick={() => setHidden(false)}
        className="text-[10px] text-[#71717A] hover:text-[#A1A1AA] transition-colors px-1"
      >
        Show ingestion pipeline ↓
      </button>
    );

  const getStageStatus = (stageId: string) => {
    if (pipeline.stage_metrics?.[stageId]) return "completed";
    if (pipeline.current_stage === stageId) {
      if (
        pipeline.stage_status === "failed" ||
        pipeline.stage_status === "degraded"
      )
        return "failed";
      return "running";
    }
    const currentIndex = STAGES.findIndex(
      (s) => s.id === pipeline.current_stage
    );
    const thisIndex = STAGES.findIndex((s) => s.id === stageId);
    return thisIndex < currentIndex ? "completed" : "pending";
  };

  return (
    <div className="surface-flat rounded-lg px-4 py-3">
      {/* Header row */}
      <div className="flex items-center justify-between mb-3">
        <span className="text-[9px] font-bold uppercase tracking-widest text-[#71717A]">
          Distributed Ingestion Pipeline
        </span>
        {allDone && !hasError && (
          <button
            onClick={() => setHidden(true)}
            className="text-[9px] text-[#71717A] hover:text-[#A1A1AA] transition-colors"
          >
            hide ↑
          </button>
        )}
      </div>

      {/* Stage track */}
      <div className="relative flex items-start justify-between">
        {/* Connecting bar — sits at icon center height */}
        <div className="absolute left-0 right-0 top-[9px] h-px bg-[#1C1C1F] z-0" />

        {STAGES.map((stage) => {
          const status = getStageStatus(stage.id);
          const metrics = pipeline.stage_metrics?.[stage.id];
          const duration = fmt(metrics?.duration_ms);

          return (
            <div
              key={stage.id}
              className="relative z-10 flex flex-col items-center gap-1 bg-[#111113] px-1"
              style={{ minWidth: 60 }}
            >
              {/* Icon */}
              {status === "completed" ? (
                <CheckCircle2 size={18} className="text-[#22C55E]" />
              ) : status === "running" ? (
                <Loader2 size={18} className="text-[#3B82F6] animate-spin" />
              ) : status === "failed" ? (
                <AlertCircle size={18} className="text-[#EF4444]" />
              ) : (
                <Circle size={18} className="text-[#1C1C1F]" />
              )}

              {/* Label */}
              <span
                className={`text-[9px] text-center leading-tight whitespace-nowrap ${
                  status === "completed"
                    ? "text-[#A1A1AA]"
                    : status === "running"
                      ? "text-[#3B82F6]"
                      : status === "failed"
                        ? "text-[#EF4444]"
                        : "text-[#3A3A3F]"
                }`}
              >
                {stage.label}
              </span>

              {/* Duration — only for completed or running */}
              {duration ? (
                <span className="text-[9px] font-mono text-[#71717A]">
                  {duration}
                </span>
              ) : status === "running" ? (
                <div className="flex flex-col items-center">
                  <span className="text-[9px] font-mono text-[#3B82F6] animate-pulse">
                    …
                  </span>
                  {metrics?.progress_msg && (
                    <span className="text-[8px] text-[#3B82F6]/80 text-center leading-none mt-1 whitespace-nowrap">
                      {metrics.progress_msg}
                    </span>
                  )}
                </div>
              ) : (
                <span className="text-[9px] text-transparent select-none">
                  —
                </span>
              )}
            </div>
          );
        })}
      </div>

      {/* Error banner */}
      {hasError && (
        <div className="mt-3 px-2.5 py-1.5 rounded bg-[#EF4444]/10 border border-[#EF4444]/20 text-[10px] text-[#EF4444]">
          <strong>Error:</strong>{" "}
          {pipeline.failure_reason || pipeline.degraded_reason}
        </div>
      )}
    </div>
  );
}
