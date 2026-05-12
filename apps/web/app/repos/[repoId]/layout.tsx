import { ReactNode } from "react";
import { getRepository } from "@/lib/api";

type Props = {
  children: ReactNode;
  params: Promise<{ repoId: string }>;
};

/**
 * Per-repo layout segment.
 *
 * Responsibilities:
 *  1. Fetch repo status once so child pages don't each need to re-fetch it.
 *  2. ALWAYS render {children} — never block the page tree on a failed fetch.
 *
 * The sidebar (SidebarNav → RepoSubnav) fetches status independently via
 * useRepoStatus() so it can react to real-time status changes without a
 * full page reload.
 */
export default async function RepoLayout({ children, params }: Props) {
  // Resolve params safely — Next.js 15 makes params a Promise
  let repoId = "";
  try {
    const resolved = await params;
    repoId = resolved?.repoId ?? "";
  } catch {
    // params resolution failed — still render children
  }

  // Best-effort status fetch — never block rendering
  // Individual pages fetch their own status for their own readiness guards
  if (repoId) {
    try {
      await getRepository(repoId);
    } catch {
      // Silently degrade — pages handle their own not-found / error states
    }
  }

  // CRITICAL: always render children unconditionally
  return <>{children}</>;
}
