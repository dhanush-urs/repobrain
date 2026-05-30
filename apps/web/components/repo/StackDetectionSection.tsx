"use client";

import { useState, useCallback, memo } from "react";
import { Check, Copy, Bug } from "lucide-react";
import { Skeleton } from "@/components/common/Skeleton";

type TechItem = {
  name: string;
  confidence: number;
  evidence: string[];
};

type Props = {
  /**
   * undefined → loading (show skeleton)
   * null      → failed/unavailable (do not render)
   * {}        → valid empty repo (do not render)
   * entries   → render stack categories
   */
  stack: Record<string, TechItem[]> | undefined | null;
  analysisConfidence?: "HIGH" | "MEDIUM" | "LOW" | null;
  framework_state?: any;
};

function CategoryBlock({
  category,
  techs,
  showAudit,
}: {
  category: string;
  techs: TechItem[];
  showAudit: boolean;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = useCallback(() => {
    const text = `${category}:\n${techs.map(t => t.name).join("\n")}`;
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  }, [category, techs]);

  return (
    <div className="surface-flat p-4 rounded-[4px] relative">
      {/* Copy button */}
      <button
        type="button"
        onClick={handleCopy}
        aria-label={`Copy ${category} stack`}
        className="absolute top-3 right-3 p-1.5 rounded hover:bg-accent/60 transition-minimal focus:outline-none focus:ring-2 focus:ring-info focus:ring-offset-1 focus:ring-offset-transparent"
      >
        {copied ? (
          <Check size={13} className="text-success" aria-hidden="true" />
        ) : (
          <Copy size={13} className="text-muted" aria-hidden="true" />
        )}
        <span className="sr-only">{copied ? "Copied" : `Copy ${category} stack`}</span>
      </button>

      {/* Category label */}
      <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-3 pr-8">
        {category}
      </div>

      <ul className="space-y-3 mt-1">
        {techs.map((tech) => (
          <li key={tech.name} className="flex flex-col">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[13px] text-foreground font-semibold leading-snug">
                {tech.name}
              </span>
              <span className="text-[10px] font-mono font-medium text-tertiary">
                {tech.confidence >= 0.01
                  ? `${(tech.confidence * 100).toFixed(0)}%`
                  : tech.confidence > 0
                  ? "<1%"
                  : "—"}
              </span>
            </div>
            {showAudit && tech.evidence && tech.evidence.length > 0 && (
              <div className="mt-1 pl-2 border-l-2 border-accent/40 space-y-1">
                {tech.evidence.map((ev, i) => (
                  <div key={i} className="text-[10px] text-muted/70 leading-tight font-mono break-words">
                    {ev}
                  </div>
                ))}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

export const StackDetectionSection = memo(function StackDetectionSection({ stack, analysisConfidence, framework_state }: Props) {
  const [showAudit, setShowAudit] = useState(false);

  // Loading state
  if (stack === undefined) {
    return (
      <div className="space-y-4">
        <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
          Smart Stack Detection
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Skeleton className="h-28 w-full rounded-[4px]" />
          <Skeleton className="h-28 w-full rounded-[4px]" />
          <Skeleton className="h-28 w-full rounded-[4px]" />
        </div>
      </div>
    );
  }

  // Empty state
  if (!stack || Object.keys(stack).length === 0) {
    return null;
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
          Smart Stack Detection
        </div>
        {/* Dev-only audit toggle and confidence badge */}
        <div className="flex items-center gap-2">
          {framework_state && (
            <span className={`px-2 py-1 rounded text-[10px] font-bold uppercase tracking-widest ${
              framework_state.locked ? "bg-success/10 text-success" : "bg-warning/10 text-warning"
            }`}>
              {framework_state.locked ? "Locked Detection" : "Provisional Detection"}
            </span>
          )}
          {process.env.NODE_ENV === "development" && (
            <div className="flex items-center gap-2">
              {analysisConfidence && showAudit && (
                <span className={`px-2 py-1 rounded text-[10px] font-bold uppercase tracking-widest ${
                  analysisConfidence === "HIGH" ? "bg-success/10 text-success" :
                  analysisConfidence === "MEDIUM" ? "bg-warning/10 text-warning" :
                  "bg-destructive/10 text-destructive"
                }`}>
                  {analysisConfidence} CONFIDENCE
                </span>
              )}
              <button
                onClick={() => setShowAudit(!showAudit)}
                className={`flex items-center gap-1.5 px-2 py-1 rounded text-[10px] font-bold uppercase tracking-widest transition-minimal ${
                  showAudit ? "bg-info/20 text-info" : "text-tertiary hover:bg-accent/50 hover:text-foreground"
                }`}
                title="Toggle Intelligence Audit Log"
              >
                <Bug size={12} />
                Audit
              </button>
            </div>
          )}
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {Object.entries(stack).map(([category, techs]) =>
          techs.length > 0 ? (
            <CategoryBlock key={category} category={category} techs={techs} showAudit={showAudit} />
          ) : null
        )}
      </div>
    </div>
  );
});
