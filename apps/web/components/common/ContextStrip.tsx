"use client";

/**
 * ContextStrip — context-aware breadcrumb and page header adapter.
 *
 * Reads URL params to understand where the user came from and what they
 * were looking at, then renders:
 *   1. A subtle breadcrumb: "Graph › auth.py › Current page"
 *   2. An optional context note: "Impact analysis for auth.py (from Graph)"
 *
 * URL params consumed:
 *   ?source=graph|flows|impact|files|ask   — originating page
 *   ?from=<filename>                        — human-readable label (e.g. "auth.py")
 *   ?file=<full/path.py>                    — full file path for deep linking
 *   ?node=<function_name>                   — specific function/symbol
 */

import React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

const SOURCE_LABELS: Record<string, string> = {
  graph:    "Graph",
  flow:     "Flows",
  flows:    "Flows",
  impact:   "Impact",
  files:    "Files",
  ask:      "Ask Repo",
  search:   "Ask Repo",
  agents:   "Agents",
  demo:     "Guided Demo",
  overview: "Overview",
};

const SOURCE_ROUTES: Record<string, string> = {
  graph:    "graph",
  flow:     "flows",
  flows:    "flows",
  impact:   "impact",
  files:    "files",
  ask:      "ask",
  search:   "ask",
  agents:   "agents",
  demo:     "guided-demo",
  overview: "",
};

type Props = {
  repoId: string;
  /** Override source. Falls back to ?source= param. */
  source?: string;
  /** Override label. Falls back to ?from= param. */
  label?: string;
  /** When true, also renders a context note below the breadcrumb. */
  showNote?: boolean;
  className?: string;
};

export function ContextStrip({
  repoId,
  source: sourceProp,
  label: labelProp,
  showNote = true,
  className,
}: Props) {
  const params = useSearchParams();

  const source   = sourceProp ?? params.get("source") ?? null;
  const label    = labelProp  ?? params.get("from")   ?? null;
  const filePath = params.get("file")  ?? null;
  const nodeName = params.get("node")  ?? null;

  if (!source) return null;

  const sourceLabel = SOURCE_LABELS[source] ?? source;
  const sourceRoute = SOURCE_ROUTES[source] ?? source;
  const sourceHref  = sourceRoute
    ? `/repos/${repoId}/${sourceRoute}`
    : `/repos/${repoId}`;

  // The most specific label available: node > from > filename from file path
  const displayLabel =
    nodeName ??
    label ??
    (filePath ? filePath.split("/").pop() : null);

  // Context note — adapts to what the user was doing
  const contextNote = buildContextNote(source, displayLabel, nodeName, filePath);

  return (
    <div className={cn("space-y-1 mb-4", className)}>
      {/* Breadcrumb */}
      <nav
        aria-label="Context breadcrumb"
        className="flex items-center gap-1.5 text-meta text-muted/50 font-medium"
      >
        <Link href={sourceHref} className="hover:text-muted transition-minimal">
          {sourceLabel}
        </Link>

        {displayLabel && (
          <>
            <ChevronRight size={10} className="opacity-30 shrink-0" />
            <span className="font-mono text-muted/70 truncate max-w-[220px]">
              {displayLabel}
            </span>
          </>
        )}

        <ChevronRight size={10} className="opacity-30 shrink-0" />
        <span className="text-muted/30">Current page</span>
      </nav>

      {/* Context note — subtle, one line */}
      {showNote && contextNote && (
        <p className="text-meta text-muted/50 leading-snug">{contextNote}</p>
      )}
    </div>
  );
}

/**
 * Build a one-line context note that explains what the user was doing,
 * why they arrived at this page, and references earlier insights.
 *
 * Language is unified across all sources:
 *   "derived from call graph"
 *   "identified via execution path"
 *   "inferred from dependency edges"
 */
function buildContextNote(
  source: string,
  label: string | null | undefined,
  node: string | null | undefined,
  file: string | null | undefined,
): string | null {
  const target = node ?? label ?? (file ? file.split("/").pop() : null);

  if (!target) return null;

  switch (source) {
    case "graph":
      return node
        ? `${node}() selected in Graph — previously classified via call graph degree. Now validating its impact on dependent modules.`
        : `${target} selected in Graph — identified via dependency edges. Continuing analysis here.`;

    case "flows":
    case "flow":
      return node
        ? `${node}() is on the traced execution path — identified via execution path analysis. Examining downstream consequences.`
        : `${target} traced in Flows — part of an identified execution chain. Continuing analysis here.`;

    case "impact":
      return node
        ? `${node}() was flagged as an affected component — derived from call graph impact analysis. Now inspecting further.`
        : `${target} was flagged as affected — inferred from dependency edges. Continuing analysis here.`;

    case "files":
      return `${target} opened from Files — examining structural context derived from static analysis.`;

    case "overview":
      return `${target} selected from Overview — previously identified as part of the primary execution path.`;

    default:
      return null;
  }
}
