"use client";

/**
 * useGraphState — tracks graph statistics over time and detects deltas.
 *
 * Persists the previous graph snapshot in sessionStorage so that after
 * a re-index the system can surface:
 *   "3 new edges detected after re-index"
 *   "Graph density improved from sparse → moderate"
 *   "No significant change — graph already complete"
 *
 * Usage:
 *   const { delta, recordSnapshot } = useGraphState(repoId);
 *   // delta is null on first visit, populated on subsequent visits
 */

import { useCallback, useEffect, useState } from "react";

export interface GraphSnapshot {
  nodeCount:     number;
  edgeCount:     number;
  resolvedEdges: number;
  isSparse:      boolean;
  density:       number | null;
  recordedAt:    number; // Date.now()
}

export interface GraphDelta {
  nodesDiff:    number;   // positive = added, negative = removed
  edgesDiff:    number;
  resolvedDiff: number;
  densityBefore: number | null;
  densityAfter:  number | null;
  sparseBefore:  boolean;
  sparseAfter:   boolean;
  /** Short one-liner for the Verified section */
  summary:       string;
  /** Richer summary that includes affected layer context */
  contextualSummary: string;
  isImprovement: boolean;
  isRegression:  boolean;
  /** When isRegression: likely cause of the regression */
  regressionCause?: string;
  /** When isRegression: suggested recovery action */
  regressionFix?:   string;
  /** Confidence note linking the delta to its data source */
  confidenceNote:   string;
  /** True when no structural change was detected across runs */
  isStable:         boolean;
}

function storageKey(repoId: string) {
  return `repobrain:graph:${repoId}`;
}

function loadSnapshot(repoId: string): GraphSnapshot | null {
  try {
    const raw = sessionStorage.getItem(storageKey(repoId));
    return raw ? (JSON.parse(raw) as GraphSnapshot) : null;
  } catch {
    return null;
  }
}

function saveSnapshot(repoId: string, snap: GraphSnapshot): void {
  try {
    sessionStorage.setItem(storageKey(repoId), JSON.stringify(snap));
  } catch {
    // sessionStorage unavailable (SSR guard, private mode) — silently skip
  }
}

