"use client";

/**
 * ContextAssistant — self-validating, adaptive, context-aware decision engine.
 *
 * Full closed loop:
 *   Observe → Act → Verify → Confirm
 *
 * Every signal:
 *   label + value + tone
 *   meaning   — what is happening and why it matters
 *   action    — what to do
 *   expected_result — what will change (closes the loop)
 *   confidence      — how reliable this signal is + basis
 *
 * Verification section:
 *   Shows post-action feedback: deltas, confirmations, state changes.
 *
 * Suggestions:
 *   Prioritised (🔥 primary / ⚠️ secondary), chainable, conditional.
 *   Sorted by priority, capped at 3.
 */

import React, { useState } from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import {
  AlertTriangle,
  TrendingUp,
  Lightbulb,
  ChevronRight,
  ChevronLeft,
  ArrowRight,
  Flame,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
} from "lucide-react";

// ── Types ─────────────────────────────────────────────────────────────────────

/**
 * Confidence — how reliable a signal is.
 *
 * level  — "high" | "medium" | "low"
 * basis  — one-line explanation of the data source
 *          e.g. "Derived from verified call graph edges"
 *               "Inferred from import analysis — re-index for higher accuracy"
 */
export type Confidence = {
  level: "high" | "medium" | "low";
  basis: string;
};

/**
 * Signal — a single data point with full closed-loop context.
 */
export type Signal = {
  label: string;
  value: string;
  tone: "critical" | "warning" | "success" | "info";
  meaning?: string;
  action?: string;
  expected_result?: string;
  confidence?: Confidence;
  href?: string;
};

/**
 * Verification — post-action feedback shown after the user has acted.
 *
 * type    — "improvement" | "no_change" | "regression" | "confirmed"
 * message — one-line description of what changed
 */
export type Verification = {
  type: "improvement" | "no_change" | "regression" | "confirmed";
  message: string;
};

/**
 * Suggestion — a prioritised, chainable next step.
 */
export type Suggestion =
  | string
  | {
      text: string;
      href?: string;
      priority?: "primary" | "secondary";
      chain_next?: string;
      /** When true, this suggestion is only shown if a condition is met */
      condition?: boolean;
    };

type Props = {
  riskSignals?: Signal[];
  prioritySignals?: Signal[];
  suggestions?: Suggestion[];
  /** Post-action verification results — shown in a dedicated section */
  verifications?: Verification[];
  className?: string;
};

// ── Confidence badge ──────────────────────────────────────────────────────────

function ConfidenceBadge({ confidence }: { confidence: Confidence }) {
  const colors = {
    high: "text-success/70 border-success/20",
    medium: "text-warning/70 border-warning/20",
    low: "text-muted/60 border-border",
  };
  const labels = {
    high: "High confidence",
    medium: "Moderate confidence",
    low: "Low confidence",
  };

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-[9px] font-medium uppercase tracking-wider border rounded-[3px] px-1.5 py-0.5",
        colors[confidence.level]
      )}
      title={confidence.basis}
    >
      {labels[confidence.level]}
    </span>
  );
}

// ── Priority icons ────────────────────────────────────────────────────────────

function PriorityIcon({ priority }: { priority?: "primary" | "secondary" }) {
  if (priority === "primary")
    return <Flame size={11} className="text-critical shrink-0 mt-0.5" />;
  if (priority === "secondary")
    return <AlertCircle size={11} className="text-warning  shrink-0 mt-0.5" />;
  return <ArrowRight size={11} className="text-info     shrink-0 mt-0.5" />;
}

// ── Verification icon ─────────────────────────────────────────────────────────

function VerificationIcon({ type }: { type: Verification["type"] }) {
  switch (type) {
    case "improvement":
      return (
        <CheckCircle2 size={12} className="text-success shrink-0 mt-0.5" />
      );
    case "confirmed":
      return (
        <CheckCircle2 size={12} className="text-info    shrink-0 mt-0.5" />
      );
    case "no_change":
      return <RefreshCw size={12} className="text-muted   shrink-0 mt-0.5" />;
    case "regression":
      return (
        <AlertTriangle size={12} className="text-critical shrink-0 mt-0.5" />
      );
  }
}

// ── Main component ────────────────────────────────────────────────────────────

