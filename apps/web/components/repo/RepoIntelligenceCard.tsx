import { CopyButton } from "@/components/common/CopyButton";
import type { OverviewInsights } from "@/lib/types";

type Props = {
  insights: OverviewInsights | null;
  isLoading: boolean;
};

export function RepoIntelligenceCard({ insights, isLoading }: Props) {
  if (isLoading || !insights) return null;

  const hasData = insights.repoType || (insights.domainModules?.length ?? 0) > 0;
  if (!hasData) return null;

  const copyText = [
    insights.repoType && `Repository Type: ${insights.repoType}`,
    insights.architecturePattern && `Architecture: ${insights.architecturePattern}`,
    insights.domainModules?.length && `Domain Modules: ${insights.domainModules.map(m => m.name).join(", ")}`,
    insights.circularDeps?.length && `Circular Dependencies: ${insights.circularDeps.length} detected`,
    insights.godModules?.length && `God Modules: ${insights.godModules.map(m => m.file.split("/").pop()).join(", ")}`,
  ].filter(Boolean).join("\n");

  return (
    <div className="surface-flat rounded-[4px] p-5 space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
          Repository Intelligence
        </p>
        <CopyButton text={copyText} label="Copy" />
      </div>

      {/* Repo Type */}
      {insights.repoType && (
        <div className="flex items-center justify-between">
          <div>
            <p className="text-[11px] text-muted uppercase tracking-wide">Repository Type</p>
            <p className="text-[14px] font-semibold text-foreground">{insights.repoType}</p>
          </div>
          {insights.repoTypeConfidence != null && (
            <span className={`text-[10px] font-bold px-2 py-0.5 rounded border ${
              insights.repoTypeConfidence >= 70
                ? "border-success/30 text-success bg-success/5"
                : insights.repoTypeConfidence >= 40
                ? "border-warning/30 text-warning bg-warning/5"
                : "border-border/30 text-muted"
            }`}>
              {insights.repoTypeConfidence}%
            </span>
          )}
        </div>
      )}

      {/* Architecture Pattern */}
      {insights.architecturePattern && (
        <div className="flex items-center justify-between border-t border-border/20 pt-3">
          <div>
            <p className="text-[11px] text-muted uppercase tracking-wide">Architecture</p>
            <p className="text-[13px] font-medium text-foreground">{insights.architecturePattern}</p>
            {insights.architectureEvidence?.[0] && (
              <p className="text-[10px] text-muted/60 mt-0.5">{insights.architectureEvidence[0]}</p>
            )}
          </div>
          {insights.architecturePatternConfidence != null && (
            <span className="text-[10px] text-muted">{insights.architecturePatternConfidence}%</span>
          )}
        </div>
      )}

      {/* Domain Modules */}
      {(insights.domainModules?.length ?? 0) > 0 && (
        <div className="border-t border-border/20 pt-3">
          <p className="text-[11px] text-muted uppercase tracking-wide mb-2">Domain Modules</p>
          <div className="flex flex-wrap gap-1.5">
            {insights.domainModules!.map((mod, i) => (
              <span
                key={`dm-${i}`}
                className="text-[10px] px-2 py-0.5 rounded-full border border-info/20 bg-info/5 text-info/80"
                title={`Detection confidence: ${mod.confidence}%`}
              >
                {mod.name}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Risk Signals */}
      {((insights.circularDeps?.length ?? 0) > 0 || (insights.godModules?.length ?? 0) > 0) && (
        <div className="border-t border-border/20 pt-3 space-y-1.5">
          <p className="text-[11px] text-muted uppercase tracking-wide mb-1.5">Graph Risks</p>
          {insights.circularDeps?.slice(0, 2).map((cd, i) => (
            <div key={`cd-${i}`} className="flex items-start gap-2">
              <span className="text-[9px] font-bold px-1 py-0.5 rounded bg-critical/15 text-critical shrink-0 mt-0.5">CYCLE</span>
              <p className="text-[10px] font-mono text-muted/80 truncate">{cd.cycle}</p>
            </div>
          ))}
          {insights.godModules?.slice(0, 2).map((gm, i) => (
            <div key={`gm-${i}`} className="flex items-start gap-2">
              <span className="text-[9px] font-bold px-1 py-0.5 rounded bg-warning/15 text-warning shrink-0 mt-0.5">GOD</span>
              <p className="text-[10px] font-mono text-muted/80 truncate">{gm.file.split("/").pop()}</p>
              <p className="text-[10px] text-muted/50 shrink-0">{gm.inbound_deps} deps</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
