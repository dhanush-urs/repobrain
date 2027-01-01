import React from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import { Database, RefreshCw, ArrowRight } from "lucide-react";

type GuidedStep = {
  text: string;
  href?: string;
};

type Props = {
  /** Short headline, e.g. "No execution paths identified" */
  title?: string;
  /**
   * Longer explanation — should answer WHY there is no data and
   * WHAT the developer should do next. Not generic.
   */
  description?: string;
  /**
   * Specific guided steps shown as a numbered list below the description.
   * Each step can optionally link to a page.
   */
  steps?: GuidedStep[];
  /** Optional call-to-action rendered below the steps */
  action?: React.ReactNode;
  /** Override the default icon */
  icon?: React.ReactNode;
  className?: string;
  /** When true, shows a pulsing spinner instead of the static icon */
  loading?: boolean;
};

/**
 * EmptyState — guided empty / no-data placeholder.
 *
 * Every empty state must answer:
 *   1. Why is there no data?
 *   2. What should the developer do next?
 *
 * Use `steps` for specific, ordered next actions.
 */
export function EmptyState({
  title = "No data available",
  description,
  steps,
  action,
  icon,
  className,
  loading = false,
}: Props) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center py-16 text-center",
        "rounded-[4px] border border-dashed border-border bg-white/[0.01]",
        className
      )}
    >
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-[4px] border border-border bg-white/[0.02] text-muted">
        {loading ? (
          <RefreshCw size={18} className="animate-spin opacity-50" />
        ) : (
          (icon ?? <Database size={18} className="opacity-40" />)
        )}
      </div>

      <p className="text-section font-medium text-foreground mb-1">{title}</p>

      {description && (
        <p className="text-body text-muted max-w-sm leading-relaxed">
          {description}
        </p>
      )}

      {steps && steps.length > 0 && (
        <ol className="mt-4 space-y-2 text-left max-w-sm w-full px-4">
          {steps.map((step, i) =>
            step.href ? (
              <li key={i}>
                <Link
                  href={step.href}
                  className="flex items-start gap-2.5 text-body text-secondary hover:text-foreground transition-minimal group"
                >
                  <span className="text-meta text-muted tabular-nums shrink-0 mt-0.5 w-4">
                    {i + 1}.
                  </span>
                  <span className="flex items-center gap-1 leading-snug">
                    {step.text}
                    <ArrowRight
                      size={11}
                      className="shrink-0 opacity-0 group-hover:opacity-100 transition-minimal"
                    />
                  </span>
                </Link>
              </li>
            ) : (
              <li
                key={i}
                className="flex items-start gap-2.5 text-body text-muted"
              >
                <span className="text-meta tabular-nums shrink-0 mt-0.5 w-4">
                  {i + 1}.
                </span>
                <span className="leading-snug">{step.text}</span>
              </li>
            )
          )}
        </ol>
      )}

      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}
