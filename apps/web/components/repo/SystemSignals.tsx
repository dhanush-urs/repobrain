"use client";

import React from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import { ArrowRight } from "lucide-react";

export type SystemSignal = {
  label: string;
  value: string;
  /** Visual priority of the signal */
  tone: "success" | "warning" | "critical" | "info" | "muted" | "normal";
  href?: string;
};

type Props = {
  signals: SystemSignal[];
  /** Short action-driven hint, e.g. "Re-index → unlock full dependency graph" */
  hint?: string;
  hintHref?: string;
  className?: string;
};

// ---------------------------------------------------------------------------
// Tone styles for secondary pills
// ---------------------------------------------------------------------------

const PILL_DOT: Record<SystemSignal["tone"], string> = {
  critical: "bg-critical",
  warning: "bg-warning",
  success: "bg-success",
  info: "bg-info",
  normal: "bg-foreground/30",
  muted: "bg-muted/30",
};

const PILL_TEXT: Record<SystemSignal["tone"], string> = {
  critical: "text-critical",
  warning: "text-warning",
  success: "text-success",
  info: "text-info",
  normal: "text-foreground",
  muted: "text-muted",
};

// ---------------------------------------------------------------------------
// Dominant signal styles — rendered as a top line, not a pill
// ---------------------------------------------------------------------------

const DOMINANT_VALUE: Record<SystemSignal["tone"], string> = {
  critical: "text-critical",
  warning: "text-warning",
  success: "text-success",
  info: "text-info",
  normal: "text-foreground",
  muted: "text-muted",
};

const DOMINANT_BG: Record<SystemSignal["tone"], string> = {
  critical: "border-critical/25 bg-critical/[0.04]",
  warning: "border-warning/25 bg-warning/[0.04]",
  success: "border-border bg-white/[0.01]",
  info: "border-border bg-white/[0.01]",
  normal: "border-border bg-white/[0.01]",
  muted: "border-border bg-white/[0.01]",
};

/** Priority order — lower index = more dominant */
const TONE_PRIORITY: Record<SystemSignal["tone"], number> = {
  critical: 0,
  warning: 1,
  success: 2,
  info: 3,
  normal: 4,
  muted: 5,
};

/**
 * SystemSignals — intelligent signal bar.
 *
 * The most critical signal is rendered as a dominant top line.
 * Remaining signals are compact pills in a secondary row.
 * Hint uses action-driven phrasing with an arrow.
 */
export function SystemSignals({ signals, hint, hintHref, className }: Props) {
  if (signals.length === 0 && !hint) return null;

  // Sort by priority — most critical first
  const sorted = [...signals].sort(
    (a, b) => TONE_PRIORITY[a.tone] - TONE_PRIORITY[b.tone]
  );

  const dominant = sorted[0];
  const secondary = sorted.slice(1);
  const hasSecondary = secondary.length > 0 || hint;

  // If signals is empty but hint exists, render hint-only layout
  if (!dominant) {
    if (!hint) return null;
    return (
      <div
        className={cn(
          "rounded-[4px] border overflow-hidden border-border bg-white/[0.01]",
          className
        )}
      >
        <div className="flex items-center px-4 py-2.5 text-meta text-muted">
          {hintHref ? (
            <Link
              href={hintHref}
              className="flex items-center gap-1 hover:text-foreground transition-minimal group ml-auto"
            >
              <span>{hint}</span>
              <ArrowRight
                size={11}
                className="group-hover:translate-x-0.5 transition-transform"
              />
            </Link>
          ) : (
            <span className="ml-auto">{hint}</span>
          )}
        </div>
      </div>
    );
  }

  const dominantInner = (
    <div className="flex items-center gap-2">
      <span
        className={cn("h-2 w-2 rounded-full shrink-0", PILL_DOT[dominant.tone])}
      />
      <span className="text-muted font-medium">{dominant.label}:</span>
      <span className={cn("font-semibold", DOMINANT_VALUE[dominant.tone])}>
        {dominant.value}
      </span>
    </div>
  );

  return (
    <div
      className={cn(
        "rounded-[4px] border overflow-hidden",
        DOMINANT_BG[dominant.tone],
        className
      )}
    >
      {/* Dominant signal — full-width top line */}
      <div className="px-4 py-2.5 text-[13px]">
        {dominant.href ? (
          <Link
            href={dominant.href}
            className="hover:opacity-80 transition-minimal"
          >
            {dominantInner}
          </Link>
        ) : (
          dominantInner
        )}
      </div>

      {/* Secondary pills + hint — only rendered when there's something to show */}
      {hasSecondary && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-2 border-t border-border/50 bg-white/[0.01] text-meta">
          {secondary.map((sig, i) => {
            const inner = (
              <span className="flex items-center gap-1.5">
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full shrink-0",
                    PILL_DOT[sig.tone]
                  )}
                />
                <span className="text-muted">{sig.label}:</span>
                <span className={cn("font-medium", PILL_TEXT[sig.tone])}>
                  {sig.value}
                </span>
              </span>
            );
            return sig.href ? (
              <Link
                key={i}
                href={sig.href}
                className="hover:opacity-80 transition-minimal"
              >
                {inner}
              </Link>
            ) : (
              <span key={i}>{inner}</span>
            );
          })}

          {hint && (
            <>
              {secondary.length > 0 && (
                <span className="hidden sm:block w-px h-3 bg-border mx-1" />
              )}
              {hintHref ? (
                <Link
                  href={hintHref}
                  className="flex items-center gap-1 text-muted hover:text-foreground transition-minimal ml-auto group"
                >
                  <span>{hint}</span>
                  <ArrowRight
                    size={11}
                    className="group-hover:translate-x-0.5 transition-transform"
                  />
                </Link>
              ) : (
                <span className="flex items-center gap-1 text-muted ml-auto">
                  {hint}
                </span>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
