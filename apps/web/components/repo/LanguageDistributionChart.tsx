"use client";

import React, { useState } from "react";
import { Skeleton } from "@/components/common/Skeleton";

type LanguageEntry = { name: string; count: number; scaledCount?: number };

type Props = {
  /**
   * undefined → loading (show skeleton)
   * null      → failed/unavailable (do not render)
   * []        → valid empty repo (do not render)
   * entries   → render chart
   */
  languages: LanguageEntry[] | undefined | null;
};

// Bar dimensions — slim, fixed-width, premium analytics feel
// Module-level constants: stable across HMR, never recreated per render.
const BAR_WIDTH    = 28;   // px — narrow bar width
const BAR_GAP      = 20;   // px — gap between bars
const CHART_HEIGHT = 120;  // px — compact bar track height
const MIN_BAR_PX   = 4;    // px — minimum visible height for nonzero counts

// Pre-computed stable style objects
const BAR_TRACK_STYLE: React.CSSProperties = { height: `${CHART_HEIGHT}px` };
const BAR_ROW_STYLE: React.CSSProperties   = {
  gap: `${BAR_GAP}px`,
  height: `${CHART_HEIGHT + 36}px`,  // extra space for label below
};

type TooltipState = {
  name: string;
  count: number;
  percent: number;  // 0–100
  x: number;        // center x relative to chart container
} | null;

export function LanguageDistributionChart({ languages }: Props) {
  const [tooltip, setTooltip] = useState<TooltipState>(null);

  // Loading — fixed-height skeleton, no layout shift
  if (languages === undefined) {
    return (
      <div className="surface-flat rounded-[4px] p-5">
        <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-4">
          Language Distribution
        </p>
        <Skeleton className="h-[160px] w-full rounded-[4px]" />
      </div>
    );
  }

  // Empty — show placeholder so the section is always visible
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

  const maxCount = Math.max(...languages.map((l) => l.count));
  if (maxCount <= 0) return null;

  // Total raw count for percentage calculation (exclude "Other" from denominator
  // since it's an aggregate — use sum of all raw counts instead)
  const totalCount = languages.reduce((sum, l) => sum + l.count, 0);

  // Use scaledCount (sqrt-scaled by backend) for bar heights when available
  const maxScaled = Math.max(...languages.map((l) => l.scaledCount ?? l.count));
  if (maxScaled <= 0) return null;

  // Total chart width — centers the bar group inside the card
  const totalWidth = languages.length * BAR_WIDTH + (languages.length - 1) * BAR_GAP;

  return (
    <div className="surface-flat rounded-[4px] p-5">
      {/* Section label */}
      <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-5">
        Language Distribution
      </p>

      {/* Chart wrapper — centers bar group, scrolls on narrow screens */}
      <div className="w-full overflow-x-auto">
        <div className="flex justify-center">
          {/* Relative container — tooltip is positioned inside this */}
          <div className="relative" style={{ width: `${totalWidth}px` }}>

            {/* ── Floating tooltip ─────────────────────────────────────── */}
            <div
              className="absolute z-20 pointer-events-none"
              style={{
                left: tooltip ? `${tooltip.x}px` : "50%",
                bottom: `${CHART_HEIGHT + 40}px`,
                transform: "translateX(-50%)",
                // Fade + lift animation via opacity and translateY
                opacity: tooltip ? 1 : 0,
                transition: "opacity 120ms ease, transform 120ms ease",
              }}
            >
              {tooltip && (
                <>
                  {/* Tooltip card */}
                  <div
                    className="rounded-[4px] px-3 py-2 whitespace-nowrap shadow-lg"
                    style={{
                      background: "#18181B",
                      border: "1px solid #2C2C2F",
                      boxShadow: "0 4px 16px rgba(0,0,0,0.5)",
                    }}
                  >
                    {/* Language name */}
                    <p className="text-[11px] font-semibold text-foreground leading-tight mb-0.5">
                      {tooltip.name}
                    </p>
                    {/* Count + percentage on same row */}
                    <p className="text-[10px] text-muted tabular-nums leading-tight">
                      <span className="text-secondary font-medium">
                        {tooltip.count.toLocaleString()}
                      </span>
                      <span className="mx-1 opacity-40">·</span>
                      <span>{tooltip.percent.toFixed(1)}%</span>
                    </p>
                  </div>
                  {/* Arrow */}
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
                </>
              )}
            </div>

            {/* ── Bar + label columns ───────────────────────────────────── */}
            <div className="flex items-end" style={BAR_ROW_STYLE}>
              {languages.map((lang, idx) => {
                const scaledVal = lang.scaledCount ?? lang.count;
                const ratio     = scaledVal / maxScaled;
                const barPx     = lang.count > 0
                  ? Math.max(Math.round(ratio * CHART_HEIGHT), MIN_BAR_PX)
                  : 0;
                const percent   = totalCount > 0 ? (lang.count / totalCount) * 100 : 0;
                const colCenterX = idx * (BAR_WIDTH + BAR_GAP) + BAR_WIDTH / 2;
                const isHovered  = tooltip?.name === lang.name;

                // Per-bar styles — computed inline but typed
                const barStyle: React.CSSProperties = {
                  height: `${barPx}px`,
                  backgroundColor: isHovered
                    ? "rgba(255,255,255,0.60)"
                    : "rgba(255,255,255,0.18)",
                  // Subtle vertical scale on hover
                  transform: isHovered ? "scaleY(1.04)" : "scaleY(1)",
                  transformOrigin: "bottom",
                  transition: "background-color 120ms ease, transform 120ms ease",
                };
                const colStyle: React.CSSProperties = { width: `${BAR_WIDTH}px` };
                const labelStyle: React.CSSProperties = {
                  maxWidth: `${BAR_WIDTH + 8}px`,
                  color: isHovered ? "rgba(255,255,255,0.75)" : undefined,
                  transition: "color 120ms ease",
                };

                return (
                  <div
                    key={lang.name}
                    className="flex flex-col items-center cursor-pointer"
                    style={colStyle}
                    onMouseEnter={() =>
                      setTooltip({ name: lang.name, count: lang.count, percent, x: colCenterX })
                    }
                    onMouseLeave={() => setTooltip(null)}
                  >
                    {/* Bar track — fixed height, bar anchored to bottom */}
                    <div className="w-full flex items-end" style={BAR_TRACK_STYLE}>
                      <div
                        className="w-full rounded-xl"
                        style={barStyle}
                        role="img"
                        aria-label={`${lang.name}: ${lang.count.toLocaleString()} files (${percent.toFixed(1)}%)`}
                      />
                    </div>

                    {/* Language label */}
                    <span
                      className="mt-2 text-[9px] font-medium text-muted truncate w-full text-center leading-tight select-none"
                      style={labelStyle}
                      title={lang.name}
                    >
                      {lang.name}
                    </span>
                  </div>
                );
              })}
            </div>

          </div>
        </div>
      </div>
    </div>
  );
}
