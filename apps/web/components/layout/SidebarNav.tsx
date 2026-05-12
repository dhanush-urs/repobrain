"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { LayoutDashboard, Database } from "lucide-react";
import { RepoSubnav } from "./RepoSubnav";
import { useRepoStatus } from "@/hooks/useRepoStatus";

export function SidebarNav() {
  const pathname = usePathname();

  // Extract repoId from the current URL path
  const repoMatch = pathname.match(/^\/repos\/([^/]+)/);
  const repoId = repoMatch ? repoMatch[1] : null;

  // Fetch the repo status so RepoSubnav can apply correct readiness logic.
  // Returns null while loading — RepoSubnav treats null as "unknown" and
  // keeps all items clickable until the real status arrives.
  const repoStatus = useRepoStatus(repoId);

  return (
    <div className="flex flex-col h-full">
      {/* Logo */}
      <div className="mb-8 px-2">
        <Link href="/repos" className="flex items-center gap-2.5 outline-none">
          <div className="h-6 w-6 rounded bg-foreground flex items-center justify-center shrink-0">
            <Database className="h-3.5 w-3.5 text-background" />
          </div>
          <span className="text-[16px] font-bold tracking-tight text-foreground">
            RepoBrain
          </span>
        </Link>
      </div>

      {/* Primary Nav */}
      <nav className="space-y-2 mb-6">
        <Link
          href="/repos"
          className={cn(
            "flex items-center gap-3 rounded-md px-3 py-2 text-[13px] font-medium transition-minimal interactive-click",
            pathname === "/repos" || pathname === "/"
              ? "bg-white/[0.04] text-foreground"
              : "text-muted-foreground hover:bg-white/[0.02] hover:text-foreground"
          )}
        >
          <LayoutDashboard size={14} className="shrink-0" />
          Repositories
        </Link>
      </nav>

      {/* Repo Context Nav — only shown when inside a repo route */}
      {repoId && (
        <div className="pt-6 border-t border-border/40">
          <RepoSubnav
            repoId={repoId}
            repoStatus={repoStatus}   // null while loading → treated as "unknown"
            variant="vertical"
          />
        </div>
      )}
    </div>
  );
}
