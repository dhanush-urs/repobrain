"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import {
  BarChart3,
  FileCode,
  Search,
  GitBranch,
  Zap,
  Workflow,
  Presentation,
  Bot,
  MessageSquare,
  Map,
} from "lucide-react";

type Props = {
  repoId: string;
  repoStatus?: string | null;
  variant?: "horizontal" | "vertical";
};

const NAV_ITEMS = (repoId: string) => [
  {
    label: "Overview",
    href: `/repos/${repoId}`,
    icon: <BarChart3 size={14} />,
  },
  {
    label: "Graph",
    href: `/repos/${repoId}/graph`,
    icon: <GitBranch size={14} />,
  },
  { label: "Agents", href: `/repos/${repoId}/agents`, icon: <Bot size={14} /> },
  { label: "Impact", href: `/repos/${repoId}/impact`, icon: <Zap size={14} /> },
  {
    label: "Flows",
    href: `/repos/${repoId}/flows`,
    icon: <Workflow size={14} />,
  },
  {
    label: "Files",
    href: `/repos/${repoId}/files`,
    icon: <FileCode size={14} />,
  },
  {
    label: "Search",
    href: `/repos/${repoId}/search`,
    icon: <Search size={14} />,
  },
  {
    label: "Ask Repo",
    href: `/repos/${repoId}/ask`,
    icon: <MessageSquare size={14} />,
  },
  {
    label: "Blueprint",
    href: `/repos/${repoId}/blueprint`,
    icon: <Map size={14} />,
  },
  {
    label: "Guided Demo",
    href: `/repos/${repoId}/guided-demo`,
    icon: <Presentation size={14} />,
  },
];

function getStatusDot(status: string | null | undefined): string {
  if (!status) return "bg-slate-500/40";
  const s = status.toLowerCase();
  if (s === "ready" || s === "embedded") return "bg-emerald-400";
  if (s === "failed" || s === "error") return "bg-rose-400";
  if (s === "embedding") return "bg-purple-400 animate-pulse";
  if (["indexing", "parsing", "cloning"].includes(s))
    return "bg-blue-400 animate-pulse";
  return "bg-slate-500/60";
}

function getStatusLabel(status: string | null | undefined): string | null {
  if (!status) return null;
  const s = status.toLowerCase();
  if (s === "ready" || s === "embedded") return null; // don't clutter sidebar when ready
  return s;
}

export function RepoSubnav({
  repoId,
  repoStatus,
  variant = "vertical",
}: Props) {
  const pathname = usePathname();
  const navItems = NAV_ITEMS(repoId);
  const statusLabel = getStatusLabel(repoStatus);
  const statusDot = getStatusDot(repoStatus);

  // ── Horizontal (page-level tab bar) ──────────────────────────────────────
  if (variant === "horizontal") {
    return (
      <div className="mb-6 overflow-x-auto border-b border-border">
        <nav
          className="flex items-center gap-1 min-w-max"
          role="navigation"
          aria-label="Repository sections"
        >
          {navItems.map((item) => {
            const isActive =
              pathname === item.href ||
              (item.label !== "Overview" && pathname.startsWith(item.href));

            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "group relative flex items-center gap-2 px-4 py-3 text-[12px] font-medium transition-minimal whitespace-nowrap",
                  isActive
                    ? "text-foreground"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {item.icon}
                {item.label}
                {isActive && (
                  <div className="absolute bottom-0 left-0 h-0.5 w-full bg-foreground" />
                )}
              </Link>
            );
          })}
        </nav>
      </div>
    );
  }

  // ── Vertical (sidebar) ────────────────────────────────────────────────────
  return (
    <div className="space-y-1">
      <div className="px-3 mb-2 flex items-center justify-between gap-2">
        <span className="text-[10px] font-bold uppercase tracking-widest text-muted">
          Repository
        </span>

        {statusLabel && (
          <span className="flex items-center gap-1.5 text-[9px] font-bold uppercase tracking-wider text-muted/70">
            <span
              className={cn("h-1.5 w-1.5 rounded-full shrink-0", statusDot)}
            />
            {statusLabel}
          </span>
        )}
      </div>

      {navItems.map((item) => {
        const isActive =
          pathname === item.href ||
          (item.label !== "Overview" && pathname.startsWith(item.href));

        return (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "flex items-center gap-3 rounded-md px-3 py-2 text-[13px] font-medium transition-minimal interactive-click",
              isActive
                ? "bg-white/[0.04] text-foreground"
                : "text-muted-foreground hover:bg-white/[0.02] hover:text-foreground"
            )}
          >
            <span
              className={cn(
                "shrink-0 transition-minimal",
                isActive ? "text-foreground" : "opacity-50"
              )}
            >
              {item.icon}
            </span>
            <span className="truncate">{item.label}</span>
          </Link>
        );
      })}
    </div>
  );
}
