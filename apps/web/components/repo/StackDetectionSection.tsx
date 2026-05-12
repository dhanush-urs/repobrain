"use client";

import { useState, useCallback } from "react";
import { Check, Copy } from "lucide-react";
import { Skeleton } from "@/components/common/Skeleton";

type Props = {
  /**
   * undefined → loading (show skeleton)
   * null      → failed/unavailable (do not render)
   * {}        → valid empty repo (do not render)
   * entries   → render stack categories
   */
  stack: Record<string, string[]> | undefined | null;
};

function CategoryBlock({
  category,
  techs,
}: {
  category: string;
  techs: string[];
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = useCallback(() => {
    const text = `${category}:\n${techs.join("\n")}`;
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  }, [category, techs]);

  return (
    <div className="surface-flat p-4 rounded-[4px] relative">
      {/* Copy button — keyboard-navigable, aria-labelled, visible focus ring */}
      <button
        type="button"
        onClick={handleCopy}
        aria-label={`Copy ${category} stack`}
        className="absolute top-3 right-3 p-1.5 rounded hover:bg-accent/60 transition-minimal focus:outline-none focus:ring-2 focus:ring-info focus:ring-offset-1 focus:ring-offset-transparent"
      >
        {copied ? (
          <Check size={13} className="text-success" aria-hidden="true" />
        ) : (
          <Copy size={13} className="text-muted" aria-hidden="true" />
        )}
        <span className="sr-only">{copied ? "Copied" : `Copy ${category} stack`}</span>
      </button>

      {/* Category label */}
      <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary mb-3 pr-8">
        {category}
      </div>

      {/* Technology list — monospace */}
      <ul className="space-y-1">
        {techs.map((tech) => (
          <li key={tech} className="font-mono text-[13px] text-foreground leading-snug">
            {tech}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function StackDetectionSection({ stack }: Props) {
  // Loading state — show skeleton grid at expected dimensions
  if (stack === undefined) {
    return (
      <div className="space-y-4">
        <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
          Smart Stack Detection
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Skeleton className="h-28 w-full rounded-[4px]" />
          <Skeleton className="h-28 w-full rounded-[4px]" />
          <Skeleton className="h-28 w-full rounded-[4px]" />
        </div>
      </div>
    );
  }

  // Empty — show placeholder so the section is always visible
  if (!stack || Object.keys(stack).length === 0) {
    return (
      <div className="space-y-4">
        <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
          Smart Stack Detection
        </div>
        <div className="surface-flat p-4 rounded-[4px]">
          <p className="text-meta text-muted">
            Nothing detected yet — stack analysis runs after indexing completes.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="text-[10px] font-bold uppercase tracking-widest text-tertiary">
        Smart Stack Detection
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {Object.entries(stack).map(([category, techs]) =>
          techs.length > 0 ? (
            <CategoryBlock key={category} category={category} techs={techs} />
          ) : null
        )}
      </div>
    </div>
  );
}
