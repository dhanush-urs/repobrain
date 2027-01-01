import { CopyButton } from "@/components/common/CopyButton";
import type { OverviewInsights } from "@/lib/types";

type Props = {
  insights: OverviewInsights | null;
  isLoading: boolean;
};

// ── Confidence label tier ─────────────────────────────────────────────────────
// Replaces raw "38%" with human-readable quality labels.
// Numeric input is 0–100 (confidence_pct) or 0.0–1.0 (ratio).
function confidenceLabel(raw: number | null | undefined): {
  label: string;
  cls: string;
} | null {
  if (raw == null) return null;
  // Normalise: values ≤ 1.0 are ratios, values > 1 are already 0–100
  const pct = raw > 1 ? raw : raw * 100;
  if (pct >= 80)
    return {
      label: "CONFIRMED",
      cls: "text-[#22C55E] bg-[#22C55E]/5 border-[#22C55E]/20",
    };
  if (pct >= 50)
    return {
      label: "HIGH CONFIDENCE",
      cls: "text-[#3B82F6] bg-[#3B82F6]/5 border-[#3B82F6]/20",
    };
  if (pct >= 30)
    return {
      label: "INFERRED",
      cls: "text-[#F59E0B] bg-[#F59E0B]/5 border-[#F59E0B]/20",
    };
  return null; // < 30% — not worth showing
}

export function RepoIntelligenceCard({ insights, isLoading }: Props) {
  if (isLoading || !insights) return null;

  const hasData =
    insights.repoType ||
    insights.architecturePattern ||
    (insights.domainModules?.length ?? 0) > 0;
  if (!hasData) return null;

  const copyText = [
    insights.repoType && `Repository Type: ${insights.repoType}`,
    insights.architecturePattern &&
      `Architecture: ${insights.architecturePattern}`,
    insights.domainModules?.length &&
      `Domain Modules: ${insights.domainModules.map((m) => m.name).join(", ")}`,
    insights.circularDeps?.length &&
      `Circular Dependencies: ${insights.circularDeps.length} detected`,
    insights.godModules?.length &&
      `God Modules: ${insights.godModules.map((m) => m.file.split("/").pop()).join(", ")}`,
  ]
    .filter(Boolean)
    .join("\n");

  const repoTypeConf = confidenceLabel(insights.repoTypeConfidence);
  const archConf = confidenceLabel(insights.architecturePatternConfidence);

  return (
    <div className="surface-flat rounded-lg p-4 space-y-3 h-full">
      {/* Header */}
      <div className="flex items-center justify-between">
        <p className="text-[9px] font-bold uppercase tracking-widest text-[#71717A]">
          Repository Intelligence
        </p>
        <CopyButton text={copyText} label="Copy" />
      </div>

      {/* Repository Type */}
      {insights.repoType && (
        <div>
          <p className="text-[10px] text-[#71717A] uppercase tracking-wide mb-0.5">
            Repository Type
          </p>
          <div className="flex items-center justify-between gap-2">
            <p className="text-[13px] font-semibold text-[#EDEDED] leading-snug">
              {insights.repoType}
            </p>
            {repoTypeConf && (
              <span
                className={`shrink-0 text-[9px] font-bold px-1.5 py-0.5 rounded border ${repoTypeConf.cls}`}
              >
                {repoTypeConf.label}
              </span>
            )}
          </div>
        </div>
      )}

      {/* Architecture Pattern */}
      {insights.architecturePattern && (
        <div className="border-t border-[#1C1C1F] pt-3">
          <p className="text-[10px] text-[#71717A] uppercase tracking-wide mb-0.5">
            Architecture
          </p>
          <div className="flex items-center justify-between gap-2">
            <p className="text-[12px] font-medium text-[#EDEDED]">
              {insights.architecturePattern}
            </p>
            {archConf && (
              <span
                className={`shrink-0 text-[9px] font-bold px-1.5 py-0.5 rounded border ${archConf.cls}`}
              >
                {archConf.label}
              </span>
            )}
          </div>

          {/* Evidence file chips */}
          {(insights.architectureEvidence?.length ?? 0) > 0 && (
            <div className="flex flex-wrap gap-1 mt-1.5">
              {insights.architectureEvidence!.slice(0, 4).map((ev, i) => (
                <span
                  key={i}
                  className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-white/[0.03] border border-[#1C1C1F] text-[#71717A]"
                >
                  {ev}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Domain Modules */}
      {(insights.domainModules?.length ?? 0) > 0 && (
        <div className="border-t border-[#1C1C1F] pt-3">
          <p className="text-[10px] text-[#71717A] uppercase tracking-wide mb-1.5">
            Domain Modules
          </p>
          <div className="flex flex-wrap gap-1">
            {insights.domainModules!.map((mod, i) => (
              <span
                key={`dm-${i}`}
                className="text-[10px] px-2 py-0.5 rounded-full border border-[#3B82F6]/20 bg-[#3B82F6]/5 text-[#3B82F6]/80"
                title={`Detection confidence: ${mod.confidence}%`}
              >
                {mod.name}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Graph Risk Signals */}
      {((insights.circularDeps?.length ?? 0) > 0 ||
        (insights.godModules?.length ?? 0) > 0) && (
        <div className="border-t border-[#1C1C1F] pt-3 space-y-1.5">
          <p className="text-[10px] text-[#71717A] uppercase tracking-wide">
            Graph Risks
          </p>
          {insights.circularDeps?.slice(0, 2).map((cd, i) => (
            <div key={`cd-${i}`} className="flex items-start gap-2">
              <span className="text-[8px] font-bold px-1 py-0.5 rounded bg-[#EF4444]/15 text-[#EF4444] shrink-0 mt-0.5">
                CYCLE
              </span>
              <p className="text-[10px] font-mono text-[#71717A] truncate">
                {cd.cycle}
              </p>
            </div>
          ))}
          {insights.godModules?.slice(0, 2).map((gm, i) => (
            <div key={`gm-${i}`} className="flex items-start gap-2">
              <span className="text-[8px] font-bold px-1 py-0.5 rounded bg-[#F59E0B]/15 text-[#F59E0B] shrink-0 mt-0.5">
                GOD
              </span>
              <p className="text-[10px] font-mono text-[#71717A] truncate">
                {gm.file.split("/").pop()}
              </p>
              <p className="text-[10px] text-[#71717A]/50 shrink-0">
                {gm.inbound_deps} deps
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