function buildDelta(prev: GraphSnapshot, curr: GraphSnapshot): GraphDelta {
  const nodesDiff    = curr.nodeCount     - prev.nodeCount;
  const edgesDiff    = curr.edgeCount     - prev.edgeCount;
  const resolvedDiff = curr.resolvedEdges - prev.resolvedEdges;

  const densityBefore = prev.density;
  const densityAfter  = curr.density;
  const sparseBefore  = prev.isSparse;
  const sparseAfter   = curr.isSparse;

  const isRegression =
    edgesDiff < -2 ||
    (resolvedDiff < -2) ||
    (!sparseBefore && sparseAfter);

  const isImprovement =
    !isRegression && (
      edgesDiff > 0 ||
      resolvedDiff > 0 ||
      nodesDiff > 0 ||
      (sparseBefore && !sparseAfter)
    );

  // ── Short summary ──────────────────────────────────────────────────────────
  let summary: string;

  if (isRegression) {
    if (!sparseBefore && sparseAfter) {
      summary = `Graph became sparse — relationships may have been lost`;
    } else {
      summary = `${Math.abs(edgesDiff)} edge${Math.abs(edgesDiff) !== 1 ? "s" : ""} removed — graph coverage reduced`;
    }
  } else if (sparseBefore && !sparseAfter) {
    summary = `Graph density improved from sparse → ${densityAfter && densityAfter > 0.5 ? "strong" : "moderate"}`;
  } else if (edgesDiff > 0 && nodesDiff > 0) {
    summary = `${nodesDiff} new node${nodesDiff !== 1 ? "s" : ""} and ${edgesDiff} new edge${edgesDiff !== 1 ? "s" : ""} detected`;
  } else if (edgesDiff > 0) {
    summary = `${edgesDiff} new edge${edgesDiff !== 1 ? "s" : ""} detected after re-index`;
  } else if (nodesDiff > 0) {
    summary = `${nodesDiff} new node${nodesDiff !== 1 ? "s" : ""} detected after re-index`;
  } else {
    summary = "No structural changes detected across runs";
  }

  // ── Contextual summary — layer-aware ──────────────────────────────────────
  let contextualSummary: string;

  if (isRegression) {
    if (!sparseBefore && sparseAfter) {
      contextualSummary = `Graph became sparse — service layer connections may have been lost during re-parse (call graph)`;
    } else {
      contextualSummary = `${Math.abs(edgesDiff)} relationship${Math.abs(edgesDiff) !== 1 ? "s" : ""} removed — dependency coverage reduced (call graph comparison)`;
    }
  } else if (sparseBefore && !sparseAfter) {
    const layer = densityAfter && densityAfter > 0.5 ? "service and route layers" : "dependency layer";
    contextualSummary = `Graph density improved — ${layer} connections expanded (call graph analysis)`;
  } else if (edgesDiff > 0 && nodesDiff > 0) {
    contextualSummary = `${nodesDiff} new component${nodesDiff !== 1 ? "s" : ""} and ${edgesDiff} new relationship${edgesDiff !== 1 ? "s" : ""} identified — analysis reflects updated codebase structure (dependency edges)`;
  } else if (edgesDiff > 0) {
    contextualSummary = `${edgesDiff} new relationship${edgesDiff !== 1 ? "s" : ""} identified — dependency coverage expanded (call graph)`;
  } else if (nodesDiff > 0) {
    contextualSummary = `${nodesDiff} new component${nodesDiff !== 1 ? "s" : ""} identified — codebase scope expanded (dependency edges)`;
  } else {
    contextualSummary = "No structural changes detected across runs — analysis reflects current codebase state";
  }

  // ── Regression cause + fix ────────────────────────────────────────────────
  let regressionCause: string | undefined;
  let regressionFix:   string | undefined;

  if (isRegression) {
    if (!sparseBefore && sparseAfter) {
      regressionCause = "File parsing may be incomplete or source files were removed";
      regressionFix   = "Re-run full indexing to restore relationship coverage";
    } else if (edgesDiff < 0) {
      regressionCause = `Partial re-parse may have dropped ${Math.abs(edgesDiff)} previously detected edge${Math.abs(edgesDiff) !== 1 ? "s" : ""}`;
      regressionFix   = "Re-run indexing with full parse depth to restore coverage";
    } else {
      regressionCause = "Indexing may have been interrupted or completed with reduced scope";
      regressionFix   = "Re-run full indexing to restore previous coverage";
    }
  }

  // ── Confidence note ───────────────────────────────────────────────────────
  const resolvedRatio = curr.resolvedEdges / Math.max(curr.edgeCount, 1);
  let confidenceNote: string;

  if (resolvedRatio >= 0.8) {
    confidenceNote = "High confidence — derived from verified call graph edges";
  } else if (resolvedRatio >= 0.4) {
    confidenceNote = "Moderate confidence — mix of verified and inferred edges";
  } else {
    confidenceNote = "Low confidence — relationships inferred from imports, may be incomplete. Impact analysis may not reflect full dependency scope";
  }

  // When confidence is low, append a qualification to the contextual summary
  if (resolvedRatio < 0.4 && !isRegression) {
    contextualSummary += " — low confidence, verify by re-indexing";
  }

  const isStable = !isImprovement && !isRegression;

  return {
    nodesDiff,
    edgesDiff,
    resolvedDiff,
    densityBefore,
    densityAfter,
    sparseBefore,
    sparseAfter,
    summary,
    contextualSummary,
    isImprovement,
    isRegression,
    isStable,
    regressionCause,
    regressionFix,
    confidenceNote,
  };
}

export function useGraphState(repoId: string) {
  const [delta, setDelta] = useState<GraphDelta | null>(null);

  /**
   * Call this whenever fresh graph data arrives.
   * Compares against the stored snapshot and computes a delta.
   */
  const recordSnapshot = useCallback(
    (snap: Omit<GraphSnapshot, "recordedAt">) => {
      const current: GraphSnapshot = { ...snap, recordedAt: Date.now() };
      const previous = loadSnapshot(repoId);

      if (previous) {
        const d = buildDelta(previous, current);
        setDelta(d);
      }

      saveSnapshot(repoId, current);
    },
    [repoId]
  );

  return { delta, recordSnapshot };
}
