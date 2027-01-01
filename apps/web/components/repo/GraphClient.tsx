"use client";

import React, {
  useState,
  useEffect,
  useRef,
  useMemo,
  useCallback,
} from "react";
import Link from "next/link";
import {
  Search,
  Workflow,
  Network,
  Zap,
  FileCode,
  X,
  ChevronRight,
  GitBranch,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/common/Button";
import { EmptyState } from "@/components/common/EmptyState";
import { useGraphState } from "@/hooks/useGraphState";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type GraphNode = {
  id: string;
  path?: string;
  label?: string;
  node_type?: string;
  file_id?: string;
  inbound_count?: number;
  outbound_count?: number;
  is_entrypoint?: boolean;
  language?: string;
  line_count?: number;
};

export type GraphEdge = {
  source: string;
  target: string;
  edge_type?: string;
};

type LayoutNode = GraphNode & {
  x: number;
  y: number;
  vx: number;
  vy: number;
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const W = 900;
const H = 560;
const PADDING = 60;
const SIM_ITERATIONS = 80;
const REPULSION = 8000;
const SPRING_STRENGTH = 0.08;
const IDEAL_DIST = 120;
const GRAVITY = 0.02;
const DAMPING = 0.85;

const NODE_COLORS: Record<string, string> = {
  entrypoint: "#ef4444",
  route_handler: "#3b82f6",
  service: "#8b5cf6",
  repository: "#22c55e",
  model: "#22c55e",
  middleware: "#f59e0b",
  utility: "#64748b",
  module: "#3b82f6",
  config: "#64748b",
  frontend: "#f59e0b",
  placeholder: "#334155", // muted slate — visually distinct from real nodes
  default: "#6366f1",
};

function nodeColor(type?: string): string {
  return NODE_COLORS[type ?? "default"] ?? NODE_COLORS.default;
}

function nodeRadius(node: GraphNode): number {
  const degree = (node.inbound_count ?? 0) + (node.outbound_count ?? 0);
  return Math.min(36, Math.max(14, 14 + degree * 1.5));
}

/**
 * Normalizes node/edge IDs to filename to ensure matching across different path formats.
 */
function normalizeId(id: string | number | undefined): string {
  if (!id) return "";
  const clean = id
    .toString()
    .replace(/^\.?\//, "")
    .replace(/\\/g, "/")
    .toLowerCase()
    .trim();
  return clean.split("/").pop() ?? "";
}

/**
 * Maps node types to architectural layers for filtering.
 */
function getNodeLayer(node: GraphNode): "compile" | "runtime" | "other" {
  const type = (node.node_type ?? "").toLowerCase();
  if (["module", "file", "config"].includes(type)) return "compile";
  if (["service", "api", "handler"].includes(type)) return "runtime";
  return "other";
}

// ---------------------------------------------------------------------------
// Force-directed layout (pure JS)
// ---------------------------------------------------------------------------

function runSimulation(nodes: LayoutNode[], edges: GraphEdge[]): LayoutNode[] {
  const degreeSet = new Set<string>();
  for (const e of edges) {
    degreeSet.add(e.source);
    degreeSet.add(e.target);
  }

  const connected = nodes
    .filter((n) => degreeSet.has(n.id))
    .map((n) => ({ ...n }));
  const isolated = nodes
    .filter((n) => !degreeSet.has(n.id))
    .map((n) => ({ ...n }));

  // Reserve a clean lower grid when there are isolated nodes so nothing piles into corners
  const hasIsolated = isolated.length > 0;
  const connTop = 48;
  const connBottom = hasIsolated
    ? isolated.length > 24
      ? H * 0.56
      : H * 0.68
    : H - PADDING;
  const connLeft = PADDING;
  const connRight = W - PADDING;
  const cx = (connLeft + connRight) / 2;
  const cy = (connTop + connBottom) / 2;

  if (connected.length > 0) {
    const idxById = new Map<string, number>(connected.map((n, i) => [n.id, i]));
    const radiusX = Math.max(80, (connRight - connLeft) * 0.38);
    const radiusY = Math.max(60, (connBottom - connTop) * 0.36);

    // Deterministic circular initial placement for the connected subgraph
    connected.forEach((n, i) => {
      const angle = (2 * Math.PI * i) / connected.length;
      n.x = cx + radiusX * Math.cos(angle);
      n.y = cy + radiusY * Math.sin(angle);
      n.vx = 0;
      n.vy = 0;
    });

    const repScale = Math.max(
      1200,
      4000 / Math.sqrt(Math.max(1, connected.length))
    );
    const maxStep = 18;

    for (let iter = 0; iter < 140; iter++) {
      const alpha = Math.max(0.05, 1 - iter / 140);

      // Pairwise repulsion + collision separation
      for (let i = 0; i < connected.length; i++) {
        for (let j = i + 1; j < connected.length; j++) {
          const a = connected[i];
          const b = connected[j];
          const dx = b.x - a.x || 0.01;
          const dy = b.y - a.y || 0.01;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          const minDist = nodeRadius(a) + nodeRadius(b) + 18;
          let force = (repScale / (dist * dist)) * alpha;
          if (dist < minDist) {
            force += (minDist - dist) * 0.35;
          }
          const fx = (dx / dist) * force;
          const fy = (dy / dist) * force;
          a.vx -= fx;
          a.vy -= fy;
          b.vx += fx;
          b.vy += fy;
        }
      }

      // Spring attraction along edges
      for (const edge of edges) {
        const ai = idxById.get(edge.source);
        const bi = idxById.get(edge.target);
        if (ai === undefined || bi === undefined) continue;
        const a = connected[ai];
        const b = connected[bi];
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        const force = (dist - 95) * SPRING_STRENGTH * alpha;
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        a.vx += fx;
        a.vy += fy;
        b.vx -= fx;
        b.vy -= fy;
      }

      // Gentle center gravity
      for (const n of connected) {
        n.vx += (cx - n.x) * GRAVITY * alpha;
        n.vy += (cy - n.y) * GRAVITY * alpha;
      }

      // Integrate with damping + velocity clamp + bounds
      for (const n of connected) {
        n.vx *= DAMPING;
        n.vy *= DAMPING;
        const speed = Math.sqrt(n.vx * n.vx + n.vy * n.vy);
        if (speed > maxStep) {
          n.vx = (n.vx / speed) * maxStep;
          n.vy = (n.vy / speed) * maxStep;
        }
        n.x = Math.min(connRight, Math.max(connLeft, n.x + n.vx));
        n.y = Math.min(connBottom, Math.max(connTop, n.y + n.vy));
      }
    }
  }

  // Place isolated (degree-0) nodes in an evenly spaced non-overlapping grid
  if (hasIsolated) {
    const gridLeft = 44;
    const gridRight = W - 44;
    const gridTop = connected.length > 0 ? connBottom + 44 : 60;
    const gridBottom = H - 52;
    const availW = Math.max(100, gridRight - gridLeft);
    const availH = Math.max(60, gridBottom - gridTop);
    const aspect = availW / availH;
    const cols = Math.max(
      1,
      Math.min(isolated.length, Math.ceil(Math.sqrt(isolated.length * aspect)))
    );
    const rows = Math.max(1, Math.ceil(isolated.length / cols));
    const stepX = cols > 1 ? availW / (cols - 1) : 0;
    const stepY = rows > 1 ? availH / (rows - 1) : 0;

    isolated.forEach((n, i) => {
      const col = i % cols;
      const row = Math.floor(i / cols);
      n.x = cols > 1 ? gridLeft + col * stepX : W / 2;
      n.y = rows > 1 ? gridTop + row * stepY : (gridTop + gridBottom) / 2;
      n.vx = 0;
      n.vy = 0;
    });
  }

  return [...connected, ...isolated];
}

// ---------------------------------------------------------------------------
// Insight helpers — derive meaning from graph structure
// ---------------------------------------------------------------------------

type ConnectivityLevel = "low" | "medium" | "high";
type ArchitecturalRole =
  | "entrypoint"
  | "hub"
  | "service"
  | "leaf"
  | "utility"
  | "unknown";

function connectivityLevel(
  inbound: number,
  outbound: number
): ConnectivityLevel {
  const total = inbound + outbound;
  if (total >= 10) return "high";
  if (total >= 4) return "medium";
  return "low";
}

function connectivityLabel(level: ConnectivityLevel): string {
  switch (level) {
    case "high":
      return "High connectivity";
    case "medium":
      return "Moderate connectivity";
    case "low":
      return "Low connectivity";
  }
}

function connectivityColor(level: ConnectivityLevel): string {
  switch (level) {
    case "high":
      return "bg-critical/10 text-critical border border-critical/20";
    case "medium":
      return "bg-warning/10 text-warning border border-warning/20";
    case "low":
      return "bg-white/[0.04] text-muted border border-border";
  }
}

function connectivityBasis(inbound: number, outbound: number): string {
  return `${inbound} inbound, ${outbound} outbound — based on code relationships`;
}

function architecturalRole(node: GraphNode): ArchitecturalRole {
  if (node.is_entrypoint || node.node_type === "entrypoint")
    return "entrypoint";
  const inbound = node.inbound_count ?? 0;
  const outbound = node.outbound_count ?? 0;
  if (inbound >= 5 && outbound >= 3) return "hub";
  if (inbound >= 3 && outbound <= 1) return "service";
  if (inbound === 0 && outbound >= 2) return "leaf";
  if (["utility", "config"].includes(node.node_type ?? "")) return "utility";
  return "unknown";
}

/** One-line role label — tightened product-level phrasing. */
function roleLabel(role: ArchitecturalRole, node: GraphNode): string {
  const inbound = node.inbound_count ?? 0;
  const outbound = node.outbound_count ?? 0;
  switch (role) {
    case "entrypoint":
      return "Application entry point — identified from code structure";
    case "hub":
      return `High-connectivity hub (${inbound} in, ${outbound} out) — central to execution`;
    case "service":
      return `Shared service (${inbound} caller${inbound !== 1 ? "s" : ""}) — based on code relationships`;
    case "leaf":
      return "Leaf module — no dependents, based on code dependencies";
    case "utility":
      return "Utility module — inferred from module usage patterns";
    default:
      return `${inbound} inbound, ${outbound} outbound — based on code relationships`;
  }
}

function roleDescription(role: ArchitecturalRole, node: GraphNode): string {
  const filename = node.path?.split("/").pop() ?? "this file";
  switch (role) {
    case "entrypoint":
      return `${filename} is an application entry point — execution starts here. Changes affect all downstream modules.`;
    case "hub":
      return `${filename} is a high-connectivity hub — ${node.inbound_count ?? 0} modules depend on it based on code relationships. Changes here cascade widely.`;
    case "service":
      return `${filename} is a shared service — called by ${node.inbound_count ?? 0} other modules, inferred from module usage. Treat as a stable interface.`;
    case "leaf":
      return `${filename} is a leaf module — it uses ${node.outbound_count ?? 0} code dependencies but nothing depends on it. Lower blast radius.`;
    case "utility":
      return `${filename} is a utility module — inferred from module usage patterns. Changes may have broad but shallow impact.`;
    default:
      return `${filename} has ${node.inbound_count ?? 0} inbound and ${node.outbound_count ?? 0} outbound code dependencies.`;
  }
}

function impactSummary(node: GraphNode): string {
  const inbound = node.inbound_count ?? 0;
  const outbound = node.outbound_count ?? 0;
  if (inbound === 0 && outbound === 0) {
    return "No dependencies detected — isolated component.";
  }
  if (inbound === 0) {
    return `No dependents — changes here won't break callers. Uses ${outbound} code ${outbound !== 1 ? "dependencies" : "dependency"}.`;
  }
  // Merged: impact + execution paths estimate
  const pathLow = inbound;
  const pathHigh = Math.round(inbound * 1.5);
  return `Affects ${inbound} module${inbound !== 1 ? "s" : ""} — appears in ~${pathLow} execution path${pathLow !== 1 ? "s" : ""} (estimated).`;
}

/** One-line classification — tight product-level phrasing. */
function classificationLine(
  role: ArchitecturalRole,
  node: GraphNode
): string | null {
  const inbound = node.inbound_count ?? 0;
  const outbound = node.outbound_count ?? 0;
  switch (role) {
    case "entrypoint":
      return "Entry point — all downstream modules depend on this.";
    case "hub":
      return `High-connectivity hub (${inbound} in, ${outbound} out) — central to execution.`;
    case "service":
      return `Shared service (${inbound} caller${inbound !== 1 ? "s" : ""}) — stable interface.`;
    case "leaf":
      return "Leaf module — no dependents, lower blast radius.";
    case "utility":
      return "Utility module — broad but shallow impact.";
    default:
      return inbound + outbound > 0
        ? `${inbound + outbound} code connections — moderate structural importance.`
        : null;
  }
}

// ---------------------------------------------------------------------------
// NodeDetailPanel
// ---------------------------------------------------------------------------

function NodeDetailPanel({
  node,
  repoId,
  onClose,
}: {
  node: GraphNode;
  repoId: string;
  onClose: () => void;
}) {
  const filename = node.path?.split("/").pop() ?? node.label ?? node.id;
  const color = nodeColor(node.node_type);
  const inbound = node.inbound_count ?? 0;
  const outbound = node.outbound_count ?? 0;

  const connLevel = connectivityLevel(inbound, outbound);
  const role = architecturalRole(node);
  const roleDesc = roleDescription(role, node);
  const impact = impactSummary(node);
  const connBasis = connectivityBasis(inbound, outbound);
  const roleLbl = roleLabel(role, node);
  const classLine = classificationLine(role, node);

  // Build enriched URL params for cross-page navigation
  const ctxParams = [
    `source=graph`,
    `from=${encodeURIComponent(filename)}`,
    node.path ? `file=${encodeURIComponent(node.path)}` : null,
  ]
    .filter(Boolean)
    .join("&");

  return (
    <aside className="w-72 shrink-0 border border-border rounded-[4px] bg-card flex flex-col overflow-y-auto max-h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 h-12 border-b border-border">
        <span className="text-[11px] font-medium uppercase tracking-widest text-muted">
          Node Detail
        </span>
        <button
          onClick={onClose}
          className="text-muted hover:text-foreground interactive-click"
          aria-label="Close detail panel"
        >
          <X size={14} />
        </button>
      </div>

      {/* One-line impact summary — immediately visible without scrolling */}
      {inbound > 0 && (
        <div
          className={cn(
            "px-4 py-2 border-b border-border text-meta",
            inbound >= 5
              ? "bg-critical/[0.04] text-critical"
              : "bg-warning/[0.03] text-warning"
          )}
        >
          Changes here affect <span className="font-semibold">{inbound}</span>{" "}
          dependent module{inbound !== 1 ? "s" : ""}
        </div>
      )}

      {/* Classification line — intelligent system observation */}
      {classLine && (
        <div className="px-4 py-2 border-b border-border bg-white/[0.01]">
          <p className="text-meta text-secondary leading-snug">{classLine}</p>
        </div>
      )}

      <div className="flex-1 p-4 space-y-4 overflow-y-auto">
        {/* Type + connectivity badges */}
        <div className="flex items-center gap-2 flex-wrap">
          <span
            className="inline-flex items-center px-2 py-0.5 rounded-[3px] text-[10px] font-medium uppercase tracking-wider border"
            style={{ color, borderColor: color, backgroundColor: `${color}18` }}
          >
            {node.node_type ?? "unknown"}
          </span>
          {node.is_entrypoint && (
            <span className="inline-flex items-center px-2 py-0.5 rounded-[3px] text-[10px] font-medium uppercase tracking-wider border border-[#ef4444]/30 text-[#ef4444] bg-[#ef4444]/10">
              entrypoint
            </span>
          )}
          <span
            className={cn(
              "inline-flex items-center px-2 py-0.5 rounded-[3px] text-[10px] font-medium uppercase tracking-wider",
              connectivityColor(connLevel)
            )}
            title={connBasis}
          >
            {connectivityLabel(connLevel)}
          </span>
        </div>

        {/* Filename */}
        <div>
          <p className="text-[11px] text-muted uppercase tracking-widest mb-1">
            File
          </p>
          <p className="text-body font-medium text-foreground font-mono truncate">
            {filename}
          </p>
        </div>

        {/* Full path */}
        {node.path && (
          <div>
            <p className="text-[11px] text-muted uppercase tracking-widest mb-1">
              Path
            </p>
            <p className="text-meta text-secondary font-mono break-all leading-relaxed">
              {node.path}
            </p>
          </div>
        )}

        {/* Stats row */}
        <div className="grid grid-cols-2 gap-2">
          <div className="rounded-[4px] border border-border bg-white/[0.02] p-2.5">
            <p className="text-[10px] text-muted uppercase tracking-widest mb-1">
              Inbound
            </p>
            <p className="text-section font-medium text-foreground">
              {inbound}
            </p>
            <p className="text-meta text-muted">dependents</p>
          </div>
          <div className="rounded-[4px] border border-border bg-white/[0.02] p-2.5">
            <p className="text-[10px] text-muted uppercase tracking-widest mb-1">
              Outbound
            </p>
            <p className="text-section font-medium text-foreground">
              {outbound}
            </p>
            <p className="text-meta text-muted">dependencies</p>
          </div>
        </div>

        {/* ── INSIGHT LAYER ─────────────────────────────────────────── */}

        {/* Architectural role */}
        <div className="rounded-[4px] border border-border bg-white/[0.01] p-3 space-y-1">
          <p className="text-[10px] text-muted uppercase tracking-widest">
            Why this node matters
          </p>
          <p className="text-meta text-info/70 leading-snug italic">
            {roleLbl}
          </p>
          <p className="text-meta text-secondary leading-snug">{roleDesc}</p>
        </div>

        {/* Impact summary */}
        <div className="rounded-[4px] border border-border bg-white/[0.01] p-3 space-y-1">
          <p className="text-[10px] text-muted uppercase tracking-widest">
            Change impact
          </p>
          <p className="text-meta text-secondary leading-snug">{impact}</p>
        </div>

        {/* Language / line count */}
        {(node.language || node.line_count) && (
          <div className="flex items-center gap-4 text-body text-secondary">
            {node.language && (
              <span className="flex items-center gap-1.5">
                <FileCode size={12} className="text-muted" />
                {node.language}
              </span>
            )}
            {node.line_count && (
              <span className="flex items-center gap-1.5">
                <GitBranch size={12} className="text-muted" />
                {node.line_count} lines
              </span>
            )}
          </div>
        )}

        {/* Action buttons — enriched with file + node context */}
        <div className="space-y-2 pt-1 border-t border-border">
          {node.file_id && (
            <Link
              href={`/repos/${repoId}/files/${node.file_id}?${ctxParams}`}
              className="block"
            >
              <Button
                variant="secondary"
                size="sm"
                className="w-full justify-start gap-2"
              >
                <FileCode size={12} />
                Open file
              </Button>
            </Link>
          )}

          {node.path && (
            <>
              <Link
                href={`/repos/${repoId}/flows?mode=file&query=${encodeURIComponent(node.path)}&${ctxParams}`}
                className="block"
              >
                <Button
                  variant="secondary"
                  size="sm"
                  className="w-full justify-start gap-2"
                >
                  <Workflow size={12} />
                  Trace execution from here
                </Button>
              </Link>

              <Link
                href={`/repos/${repoId}/impact?target=${encodeURIComponent(node.path)}&${ctxParams}`}
                className="block"
              >
                <Button
                  variant="secondary"
                  size="sm"
                  className="w-full justify-start gap-2"
                >
                  <Zap size={12} />
                  Simulate change impact
                </Button>
              </Link>

              <Link
                href={`/repos/${repoId}/ask?q=${encodeURIComponent("Explain " + node.path)}&${ctxParams}`}
                className="block"
              >
                <Button
                  variant="secondary"
                  size="sm"
                  className="w-full justify-start gap-2"
                >
                  <Search size={12} />
                  Ask about this file
                </Button>
              </Link>
            </>
          )}
        </div>

        {/* Traceability note */}
        <p className="text-meta text-muted/50 leading-relaxed">
          Based on code relationships. Runtime behavior may differ.
        </p>
      </div>
    </aside>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

type Props = {
  repoId: string;
  initialData: any;
};

type FilterMode = "all" | "compile" | "runtime";

export function GraphClient({ repoId, initialData }: Props) {
  const svgRef = useRef<SVGSVGElement>(null);

  // Parse and normalize initial data
  const { rawNodes, rawEdges } = useMemo(() => {
    const nodes = Array.isArray(initialData?.nodes)
      ? initialData.nodes.filter(
          (n: any) => n && typeof n.id === "string" && n.id.length > 0
        )
      : [];

    const edges = Array.isArray(initialData?.edges)
      ? initialData.edges.filter(
          (e: any) =>
            e && typeof e.source === "string" && typeof e.target === "string"
        )
      : [];

    // Step 1: Normalize IDs for consistent matching
    const normalizedNodes = nodes.map((n: any) => ({
      ...n,
      id: normalizeId(n.id),
    }));

    const normalizedEdges = edges.map((e: any) => ({
      ...e,
      source: normalizeId(e.source),
      target: normalizeId(e.target),
    }));

    // Step 2: Deduplicate nodes by normalized id (backend can return dups)
    const seenNodeIds = new Set<string>();
    const dedupedNodes = normalizedNodes.filter((n: any) => {
      if (seenNodeIds.has(n.id)) return false;
      seenNodeIds.add(n.id);
      return true;
    });

    // Step 3: Recalculate inbound/outbound counts based on normalized graph
    const finalNodes = dedupedNodes.map((n: any) => ({
      ...n,
      inbound_count: normalizedEdges.filter((e: any) => e.target === n.id)
        .length,
      outbound_count: normalizedEdges.filter((e: any) => e.source === n.id)
        .length,
    }));

    return { rawNodes: finalNodes, rawEdges: normalizedEdges };
  }, [initialData]);

  // Graph state tracking — detects deltas after re-index
  const { delta, recordSnapshot } = useGraphState(repoId);

  // Record snapshot on mount so next visit can compute a delta
  useEffect(() => {
    if (rawNodes.length === 0) return;
    const resolvedEdges = initialData?.total_resolved_edges ?? rawEdges.length;
    const isSparse = initialData?.graph_stats?.sparse ?? rawNodes.length < 5;
    const density = initialData?.graph_stats?.density ?? null;
    recordSnapshot({
      nodeCount: rawNodes.length,
      edgeCount: rawEdges.length,
      resolvedEdges,
      isSparse,
      density,
    });
  }, [rawNodes.length, rawEdges.length]); // eslint-disable-line react-hooks/exhaustive-deps

  // Filter + search state
  const [filterMode, setFilterMode] = useState<FilterMode>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);

  // Pan / zoom state
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [zoom, setZoom] = useState(1);
  const isPanning = useRef(false);
  const panStart = useRef({ x: 0, y: 0 });
  const panOrigin = useRef({ x: 0, y: 0 });

  // Tooltip
  const [tooltip, setTooltip] = useState<{
    x: number;
    y: number;
    text: string;
  } | null>(null);

  // Layout nodes (after simulation)
  const [layoutNodes, setLayoutNodes] = useState<LayoutNode[]>([]);

  // Filter nodes by mode
  const filteredNodes = useMemo<GraphNode[]>(() => {
    let nodes = rawNodes;
    if (filterMode === "compile") {
      nodes = nodes.filter((n: any) => getNodeLayer(n) === "compile");
    } else if (filterMode === "runtime") {
      nodes = nodes.filter((n: any) => getNodeLayer(n) === "runtime");
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      nodes = nodes.filter(
        (n: any) =>
          (n.path ?? "").toLowerCase().includes(q) ||
          (n.label ?? "").toLowerCase().includes(q) ||
          (n.node_type ?? "").toLowerCase().includes(q)
      );
    }
    return nodes;
  }, [rawNodes, filterMode, searchQuery]);

  const filteredNodeIds = useMemo(
    () => new Set(filteredNodes.map((n: any) => n.id)),
    [filteredNodes]
  );

  const filteredEdges = useMemo<GraphEdge[]>(
    () =>
      rawEdges.filter(
        (e: any) =>
          filteredNodeIds.has(e.source) && filteredNodeIds.has(e.target)
      ),
    [rawEdges, filteredNodeIds]
  );

  // Run simulation whenever filtered nodes/edges change
  useEffect(() => {
    if (filteredNodes.length === 0) {
      setLayoutNodes([]);
      return;
    }
    const initial: LayoutNode[] = filteredNodes.map((n) => ({
      ...n,
      x: PADDING + Math.random() * (W - PADDING * 2),
      y: PADDING + Math.random() * (H - PADDING * 2),
      vx: 0,
      vy: 0,
    }));
    const result = runSimulation(initial, filteredEdges);
    setLayoutNodes(result);
  }, [filteredNodes, filteredEdges]);

  // Build lookup map for layout positions
  const layoutById = useMemo<Map<string, LayoutNode>>(
    () => new Map(layoutNodes.map((n) => [n.id, n])),
    [layoutNodes]
  );

  // Connected node ids for selected node
  const connectedIds = useMemo<Set<string>>(() => {
    if (!selectedNode) return new Set();
    const ids = new Set<string>();
    for (const e of filteredEdges) {
      if (e.source === selectedNode.id) ids.add(e.target);
      if (e.target === selectedNode.id) ids.add(e.source);
    }
    return ids;
  }, [selectedNode, filteredEdges]);

  // Stats
  const inferredCount = useMemo(
    () => rawEdges.filter((e: any) => e.edge_type === "inferred").length,
    [rawEdges]
  );

  // ---------------------------------------------------------------------------
  // Interaction handlers
  // ---------------------------------------------------------------------------

  const handleNodeClick = useCallback((node: GraphNode) => {
    setSelectedNode((prev) => (prev?.id === node.id ? null : node));
  }, []);

  const handleCanvasMouseDown = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      if ((e.target as SVGElement).closest("[data-node]")) return;
      isPanning.current = true;
      panStart.current = { x: e.clientX, y: e.clientY };
      panOrigin.current = { ...pan };
    },
    [pan]
  );

  const handleCanvasMouseMove = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      if (!isPanning.current) return;
      const dx = e.clientX - panStart.current.x;
      const dy = e.clientY - panStart.current.y;
      setPan({ x: panOrigin.current.x + dx, y: panOrigin.current.y + dy });
    },
    []
  );

  const handleCanvasMouseUp = useCallback(() => {
    isPanning.current = false;
  }, []);

  const handleCanvasClick = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      if ((e.target as SVGElement).closest("[data-node]")) return;
      setSelectedNode(null);
    },
    []
  );

  const handleWheel = useCallback((e: React.WheelEvent<SVGSVGElement>) => {
    e.preventDefault();
    setZoom((z) => Math.min(3, Math.max(0.3, z - e.deltaY * 0.001)));
  }, []);

  // ---------------------------------------------------------------------------
  // Render helpers
  // ---------------------------------------------------------------------------

  function edgeKey(e: GraphEdge, idx: number) {
    return `edge-${e.source}--${e.target}-${idx}`;
  }

  function isEdgeHighlighted(e: GraphEdge): boolean {
    if (!selectedNode) return false;
    return e.source === selectedNode.id || e.target === selectedNode.id;
  }

  // Shorten edge endpoints to node radius
  function edgeEndpoints(e: GraphEdge) {
    const a = layoutById.get(e.source);
    const b = layoutById.get(e.target);
    if (!a || !b) return null;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const dist = Math.sqrt(dx * dx + dy * dy) || 1;
    const ra = nodeRadius(a);
    const rb = nodeRadius(b);
    return {
      x1: a.x + (dx / dist) * ra,
      y1: a.y + (dy / dist) * ra,
      x2: b.x - (dx / dist) * rb,
      y2: b.y - (dy / dist) * rb,
    };
  }

  // ---------------------------------------------------------------------------
  // Empty state
  // ---------------------------------------------------------------------------

  if (rawNodes.length === 0) {
    return (
      <div className="flex flex-col gap-6 p-6">
        <EmptyState
          title="No dependency graph available"
          description="The graph is built automatically when your repository is analyzed. Trigger an analysis to generate the dependency map."
          steps={[
            {
              text: "Go to the repository overview and check analysis status.",
            },
            {
              text: "Run a full analysis from the repository settings.",
              href: `/repos/${repoId}`,
            },
            {
              text: "Return here once analysis completes to explore the graph.",
            },
          ]}
          icon={<Network size={18} className="opacity-40" />}
        />
      </div>
    );
  }

  // ---------------------------------------------------------------------------
  // Main render
  // ---------------------------------------------------------------------------

  return (
    <div className="flex flex-col h-full">
      {/* Controls */}
      <div className="flex items-center gap-3 px-4 py-3 border-b border-border bg-card flex-wrap">
        {/* Filter buttons */}
        <div className="flex items-center gap-1">
          {(["all", "compile", "runtime"] as FilterMode[]).map((mode) => (
            <button
              key={mode}
              onClick={() => setFilterMode(mode)}
              className={cn(
                "px-3 h-7 text-[12px] rounded-[4px] font-medium transition-minimal capitalize",
                filterMode === mode
                  ? "bg-white/[0.08] text-foreground"
                  : "text-muted hover:text-foreground hover:bg-white/[0.04]"
              )}
            >
              {mode}
            </button>
          ))}
        </div>

        <div className="w-px h-4 bg-border" />

        {/* Search */}
        <div className="relative flex items-center">
          <Search
            size={12}
            className="absolute left-2.5 text-muted pointer-events-none"
          />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter nodes…"
            className="h-7 pl-7 pr-3 text-[12px] bg-white/[0.03] border border-border rounded-[4px] text-foreground placeholder:text-muted focus:outline-none focus:ring-1 focus:ring-border/60 w-48"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery("")}
              className="absolute right-2 text-muted hover:text-foreground"
              aria-label="Clear search"
            >
              <X size={11} />
            </button>
          )}
        </div>

        {/* Stats + delta */}
        <div className="ml-auto flex items-center gap-4 text-meta text-muted">
          <span>
            <span className="text-foreground font-medium">
              {filteredNodes.length}
            </span>{" "}
            nodes
          </span>
          <span>
            <span className="text-foreground font-medium">
              {filteredEdges.length}
            </span>{" "}
            edges
          </span>
          {inferredCount > 0 && (
            <span>
              <span className="text-foreground font-medium">
                {inferredCount}
              </span>{" "}
              inferred
            </span>
          )}
          {/* Delta badge — shows change over time when available */}
          {delta && (
            <span
              className={cn(
                "px-2 py-0.5 rounded-[3px] text-[10px] font-medium border",
                delta.isRegression
                  ? "bg-critical/[0.06] border-critical/20 text-critical"
                  : delta.isStable
                    ? "bg-white/[0.03] border-border text-muted"
                    : "bg-success/[0.06] border-success/20 text-success"
              )}
            >
              {delta.isStable
                ? "Stable — no changes detected across runs"
                : delta.isRegression
                  ? delta.summary
                  : delta.edgesDiff > 0
                    ? `+${delta.edgesDiff} edge${delta.edgesDiff !== 1 ? "s" : ""} detected`
                    : delta.summary}
            </span>
          )}
        </div>
      </div>

      {/* Canvas + sidebar */}
      <div className="flex flex-1 overflow-hidden">
        {/* SVG canvas */}
        <div className="flex-1 relative overflow-hidden bg-[#0B0B0C]">
          <svg
            ref={svgRef}
            width="100%"
            height="100%"
            viewBox={`0 0 ${W} ${H}`}
            preserveAspectRatio="xMidYMid meet"
            className="cursor-grab active:cursor-grabbing select-none"
            onMouseDown={handleCanvasMouseDown}
            onMouseMove={handleCanvasMouseMove}
            onMouseUp={handleCanvasMouseUp}
            onMouseLeave={handleCanvasMouseUp}
            onClick={handleCanvasClick}
            onWheel={handleWheel}
          >
            <defs>
              <marker
                id="arrow"
                markerWidth="6"
                markerHeight="6"
                refX="5"
                refY="3"
                orient="auto"
              >
                <path d="M0,0 L0,6 L6,3 z" fill="rgba(99,102,241,0.5)" />
              </marker>
              <marker
                id="arrow-highlight"
                markerWidth="6"
                markerHeight="6"
                refX="5"
                refY="3"
                orient="auto"
              >
                <path d="M0,0 L0,6 L6,3 z" fill="rgba(99,102,241,0.9)" />
              </marker>
            </defs>

            <g transform={`translate(${pan.x},${pan.y}) scale(${zoom})`}>
              {/* Edges */}
              {filteredEdges.map((edge, edgeIdx) => {
                const pts = edgeEndpoints(edge);
                if (!pts) return null;
                const highlighted = isEdgeHighlighted(edge);
                return (
                  <line
                    key={edgeKey(edge, edgeIdx)}
                    x1={pts.x1}
                    y1={pts.y1}
                    x2={pts.x2}
                    y2={pts.y2}
                    stroke={
                      highlighted
                        ? "rgba(99,102,241,0.85)"
                        : selectedNode
                          ? "rgba(99,102,241,0.08)"
                          : "rgba(99,102,241,0.28)"
                    }
                    strokeWidth={highlighted ? 2 : 1}
                    markerEnd={
                      highlighted ? "url(#arrow-highlight)" : "url(#arrow)"
                    }
                    style={{
                      transition: "stroke 0.15s ease, stroke-width 0.15s ease",
                    }}
                  />
                );
              })}

              {/* Nodes (with screen-space bounding-box label collision culling) */}
              {(() => {
                const placedBoxes: Array<{
                  x1: number;
                  y1: number;
                  x2: number;
                  y2: number;
                }> = [];
                const visibleLabelIds = new Set<string>();
                const prioritized = [...layoutNodes].sort((a, b) => {
                  const pa =
                    selectedNode?.id === a.id
                      ? 3
                      : connectedIds.has(a.id)
                        ? 2
                        : a.is_entrypoint
                          ? 1
                          : 0;
                  const pb =
                    selectedNode?.id === b.id
                      ? 3
                      : connectedIds.has(b.id)
                        ? 2
                        : b.is_entrypoint
                          ? 1
                          : 0;
                  if (pa !== pb) return pb - pa;
                  return (
                    (b.inbound_count ?? 0) +
                    (b.outbound_count ?? 0) -
                    ((a.inbound_count ?? 0) + (a.outbound_count ?? 0))
                  );
                });
                const maxLabels =
                  layoutNodes.length <= 25
                    ? 25
                    : Math.min(48, Math.max(18, Math.round(24 * zoom)));
                for (const node of prioritized) {
                  const isSelected = selectedNode?.id === node.id;
                  const isConnected = connectedIds.has(node.id);
                  const isIsolated =
                    (node.inbound_count ?? 0) + (node.outbound_count ?? 0) ===
                    0;
                  if (
                    !isSelected &&
                    !isConnected &&
                    isIsolated &&
                    layoutNodes.length > 30
                  )
                    continue;
                  if (
                    !isSelected &&
                    !isConnected &&
                    visibleLabelIds.size >= maxLabels
                  )
                    continue;

                  const r =
                    isIsolated && layoutNodes.length > 30
                      ? 8
                      : nodeRadius(node);
                  const fname =
                    node.path?.split("/").pop() ?? node.label ?? node.id;
                  const display =
                    fname.length > 18 ? fname.slice(0, 16) + "…" : fname;
                  const halfW = Math.max(
                    24,
                    (display.length * 3.1) / Math.max(0.5, zoom)
                  );
                  const padY = 9 / Math.max(0.5, zoom);
                  const sx = node.x;
                  const sy = node.y + r + 10;
                  const box = {
                    x1: sx - halfW,
                    y1: sy - padY,
                    x2: sx + halfW,
                    y2: sy + padY,
                  };
                  const overlaps =
                    !isSelected &&
                    placedBoxes.some(
                      (b) =>
                        !(
                          box.x2 < b.x1 ||
                          box.x1 > b.x2 ||
                          box.y2 < b.y1 ||
                          box.y1 > b.y2
                        )
                    );
                  if (!overlaps) {
                    visibleLabelIds.add(node.id);
                    placedBoxes.push(box);
                  }
                }

                return layoutNodes.map((node, nodeIdx) => {
                  const isIsolated =
                    (node.inbound_count ?? 0) + (node.outbound_count ?? 0) ===
                    0;
                  const r =
                    isIsolated && layoutNodes.length > 30
                      ? 8
                      : nodeRadius(node);
                  const color = nodeColor(node.node_type);
                  const isSelected = selectedNode?.id === node.id;
                  const isConnected = connectedIds.has(node.id);
                  const filename =
                    node.path?.split("/").pop() ?? node.label ?? node.id;
                  const dimmed =
                    selectedNode !== null && !isSelected && !isConnected;
                  const showLabel = visibleLabelIds.has(node.id);
                  const showTypeBadge =
                    showLabel &&
                    (isSelected ||
                      isConnected ||
                      (layoutNodes.length <= 24 && zoom >= 0.85));

                  return (
                    <g
                      key={`node-${node.id}-${nodeIdx}`}
                      data-node="true"
                      transform={`translate(${node.x},${node.y})`}
                      style={{
                        cursor: "pointer",
                        opacity: dimmed ? 0.14 : 1,
                        transition: "opacity 0.15s ease",
                      }}
                      onClick={(e) => {
                        e.stopPropagation();
                        handleNodeClick(node);
                      }}
                      onMouseEnter={(e) => {
                        const svgRect = svgRef.current?.getBoundingClientRect();
                        if (!svgRect) return;
                        setTooltip({
                          x: e.clientX - svgRect.left,
                          y: e.clientY - svgRect.top - 12,
                          text: node.path ?? node.label ?? node.id,
                        });
                      }}
                      onMouseLeave={() => setTooltip(null)}
                    >
                      {/* Type badge above (hidden on dense graphs to prevent overlap) */}
                      {showTypeBadge && (
                        <text
                          y={-r - 10}
                          textAnchor="middle"
                          fontSize={7}
                          fill={color}
                          style={{ pointerEvents: "none" }}
                        >
                          {node.node_type ?? ""}
                        </text>
                      )}

                      {/* Circle */}
                      <circle
                        r={r}
                        fill={color}
                        fillOpacity={isSelected ? 0.35 : 0.15}
                        stroke={color}
                        strokeWidth={isSelected ? 3 : 1.5}
                      />

                      {/* Label below */}
                      {showLabel && (
                        <text
                          y={r + 13}
                          textAnchor="middle"
                          fontSize={9}
                          fill="rgba(255,255,255,0.78)"
                          style={{ pointerEvents: "none" }}
                        >
                          {filename.length > 18
                            ? filename.slice(0, 16) + "…"
                            : filename}
                        </text>
                      )}
                    </g>
                  );
                });
              })()}
            </g>
          </svg>

          {/* Tooltip */}
          {tooltip && (
            <div
              className="absolute pointer-events-none z-20 px-2 py-1 rounded-[4px] bg-card border border-border text-meta text-foreground font-mono max-w-xs truncate shadow-lg"
              style={{ left: tooltip.x + 12, top: tooltip.y }}
            >
              {tooltip.text}
            </div>
          )}

          {/* Placeholder message — shown when only the fallback node is present */}
          {layoutNodes.length === 1 &&
            layoutNodes[0]?.node_type === "placeholder" && (
              <div className="absolute inset-0 flex items-center justify-center pointer-events-none z-10">
                <div className="text-center space-y-1 px-6">
                  <p className="text-body font-medium text-foreground">
                    No relationships identified
                  </p>
                  <p className="text-meta text-muted">
                    Re-index to build the dependency graph
                  </p>
                </div>
              </div>
            )}

          {/* Workflow hint — reactive to selection state */}
          {layoutNodes.length > 0 &&
            layoutNodes[0]?.node_type !== "placeholder" && (
              <div className="absolute bottom-4 left-1/2 -translate-x-1/2 pointer-events-none z-10">
                <span className="flex items-center gap-1.5 px-3 py-1.5 rounded-[4px] bg-card/80 border border-border text-meta backdrop-blur-sm whitespace-nowrap">
                  <span
                    className={cn(
                      "transition-colors",
                      !selectedNode
                        ? "text-foreground font-medium"
                        : "text-muted"
                    )}
                  >
                    Click a node
                  </span>
                  <span className="text-border mx-0.5">→</span>
                  <span
                    className={cn(
                      "transition-colors",
                      selectedNode
                        ? "text-foreground font-medium"
                        : "text-muted"
                    )}
                  >
                    inspect dependencies
                  </span>
                  <span className="text-border mx-0.5">→</span>
                  <span className="text-muted">trace execution</span>
                  <span className="text-border mx-0.5">→</span>
                  <span className="text-muted">simulate impact</span>
                </span>
              </div>
            )}
        </div>

        {/* Right panel: node detail — suppressed for placeholder node */}
        {selectedNode && selectedNode.node_type !== "placeholder" && (
          <div className="m-3 shrink-0">
            <NodeDetailPanel
              node={selectedNode}
              repoId={repoId}
              onClose={() => setSelectedNode(null)}
            />
          </div>
        )}
      </div>
    </div>
  );
}
