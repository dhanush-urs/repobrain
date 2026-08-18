"use client";

import { useState, useCallback, memo } from "react";
import { Check, Copy, Eye, EyeOff } from "lucide-react";
import { Skeleton } from "@/components/common/Skeleton";

type TechItem = {
  name: string;
  confidence: number;
  evidence: string[];
};

type Props = {
  /**
   * undefined → loading (show skeleton)
   * null / {}  → no data (do not render)
   */
  stack: Record<string, TechItem[]> | undefined | null;
  analysisConfidence?: "HIGH" | "MEDIUM" | "LOW" | null;
  framework_state?: any;
};

// ── Confidence label tier ─────────────────────────────────────────────────────
// Raw confidence is 0.0–1.0 ratio from the backend.
function confLabel(raw: number): { label: string; cls: string } {
  const pct = raw > 1 ? raw : raw * 100;
  if (pct >= 80) return { label: "CONFIRMED",       cls: "text-[#22C55E]" };
  if (pct >= 50) return { label: "HIGH CONFIDENCE", cls: "text-[#3B82F6]" };
  if (pct >= 25) return { label: "INFERRED",        cls: "text-[#F59E0B]" };
  return { label: "LOW SIGNAL", cls: "text-[#71717A]" };
}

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
    const text = `${category}:\n${techs.map((t) => t.name).join("\n")}`;
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  }, [category, techs]);

  return (
    <div className="surface-flat p-3.5 rounded-[4px] relative">
      {/* Copy button */}
      <button
        type="button"
        onClick={handleCopy}
        aria-label={`Copy ${category} stack`}
        className="absolute top-2.5 right-2.5 p-1 rounded hover:bg-white/[0.05] transition-all duration-120 focus:outline-none"
      >
        {copied ? (
          <Check size={11} className="text-[#22C55E]" />
        ) : (
          <Copy size={11} className="text-[#71717A]" />
        )}
      </button>

      {/* Category label */}
      <div className="text-[9px] font-bold uppercase tracking-widest text-[#71717A] mb-3 pr-6">
        {category}
      </div>

      <ul className="space-y-2.5">
        {techs.map((tech) => {
          const cl = confLabel(tech.confidence);
          return (
            <li key={tech.name} className="flex flex-col gap-0.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[12px] text-[#EDEDED] font-semibold leading-snug truncate">
                  {tech.name}
                </span>
                <span className={`text-[9px] font-bold shrink-0 ${cl.cls}`}>
                  {cl.label}
                </span>
              </div>

              {/* Evidence — only shown in audit mode */}
              {showAudit && tech.evidence && tech.evidence.length > 0 && (
                <div className="mt-0.5 pl-2 border-l border-[#1C1C1F] space-y-0.5">
                  {tech.evidence.map((ev, i) => (
                    <div
                      key={i}
                      className="text-[9px] text-[#71717A]/70 leading-tight font-mono break-words"
                    >
                      ✓ {ev}
                    </div>
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export const StackDetectionSection = memo(function StackDetectionSection({
  stack,
  analysisConfidence,
  framework_state,
}: Props) {
  const [showAudit, setShowAudit] = useState(false);

  if (stack === undefined) {
    return (
      <div className="space-y-3">
        <div className="text-[9px] font-bold uppercase tracking-widest text-[#71717A]">
          Smart Stack Detection
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Skeleton className="h-24 w-full rounded-[4px]" />
          <Skeleton className="h-24 w-full rounded-[4px]" />
          <Skeleton className="h-24 w-full rounded-[4px]" />
        </div>
      </div>
    );
  }

  if (!stack || Object.keys(stack).length === 0) return null;

  return (
    <div className="space-y-3">
      {/* Header row */}
      <div className="flex items-center justify-between">
        <div className="text-[9px] font-bold uppercase tracking-widest text-[#71717A]">
          Smart Stack Detection
        </div>

        <div className="flex items-center gap-2">
          {/* Detection state badge */}
          {framework_state && (
            <span
              className={`px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-widest ${
                framework_state.locked
                  ? "bg-[#22C55E]/10 text-[#22C55E]"
                  : "bg-[#F59E0B]/10 text-[#F59E0B]"
              }`}
            >
              {framework_state.locked ? "Locked" : "Provisional"}
            </span>
          )}

          {/* Audit toggle — visible in all environments */}
          <button
            onClick={() => setShowAudit(!showAudit)}
            className={`flex items-center gap-1 px-2 py-0.5 rounded text-[9px] font-bold uppercase tracking-widest transition-all duration-120 border ${
              showAudit
                ? "bg-[#3B82F6]/10 text-[#3B82F6] border-[#3B82F6]/20"
                : "text-[#71717A] hover:text-[#A1A1AA] border-transparent hover:border-[#1C1C1F]"
            }`}
            title="Toggle evidence audit"
          >
            {showAudit ? <EyeOff size={10} /> : <Eye size={10} />}
            Audit
          </button>
        </div>
      </div>

      {/* Category grid */}
      <div className="grid gap-3 sm:grid-cols-2">
        {Object.entries(stack).map(([category, techs]) =>
          techs.length > 0 ? (
            <CategoryBlock
              key={category}
              category={category}
              techs={techs}
              showAudit={showAudit}
            />
          ) : null
        )}
      </div>
    </div>
  );
});
