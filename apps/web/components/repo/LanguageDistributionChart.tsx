"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import { Skeleton } from "@/components/common/Skeleton";

type LanguageEntry = { name: string; count: number; scaledCount?: number };

type Props = {
  languages: LanguageEntry[] | undefined | null;
};

// ─── Keyframes injected once into <head> ─────────────────────────────────────
const KEYFRAMES = `
@keyframes rb-bar-rise {
  from { transform: scaleY(0); opacity: 0; }
  to   { transform: scaleY(1); opacity: 1; }
}
@keyframes rb-label-fade {
  from { opacity: 0; transform: translateY(6px); }
  to   { opacity: 1; transform: translateY(0); }
}
@keyframes rb-tooltip-in {
  from { opacity: 0; transform: translateX(-50%) translateY(6px); }
  to   { opacity: 1; transform: translateX(-50%) translateY(0); }
}
@keyframes rb-tooltip-out {
  from { opacity: 1; transform: translateX(-50%) translateY(0); }
  to   { opacity: 0; transform: translateX(-50%) translateY(4px); }
}
`;

function useKeyframeInjection() {
  useEffect(() => {
    const id = "rb-lang-chart-styles-v2";
    if (!document.getElementById(id)) {
      const el = document.createElement("style");
      el.id = id;
      el.textContent = KEYFRAMES;
      document.head.appendChild(el);
    }
  }, []);
}

// ─── Grid lines ───────────────────────────────────────────────────────────────
function GridLines({ height }: { height: number }) {
  return (
    <div
      className="absolute inset-x-0 top-0 pointer-events-none flex flex-col justify-between"
      style={{ height }}
    >
      {[0, 1, 2, 3, 4].map((i) => (
        <div
          key={i}
          style={{ height: 1, backgroundColor: "rgba(255,255,255,0.032)" }}
        />
      ))}
    </div>
  );
}

// ─── Tooltip ─────────────────────────────────────────────────────────────────
type TooltipInfo = {
  name: string;
  percent: number;
  count: number;
  left: number; // px from chart left edge
  visible: boolean;
};

function Tooltip({
  info,
  chartRef,
}: {
  info: TooltipInfo | null;
  chartRef: React.RefObject<HTMLDivElement>;
}) {
  const [phase, setPhase] = useState<"hidden" | "in" | "out">("hidden");
  const prev = useRef<TooltipInfo | null>(null);

  useEffect(() => {
    if (info?.visible) {
      setPhase("in");
    } else if (prev.current?.visible) {
      setPhase("out");
      const t = setTimeout(() => setPhase("hidden"), 140);
      return () => clearTimeout(t);
    }
    prev.current = info;
  }, [info]);

  if (phase === "hidden" || !info) return null;

  const displayPct =
    info.percent < 1
      ? "<1%"
      : `${info.percent % 1 === 0 ? info.percent : info.percent.toFixed(1)}%`;

  return (
    <div
      style={{
        position: "absolute",
        // Position tooltip 16px above the bar container top (which is at y=0 of chart area)
        bottom: "calc(100% + 12px)",
        left: info.left,
        transform: "translateX(-50%)",
        zIndex: 50,
        pointerEvents: "none",
        animation:
          phase === "in"
            ? "rb-tooltip-in 160ms cubic-bezier(0.22,1,0.36,1) both"
            : "rb-tooltip-out 140ms ease both",
      }}
    >
      {/* Glass card */}
      <div
        style={{
          background: "rgba(14, 14, 16, 0.92)",
          backdropFilter: "blur(12px)",
          WebkitBackdropFilter: "blur(12px)",
          border: "1px solid rgba(255,255,255,0.1)",
          borderRadius: "8px",
          padding: "10px 14px",
          boxShadow:
            "0 0 0 1px rgba(255,255,255,0.04), 0 8px 32px rgba(0,0,0,0.6), 0 0 16px rgba(160,160,160,0.08)",
          minWidth: "80px",
          textAlign: "center",
          whiteSpace: "nowrap",
        }}
      >
        <p
          style={{
            fontSize: "11px",
            fontWeight: 600,
            color: "rgba(220,220,220,0.95)",
            letterSpacing: "0.02em",
            marginBottom: "4px",
          }}
        >
          {info.name}
        </p>
        <p
          style={{
            fontSize: "20px",
            fontWeight: 700,
            color: "rgba(255,255,255,1)",
            lineHeight: 1,
            marginBottom: "4px",
            letterSpacing: "-0.02em",
          }}
        >
          {displayPct}
        </p>
        {info.count > 0 && (
          <p
            style={{
              fontSize: "10px",
              color: "rgba(140,140,140,0.75)",
              marginTop: "2px",
            }}
          >
            {info.count.toLocaleString()} files
          </p>
        )}
      </div>
      {/* Caret */}
      <div
        style={{
          position: "absolute",
          bottom: -5,
          left: "50%",
          transform: "translateX(-50%)",
          width: 0,
          height: 0,
          borderLeft: "5px solid transparent",
          borderRight: "5px solid transparent",
          borderTop: "5px solid rgba(255,255,255,0.1)",
        }}
      />
    </div>
  );
}

