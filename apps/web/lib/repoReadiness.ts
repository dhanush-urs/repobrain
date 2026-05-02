/**
 * Shared repo readiness helpers.
 *
 * A repo is "analysis-ready" when its status is one of the ready states.
 * All other statuses mean analysis features are unavailable.
 */

export const READY_STATUSES = new Set(["ready", "indexed", "embedding", "parsed"]);

export const IN_PROGRESS_STATUSES = new Set(["indexing", "parsing", "cloning", "connected"]);

export const FAILED_STATUSES = new Set(["failed", "error"]);

export const PENDING_STATUSES = new Set(["pending", "queued"]);

export type RepoReadinessState = "ready" | "in_progress" | "failed" | "pending" | "unknown";

export function getRepoReadiness(status: string | null | undefined): RepoReadinessState {
  if (!status) return "unknown";
  const s = status.toLowerCase();
  if (READY_STATUSES.has(s)) return "ready";
  if (IN_PROGRESS_STATUSES.has(s)) return "in_progress";
  if (FAILED_STATUSES.has(s)) return "failed";
  if (PENDING_STATUSES.has(s)) return "pending";
  return "unknown";
}

export function isAnalysisReady(status: string | null | undefined): boolean {
  return getRepoReadiness(status) === "ready";
}
