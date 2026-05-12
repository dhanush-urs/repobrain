"use client";

import React, { useState, useEffect } from "react";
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
  percent: number;
  // viewport-relative coords from MouseEvent — escapes all overflow/clip ancestors
  clientX: number;
  clientY: number;
} | null;

export function LanguageDistributionChart({ languages }: Props) {
  const [tooltip, setTooltip] = useState<TooltipState>(null);

  // Clear tooltip when pointer exits the browser window entirely
  useEffect(() => {
    const clear = () => setTooltip(null);
    document.addEventListener("mouseleave", clear);
    return () => document.removeEventListener("mouseleave", clear);
  }, []);

  // ── Loading skeleton ────────────────────────────────────────────────────────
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

  // ── Empty state ────────────────────────────────────────────────────────────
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

  // Total raw count for percentage calculation (includes "Other" bucket)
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

      {/* ── Floating tooltip — position:fixed escapes overflow-x-auto clipping ── *
       *  Root cause of previous invisibility: the old tooltip used position:absolute
       *  inside an overflow-x-auto wrapper. Per CSS spec, when overflow-x is non-
       *  visible, overflow-y is forced to auto, clipping the absolutely-positioned
       *  tooltip that extended above the container bounds. position:fixed renders
       *  into the viewport stacking context, bypassing all ancestor clips. */}
      {tooltip && (
        <div
          className="pointer-events-none"
          style={{
            position: "fixed",
            left: tooltip.clientX,
            top: tooltip.clientY - 68,   // sit above the cursor
            transform: "translateX(-50%)",
            zIndex: 9999,
          }}
        >
          {/* Tooltip card — dark bg, subtle border, compact */}
          <div
            className="rounded-[4px] px-3 py-2 whitespace-nowrap"
            style={{
              background: "#18181B",
              border: "1px solid #2C2C2F",
              boxShadow: "0 4px 16px rgba(0,0,0,0.55)",
            }}
          >
            <p className="text-[11px] font-semibold text-foreground leading-tight mb-0.5">
              {tooltip.name}
            </p>
            <p className="text-[10px] text-muted tabular-nums leading-tight">
              <span className="text-secondary font-medium">
                {tooltip.count.toLocaleString()}
              </span>
              <span className="mx-1 opacity-40">·</span>
              <span>{tooltip.percent.toFixed(1)}%</span>
            </p>
          </div>
          {/* Down-pointing caret */}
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

      {/* Chart wrapper — scrolls on narrow screens */}
      <div className="w-full overflow-x-auto">
        <div className="flex justify-center">
          <div className="relative" style={{ width: `${totalWidth}px` }}>

            {/* ── Bar + label columns ─────────────────────────────────────── */}
            <div className="flex items-end" style={BAR_ROW_STYLE}>
              {languages.map((lang) => {
                const scaledVal = lang.scaledCount ?? lang.count;
                const ratio     = scaledVal / maxScaled;
                const barPx     = lang.count > 0
                  ? Math.max(Math.round(ratio * CHART_HEIGHT), MIN_BAR_PX)
                  : 0;
                const percent   = totalCount > 0 ? (lang.count / totalCount) * 100 : 0;
                const isHovered = tooltip?.name === lang.name;

                const barStyle: React.CSSProperties = {
                  height: `${barPx}px`,
                  backgroundColor: isHovered
                    ? "rgba(255,255,255,0.60)"
                    : "rgba(255,255,255,0.18)",
                  transform: isHovered ? "scaleY(1.04)" : "scaleY(1)",
                  transformOrigin: "bottom",
                  transition: "background-color 120ms ease, transform 120ms ease",
                };
                const colStyle: React.CSSProperties  = { width: `${BAR_WIDTH}px` };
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
                    onMouseMove={(e) =>
                      setTooltip({
                        name: lang.name,
                        count: lang.count,
                        percent,
                        clientX: e.clientX,
                        clientY: e.clientY,
                      })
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