// ─── Single bar ───────────────────────────────────────────────────────────────
const BAR_HEIGHT = 120; // px — chart container height

type BarProps = {
  name: string;
  percent: number;
  count: number;
  index: number;
  isSingle: boolean;
  animationKey: number;
  onHover: (left: number | null) => void;
};

function LangBar({
  name,
  percent,
  count,
  index,
  isSingle,
  animationKey,
  onHover,
}: BarProps) {
  const [hovered, setHovered] = useState(false);
  const barWrapRef = useRef<HTMLDivElement>(null);

  const heightPct = Math.max(percent, 10); // min 10% to always be visible
  const delay = `${index * 55}ms`;

  const handleEnter = useCallback(() => {
    setHovered(true);
    if (barWrapRef.current) {
      const rect = barWrapRef.current.getBoundingClientRect();
      const chartEl = barWrapRef.current.closest(
        "[data-rb-chart]"
      ) as HTMLElement | null;
      if (chartEl) {
        const chartRect = chartEl.getBoundingClientRect();
        // Center of this bar relative to chart container
        const left = rect.left - chartRect.left + rect.width / 2;
        onHover(left);
      }
    }
  }, [onHover]);

  const handleLeave = useCallback(() => {
    setHovered(false);
    onHover(null);
  }, [onHover]);

  // Touch support
  const handleTouch = useCallback(() => {
    if (!hovered) {
      handleEnter();
    } else {
      handleLeave();
    }
  }, [hovered, handleEnter, handleLeave]);

  const displayPct = percent < 1 ? "<1%" : `${Math.round(percent)}%`;

  return (
    <div
      ref={barWrapRef}
      className="flex flex-col items-center min-w-0"
      style={{
        flex: isSingle ? "0 0 clamp(60px, 20%, 88px)" : "1 1 0",
      }}
    >
      {/* Fixed-height column — bar rises from bottom */}
      <div
        className="w-full flex items-end justify-center"
        style={{ height: BAR_HEIGHT }}
      >
        <div
          key={`${animationKey}-${name}`}
          onMouseEnter={handleEnter}
          onMouseLeave={handleLeave}
          onTouchStart={handleTouch}
          style={{
            height: `${heightPct}%`,
            width: "100%",
            maxWidth: isSingle ? "72px" : "48px",
            borderRadius: "6px 6px 3px 3px",
            backgroundColor: hovered
              ? `rgba(${155 - index * 7}, ${155 - index * 7}, ${155 - index * 7}, 0.95)`
              : `rgba(${128 - index * 7}, ${128 - index * 7}, ${128 - index * 7}, ${0.7 - index * 0.03})`,
            boxShadow: hovered
              ? "0 0 0 1px rgba(255,255,255,0.12), 0 0 16px rgba(180,180,180,0.25), 0 0 32px rgba(140,140,140,0.12)"
              : "none",
            transformOrigin: "bottom center",
            transform: hovered ? "scaleY(1.04)" : "scaleY(1)",
            animation: `rb-bar-rise 460ms cubic-bezier(0.34,1.12,0.64,1) ${delay} both`,
            transition:
              "transform 200ms cubic-bezier(0.34,1.2,0.64,1), box-shadow 200ms ease, background-color 160ms ease",
            cursor: "default",
          }}
        />
      </div>

      {/* Label + percentage below */}
      <div
        className="flex flex-col items-center gap-0.5 mt-3 w-full px-0.5"
        style={{
          animation: `rb-label-fade 340ms ease ${parseInt(delay) + 280}ms both`,
        }}
      >
        <span
          className="text-[9px] font-semibold tracking-wide truncate w-full text-center"
          style={{
            color: hovered
              ? "rgba(220,220,220,0.95)"
              : "rgba(190,190,190,0.78)",
            transition: "color 160ms ease",
          }}
          title={name}
        >
          {name.length > 6 ? name.slice(0, 5) + "…" : name}
        </span>
        <span
          className="text-[9px] tabular-nums font-medium"
          style={{
            color: hovered ? "rgba(180,180,180,0.9)" : "rgba(130,130,130,0.65)",
            transition: "color 160ms ease",
          }}
        >
          {displayPct}
        </span>
      </div>
    </div>
  );
}