export function ContextAssistant({
  riskSignals = [],
  prioritySignals = [],
  suggestions = [],
  verifications = [],
  className,
}: Props) {
  const [isOpen, setIsOpen] = useState(true);

  if (!isOpen) {
    return (
      <button
        onClick={() => setIsOpen(true)}
        className="fixed right-0 top-24 z-30 flex h-10 w-8 items-center justify-center rounded-l border border-r-0 border-border bg-card text-muted-foreground hover:text-foreground transition-minimal"
        aria-label="Open context assistant"
      >
        <ChevronLeft size={16} />
      </button>
    );
  }

  // Filter conditional suggestions
  const activeSuggestions = suggestions.filter((s) =>
    typeof s === "string" ? true : s.condition !== false
  );

  // Sort: primary first, secondary second, unranked last
  const sortedSuggestions = [...activeSuggestions].sort((a, b) => {
    const pa =
      typeof a === "string"
        ? 2
        : a.priority === "primary"
          ? 0
          : a.priority === "secondary"
            ? 1
            : 2;
    const pb =
      typeof b === "string"
        ? 2
        : b.priority === "primary"
          ? 0
          : b.priority === "secondary"
            ? 1
            : 2;
    return pa - pb;
  });

  const topSuggestions = sortedSuggestions.slice(0, 3);

  const hasData =
    riskSignals.length > 0 ||
    prioritySignals.length > 0 ||
    topSuggestions.length > 0 ||
    verifications.length > 0;

  if (!hasData) return null;

  return (
    <aside
      className={cn(
        "w-80 border-l border-border bg-card h-screen sticky top-0 overflow-y-auto hidden xl:block",
        className
      )}
    >
      <div className="flex flex-col h-full">
        <header className="h-12 flex items-center justify-between px-4 border-b border-border">
          <span className="text-[11px] font-medium uppercase tracking-widest text-muted">
            Context
          </span>
          <button
            onClick={() => setIsOpen(false)}
            className="text-muted hover:text-foreground interactive-click"
            aria-label="Close context assistant"
          >
            <ChevronRight size={14} />
          </button>
        </header>

        <div className="flex-1 p-4 space-y-6 overflow-y-auto">
          {/* ── Verification section — post-action feedback ── */}
          {verifications.length > 0 && (
            <Section
              title="Verified"
              icon={<CheckCircle2 size={14} className="text-success" />}
            >
              <ul className="space-y-2">
                {verifications.map((v, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <VerificationIcon type={v.type} />
                    <span
                      className={cn(
                        "text-meta leading-snug",
                        v.type === "improvement"
                          ? "text-success/80"
                          : v.type === "regression"
                            ? "text-critical/80"
                            : v.type === "confirmed"
                              ? "text-info/80"
                              : "text-muted"
                      )}
                    >
                      {v.message}
                    </span>
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {/* ── Risk signals ── */}
          {riskSignals.length > 0 && (
            <Section
              title="Risk"
              icon={<AlertTriangle size={14} className="text-critical" />}
            >
              <div className="space-y-3">
                {riskSignals.slice(0, 3).map((s, i) => (
                  <SignalRow key={i} {...s} />
                ))}
              </div>
            </Section>
          )}

          {/* ── Priority signals ── */}
          {prioritySignals.length > 0 && (
            <Section
              title="Priority"
              icon={<TrendingUp size={14} className="text-warning" />}
            >
              <div className="space-y-3">
                {prioritySignals.slice(0, 3).map((s, i) => (
                  <SignalRow key={i} {...s} />
                ))}
              </div>
            </Section>
          )}

          {/* ── Next steps ── */}
          {topSuggestions.length > 0 && (
            <Section
              title="Next Steps"
              icon={<Lightbulb size={14} className="text-info" />}
            >
              <ol className="space-y-3">
                {topSuggestions.map((s, i) => {
                  const text = typeof s === "string" ? s : s.text;
                  const href = typeof s === "string" ? undefined : s.href;
                  const priority =
                    typeof s === "string" ? undefined : s.priority;
                  const chain_next =
                    typeof s === "string" ? undefined : s.chain_next;

                  const inner = (
                    <div className="space-y-0.5">
                      <div className="flex items-start gap-2">
                        <PriorityIcon priority={priority} />
                        <span className="text-body text-secondary leading-snug group-hover:text-foreground transition-minimal">
                          {text}
                        </span>
                      </div>
                      {chain_next && (
                        <p className="text-meta text-muted/60 pl-[18px] leading-snug">
                          Then: {chain_next}
                        </p>
                      )}
                    </div>
                  );

                  if (href) {
                    return (
                      <li key={i}>
                        <Link href={href} className="group block">
                          {inner}
                        </Link>
                      </li>
                    );
                  }
                  return <li key={i}>{inner}</li>;
                })}
              </ol>
            </Section>
          )}
        </div>
      </div>
    </aside>
  );
}

// ── Section ───────────────────────────────────────────────────────────────────

function Section({
  title,
  icon,
  children,
}: {
  title: string;
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 text-meta font-medium uppercase tracking-widest text-muted">
        {icon}
        {title}
      </div>
      {children}
    </div>
  );
}

// ── SignalRow — Observe → Act → Verify loop ───────────────────────────────────

function SignalRow({
  label,
  value,
  tone,
  meaning,
  action,
  expected_result,
  confidence,
  href,
}: Signal) {
  const toneColors = {
    critical: "text-critical",
    warning: "text-warning",
    success: "text-success",
    info: "text-info",
  };

  const content = (
    <div
      className={cn(
        "space-y-1.5 rounded-[4px] p-2 -mx-2 transition-minimal",
        href && "hover:bg-white/[0.03] cursor-pointer"
      )}
    >
      {/* Label + value */}
      <div className="flex items-center justify-between gap-4">
        <span className="text-body text-secondary">{label}</span>
        <span
          className={cn("text-meta font-medium shrink-0", toneColors[tone])}
        >
          {value}
        </span>
      </div>

      {/* Confidence badge */}
      {confidence && (
        <div className="flex items-center gap-1.5">
          <ConfidenceBadge confidence={confidence} />
          <span className="text-meta text-muted/50 leading-snug truncate">
            {confidence.basis}
          </span>
        </div>
      )}

      {/* Meaning */}
      {meaning && (
        <p className="text-meta text-muted leading-snug">{meaning}</p>
      )}

      {/* Action */}
      {action && (
        <p className="text-meta text-info leading-snug flex items-start gap-1">
          <ArrowRight size={10} className="shrink-0 mt-0.5" />
          {action}
        </p>
      )}

      {/* Expected result — closes the loop */}
      {expected_result && (
        <p className="text-meta text-success/80 leading-snug flex items-start gap-1 border-t border-border/50 pt-1.5 mt-1">
          <span className="shrink-0 text-success/60">→</span>
          {expected_result}
        </p>
      )}
    </div>
  );

  if (href) return <Link href={href}>{content}</Link>;
  return content;
}
