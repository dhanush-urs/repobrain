"use client";

/**
 * useRepoStatus — lightweight client-side hook that fetches and caches
 * the status of a repository with TTL-based expiry.
 *
 * Used by SidebarNav so the sidebar RepoSubnav receives the real repo
 * status without requiring a server component or prop drilling.
 *
 * Behaviour:
 *  - Returns null while the first fetch is in-flight
 *  - Caches results with a 5-second TTL so status updates after indexing
 *    are reflected quickly without hammering the API
 *  - Never throws — returns null on any error
 *  - Refetches when repoId changes
 *  - Refetches when the TTL expires on the next render cycle
 */

import { useEffect, useState, useCallback } from "react";

const TTL_MS = 5_000; // 5 seconds

interface CacheEntry {
  status: string;
  fetchedAt: number; // monotonic timestamp (Date.now())
}

// Module-level TTL cache: repoId → { status, fetchedAt }
const _cache = new Map<string, CacheEntry>();

function getCached(repoId: string): string | null {
  const entry = _cache.get(repoId);
  if (!entry) return null;
  if (Date.now() - entry.fetchedAt > TTL_MS) {
    // Expired — remove so next call triggers a fresh fetch
    _cache.delete(repoId);
    return null;
  }
  return entry.status;
}

function setCached(repoId: string, status: string): void {
  _cache.set(repoId, { status, fetchedAt: Date.now() });
}

/** Manually invalidate the cache for a repo (e.g. after triggering a re-index). */
export function invalidateRepoStatusCache(repoId: string): void {
  _cache.delete(repoId);
}

export function useRepoStatus(repoId: string | null): string | null {
  const [status, setStatus] = useState<string | null>(() =>
    repoId ? getCached(repoId) : null
  );

  const fetchStatus = useCallback(async (id: string, signal: AbortSignal) => {
    try {
      const res = await fetch(`/api/v1/repos/${id}`, {
        cache: "no-store",
        signal,
      });
      if (!res.ok) return;
      const data = await res.json();
      const s: string = data?.status ?? "unknown";
      setCached(id, s);
      setStatus(s);
    } catch {
      // AbortError (component unmounted) or network error — leave status as-is
    }
  }, []);

  useEffect(() => {
    if (!repoId) {
      setStatus(null);
      return;
    }

    // Serve from cache immediately if fresh
    const cached = getCached(repoId);
    if (cached !== null) {
      setStatus(cached);
      // Still schedule a background refresh if the TTL is more than half-expired
      const entry = _cache.get(repoId);
      const age = entry ? Date.now() - entry.fetchedAt : TTL_MS;
      if (age < TTL_MS / 2) return; // fresh enough — skip background fetch
    }

    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;

    const poll = async () => {
      await fetchStatus(repoId, controller.signal);

      // Check the latest cached status (which was just set by fetchStatus)
      const currentStatus = getCached(repoId)?.toLowerCase() || "";
      const isTerminal = ["ready", "failed", "error", "embedded"].includes(
        currentStatus
      );

      if (!isTerminal) {
        timer = setTimeout(poll, TTL_MS);
      }
    };

    // Small delay so the cached value renders first, then the fetch updates it
    timer = setTimeout(poll, 50);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [repoId, fetchStatus]);

  return status;
}