// ─── Main export ──────────────────────────────────────────────────────────────
export const LanguageDistributionChart = React.memo(
  function LanguageDistributionChart({ languages }: Props) {
    useKeyframeInjection();

    const animationKey = useRef(0);
    const prevLangs = useRef<typeof languages>(undefined);
    if (prevLangs.current !== languages) {
      animationKey.current += 1;
      prevLangs.current = languages;
    }

    const chartRef = useRef<HTMLDivElement>(null!);
    const [tooltip, setTooltip] = useState<TooltipInfo | null>(null);

    const handleHover = useCallback(
      (lang: LanguageEntry, pct: number, left: number | null) => {
        if (left === null) {
          setTooltip((t) => (t ? { ...t, visible: false } : null));
        } else {
          setTooltip({
            name: lang.name,
            percent: pct,
            count: lang.count,
            left,
            visible: true,
          });
        }
      },
      []
    );

    // ── Skeleton ─────────────────────────────────────────────────────────
    if (languages === undefined) {
      return (
        <div
          className="surface-flat rounded-[4px] p-5"
          style={{ minHeight: 230 }}
        >
          <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-1">
            Language Distribution
          </p>
          <p
            className="text-[11px] mb-6"
            style={{ color: "rgba(120,120,120,0.7)" }}
          >
            Repository language activity
          </p>
          <div
            className="flex items-end justify-between gap-3 px-1"
            style={{ height: BAR_HEIGHT }}
          >
            {[55, 80, 40, 95, 65, 45, 75].map((h, i) => (
              <div
                key={i}
                className="flex-1 rounded-t-[6px] animate-pulse"
                style={{
                  height: `${h}%`,
                  backgroundColor: "rgba(255,255,255,0.05)",
                  maxWidth: 48,
                }}
              />
            ))}
          </div>
        </div>
      );
    }

    // ── Empty state ──────────────────────────────────────────────────────
    if (!languages || languages.length === 0) {
      return (
        <div
          className="surface-flat rounded-[4px] p-5"
          style={{ minHeight: 230 }}
        >
          <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-1">
            Language Distribution
          </p>
          <p
            className="text-[11px] mt-6"
            style={{ color: "rgba(120,120,120,0.7)" }}
          >
            No language data yet — available after indexing.
          </p>
        </div>
      );
    }

    // ── Compute display langs ────────────────────────────────────────────
    const totalCount = languages.reduce((s, l) => s + (l.count || 0), 0);
    const sortedAll = [...languages].sort(
      (a, b) => (b.count || 0) - (a.count || 0)
    );
    const top = sortedAll.slice(0, 8);
    const rest = sortedAll.slice(8);

    const displayLangs = [...top];
    if (rest.length > 0) {
      const otherCount = rest.reduce((s, l) => s + (l.count || 0), 0);
      const ex = displayLangs.find((l) => l.name === "Other");
      if (ex) ex.count += otherCount;
      else displayLangs.push({ name: "Other", count: otherCount });
    }

    const isSingle = displayLangs.length === 1;

    // ── Single-dominant-language: horizontal layout ──────────────────────
    // When one language accounts for ≥85% of files OR there is only 1 language,
    // render a horizontal progress-bar layout instead of a single lonely bar.
    const dominantPct =
      totalCount > 0 ? ((displayLangs[0]?.count || 0) / totalCount) * 100 : 0;
    const isDominant = isSingle || dominantPct >= 85;

    if (isDominant) {
      return (
        <div
          className="surface-flat rounded-[4px] p-5"
          style={{ minHeight: 230 }}
        >
          <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-1">
            Language Distribution
          </p>
          <p
            className="text-[11px] mb-6"
            style={{ color: "rgba(120,120,120,0.7)" }}
          >
            Repository language activity
          </p>
          <div className="space-y-3">
            {displayLangs.map((lang, i) => {
              const pct =
                totalCount > 0
                  ? (lang.count / totalCount) * 100
                  : 100 / displayLangs.length;
              const displayPct =
                pct < 1
                  ? "<1%"
                  : `${pct % 1 === 0 ? Math.round(pct) : pct.toFixed(1)}%`;
              const barOpacity = 0.7 - i * 0.05;
              return (
                <div key={lang.name} className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span
                      className="text-[12px] font-semibold"
                      style={{ color: "rgba(210,210,210,0.9)" }}
                    >
                      {lang.name}
                    </span>
                    <span
                      className="text-[11px] font-medium tabular-nums"
                      style={{ color: "rgba(160,160,160,0.8)" }}
                    >
                      {displayPct}
                      {lang.count > 0 && (
                        <span
                          style={{
                            color: "rgba(110,110,110,0.6)",
                            marginLeft: 6,
                          }}
                        >
                          {lang.count.toLocaleString()} files
                        </span>
                      )}
                    </span>
                  </div>
                  <div
                    className="w-full rounded-full overflow-hidden"
                    style={{
                      height: 6,
                      backgroundColor: "rgba(255,255,255,0.05)",
                    }}
                  >
                    <div
                      style={{
                        width: `${Math.max(pct, 2)}%`,
                        height: "100%",
                        backgroundColor: `rgba(${128 - i * 7}, ${128 - i * 7}, ${128 - i * 7}, ${barOpacity})`,
                        borderRadius: "9999px",
                        animation: `rb-bar-rise 460ms cubic-bezier(0.34,1.12,0.64,1) ${i * 80}ms both`,
                        transformOrigin: "left center",
                      }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      );
    }

    // ── Render (multi-language vertical bar chart) ───────────────────────
    return (
      <div
        className="surface-flat rounded-[4px] p-5"
        style={{ minHeight: 230 }}
      >
        {/* Header */}
        <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-1">
          Language Distribution
        </p>
        <p
          className="text-[11px] mb-6"
          style={{ color: "rgba(120,120,120,0.7)" }}
        >
          Repository language activity
        </p>

        {/* Chart area — position:relative so tooltip is anchored here */}
        <div ref={chartRef} data-rb-chart className="relative">
          {/* Grid lines */}
          <GridLines height={BAR_HEIGHT} />

          {/* Tooltip — positioned absolutely within chart area */}
          <Tooltip info={tooltip} chartRef={chartRef} />

          {/* Bars row */}
          <div
            className={`relative flex items-end gap-2 px-1 ${isSingle ? "justify-center" : "justify-between"}`}
            style={{ height: BAR_HEIGHT }}
          >
            {displayLangs.map((lang, i) => {
              const pct =
                totalCount > 0
                  ? (lang.count / totalCount) * 100
                  : 100 / displayLangs.length;
              return (
                <LangBar
                  key={lang.name}
                  name={lang.name}
                  percent={pct}
                  count={lang.count}
                  index={i}
                  isSingle={isSingle}
                  animationKey={animationKey.current}
                  onHover={(left) => handleHover(lang, pct, left)}
                />
              );
            })}
          </div>
        </div>
      </div>
    );
  }
);
