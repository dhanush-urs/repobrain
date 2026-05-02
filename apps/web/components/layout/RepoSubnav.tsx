"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { isAnalysisReady } from "@/lib/repoReadiness";
import { 
  BarChart3, 
  FileCode, 
  Search, 
  MessageSquare, 
  History,
  GitBranch,
  Zap,
  Workflow,
  Presentation,
  Lock
} from "lucide-react";

type Props = {
  repoId: string;
  repoStatus?: string | null;
};

export function RepoSubnav({ repoId, repoStatus }: Props) {
  const pathname = usePathname();
  const ready = isAnalysisReady(repoStatus);

  // Analysis-dependent tabs — muted when repo is not ready
  const ANALYSIS_TABS = new Set([
    "Guided Demo", "Ask Repo", "Files", "Search",
    "Knowledge Graph", "Execution Map", "Impact",
  ]);

  const navItems = [
    { label: "Overview",        href: `/repos/${repoId}`,              icon: <BarChart3 className="h-4 w-4" />,    alwaysEnabled: true },
    { label: "Guided Demo",     href: `/repos/${repoId}/guided-demo`,  icon: <Presentation className="h-4 w-4" />, alwaysEnabled: false },
    { label: "Ask Repo",        href: `/repos/${repoId}/chat`,         icon: <MessageSquare className="h-4 w-4" />,alwaysEnabled: false },
    { label: "Files",           href: `/repos/${repoId}/files`,        icon: <FileCode className="h-4 w-4" />,     alwaysEnabled: false },
    { label: "Search",          href: `/repos/${repoId}/search`,       icon: <Search className="h-4 w-4" />,       alwaysEnabled: false },
    { label: "Knowledge Graph", href: `/repos/${repoId}/graph`,        icon: <GitBranch className="h-4 w-4" />,    alwaysEnabled: false },
    { label: "Execution Map",   href: `/repos/${repoId}/flows`,        icon: <Workflow className="h-4 w-4" />,     alwaysEnabled: false },
    { label: "Impact",          href: `/repos/${repoId}/impact`,       icon: <Zap className="h-4 w-4" />,          alwaysEnabled: false },
    { label: "Jobs",            href: `/repos/${repoId}/refresh-jobs`, icon: <History className="h-4 w-4" />,      alwaysEnabled: true },
  ];

  return (
    <div className="mb-4 overflow-x-auto">
      <nav className="flex items-center gap-1 border-b border-white/5 min-w-max px-1">
        {navItems.map((item) => {
          const isActive = pathname === item.href || (item.label !== "Overview" && pathname.startsWith(item.href));
          const isDisabled = !ready && !item.alwaysEnabled;

          if (isDisabled) {
            return (
              <Link
                key={item.href}
                href={item.href}
                title="Available after successful indexing"
                className={cn(
                  "group relative flex items-center gap-2 px-3 py-2 text-[10px] font-bold uppercase tracking-wider transition-all duration-200",
                  "text-slate-700 hover:text-slate-600 cursor-pointer"
                )}
              >
                <span className="text-slate-800 group-hover:text-slate-700 transition-colors">
                  {React.cloneElement(item.icon as React.ReactElement, { size: 13 })}
                </span>
                {item.label}
                <Lock size={9} className="text-slate-800 group-hover:text-slate-700 ml-0.5" />
              </Link>
            );
          }

          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "group relative flex items-center gap-2 px-3 py-2 text-[10px] font-bold uppercase tracking-wider transition-all duration-200",
                isActive
                  ? "text-slate-100"
                  : "text-slate-600 hover:text-slate-300"
              )}
            >
              <span className={cn("transition-colors", isActive ? "text-indigo-400" : "text-slate-700 group-hover:text-slate-500")}>
                {React.cloneElement(item.icon as React.ReactElement, { size: 13 })}
              </span>
              {item.label}
              {isActive && (
                <div className="absolute bottom-0 left-0 h-0.5 w-full bg-indigo-500 shadow-[0_-4px_8px_rgba(99,102,241,0.2)]" />
              )}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
