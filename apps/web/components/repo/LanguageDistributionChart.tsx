"use client";

import React, { useState, useEffect } from "react";
import { Skeleton } from "@/components/common/Skeleton";

type LanguageEntry = { name: string; count: number; scaledCount?: number };

type Props = {
  languages: LanguageEntry[] | undefined | null;
};

// Standard GitHub-like colors for common languages
const LANG_COLORS: Record<string, string> = {
  "TypeScript": "#3178c6",
  "JavaScript": "#f1e05a",
  "Python": "#3572A5",
  "Go": "#00ADD8",
  "Rust": "#dea584",
  "Java": "#b07219",
  "C++": "#f34b7d",
  "C": "#555555",
  "C#": "#178600",
  "PHP": "#4F5D95",
  "Ruby": "#701516",
  "HTML": "#e34c26",
  "CSS": "#563d7c",
  "Shell": "#89e051",
  "Vue": "#41b883",
  "Svelte": "#ff3e00",
  "Dockerfile": "#384d54",
  "Docker": "#384d54",
  "YAML": "#cb171e",
  "Kubernetes YAML": "#326ce5",
  "Helm": "#0f1689",
  "Terraform/HCL": "#5c4ee5",
  "JSON": "#292929",
  "Other": "#858585"
};

const getLangColor = (name: string) => LANG_COLORS[name] || "#858585";

type TooltipState = {
  label: string;
  count: number;
  percent: number;
  clientX: number;
  clientY: number;
} | null;

export const LanguageDistributionChart = React.memo(function LanguageDistributionChart({ languages }: Props) {
  const [tooltip, setTooltip] = useState<TooltipState>(null);

  useEffect(() => {
    const clear = () => setTooltip(null);
    document.addEventListener("mouseleave", clear);
    return () => document.removeEventListener("mouseleave", clear);
  }, []);

  if (languages === undefined) {
    return (
      <div className="surface-flat rounded-[4px] p-5">
        <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-4">
          Language Distribution
        </p>
        <Skeleton className="h-3 w-full rounded-full mb-4" />
        <div className="flex gap-4">
          <Skeleton className="h-2 w-16" />
          <Skeleton className="h-2 w-16" />
          <Skeleton className="h-2 w-16" />
        </div>
      </div>
    );
  }

  if (!languages || languages.length === 0) {
    return (
      <div className="surface-flat rounded-[4px] p-5">
        <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-3">
          Language Distribution
        </p>
        <p className="text-meta text-muted">No language data yet — available after indexing.</p>
      </div>
    );
  }

  // Calculate total safely
  const totalCount = languages.reduce((sum, l) => sum + (l.count || 0), 0);

  // Process languages: top 5, rest into Other
  const sorted = [...languages].sort((a, b) => (b.count || 0) - (a.count || 0));
  const topLangs = sorted.slice(0, 5);
  const remaining = sorted.slice(5);
  
  const displayLangs = [...topLangs];
  if (remaining.length > 0) {
    const otherCount = remaining.reduce((sum, l) => sum + (l.count || 0), 0);
    const existingOther = displayLangs.find(l => l.name === "Other");
    if (existingOther) {
      existingOther.count += otherCount;
    } else {
      displayLangs.push({ name: "Other", count: otherCount });
    }
  }

  return (
    <div className="surface-flat rounded-[4px] p-5 relative">
      <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-4">
        Language Distribution
      </p>

      {/* Tooltip */}
      {tooltip && (
        <div
          className="pointer-events-none"
          style={{
            position: "fixed",
            left: tooltip.clientX,
            top: tooltip.clientY - 48,
            transform: "translateX(-50%)",
            zIndex: 9999,
          }}
        >
          <div
            className="rounded-[4px] px-3 py-1.5 whitespace-nowrap"
            style={{
              background: "#18181B",
              border: "1px solid #2C2C2F",
              boxShadow: "0 4px 16px rgba(0,0,0,0.55)",
            }}
          >
            <p className="text-[11px] font-semibold text-foreground leading-tight">
              {tooltip.label}
              <span className="mx-1.5 opacity-40">·</span>
              <span className="text-secondary">{tooltip.count.toLocaleString()}</span> files
              <span className="mx-1.5 opacity-40">·</span>
              <span className="text-muted">
                {tooltip.percent > 0 && tooltip.percent < 1 ? "< 1%" : `${tooltip.percent.toFixed(1)}%`}
              </span>
            </p>
          </div>
          <div className="flex justify-center mt-[-1px]">
            <div
              className="w-0 h-0"
              style={{
                borderLeft: "5px solid transparent",
                borderRight: "5px solid transparent",
                borderTop: "5px solid #2C2C2F",
              }}
            />
          </div>
        </div>
      )}

      {/* Horizontal Bar Container */}
      <div className="flex w-full h-3 rounded-sm overflow-hidden mb-4 bg-white/5 shadow-inner">
        {displayLangs.map((lang, index) => {
          // If total is <= 0, we fallback to raw counts or equal distribution
          let rawPercent = 0;
          if (totalCount > 0) {
             rawPercent = (lang.count / totalCount) * 100;
          } else {
             // fallback for empty repos/metadata-only repos
             rawPercent = (100 / displayLangs.length);
          }
          
          // Ensure min 2% width if data exists, avoiding 0 or NaN widths
          const safeWidth = isNaN(rawPercent) || rawPercent <= 0 ? 0 : Math.max(rawPercent, 2);
          
          let tooltipLabel = lang.name;
          if (lang.name === "Other" && remaining.length > 0) {
            tooltipLabel = "Other (additional languages grouped into Other)";
          }

          return (
            <div
              key={lang.name}
              style={{ 
                width: `${safeWidth}%`,
                backgroundColor: getLangColor(lang.name) 
              }}
              className="h-full hover:brightness-110 transition-all cursor-pointer border-r border-background/20 last:border-r-0"
              onMouseMove={(e) =>
                setTooltip({
                  label: tooltipLabel,
                  count: lang.count,
                  percent: rawPercent,
                  clientX: e.clientX,
                  clientY: e.clientY,
                })
              }
              onMouseLeave={() => setTooltip(null)}
            />
          );
        })}
      </div>

      {/* Legend */}
      <div className="flex flex-wrap gap-x-4 gap-y-2 text-[11px]">
        {displayLangs.map((lang) => {
          const rawPercent = totalCount > 0 ? (lang.count / totalCount) * 100 : (100 / displayLangs.length);
          if (isNaN(rawPercent) || rawPercent <= 0) return null;
          
          return (
            <div key={lang.name} className="flex items-center gap-1.5 cursor-default hover:opacity-80 transition-opacity">
              <span 
                className="w-2 h-2 rounded-full shadow-inner" 
                style={{ backgroundColor: getLangColor(lang.name) }} 
              />
              <span className="font-medium text-slate-300">{lang.name}</span>
              <span className="text-muted tabular-nums">
                {rawPercent > 0 && rawPercent < 1 ? "< 1%" : `${rawPercent.toFixed(1)}%`}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
});
