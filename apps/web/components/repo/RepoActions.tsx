"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Trash2, Loader2, AlertTriangle } from "lucide-react";
import { ActionConsole } from "@/components/common/ActionConsole";
import { RepoStatusBadge } from "@/components/repo/RepoStatusBadge";
import { getRepository, getJobs, deleteRepository } from "@/lib/api";
import type { Repository } from "@/lib/types";

type Props = {
  repoId: string;
  initialStatus?: string;
};

export function RepoActions({ repoId, initialStatus = "unknown" }: Props) {
  const router = useRouter();
  const [message, setMessage] = useState<string | null>(null);
  const [repo, setRepo] = useState<Repository | null>(null);
  const [polling, setPolling] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const currentStatus = repo?.status || initialStatus;

  const isProcessing = useMemo(() => {
    const s = (currentStatus || "").toLowerCase();
    return [
      "queued",
      "cloning",
      "scanning",
      "running",
      "parsing",
      "indexing",
      "embedding",
      "finalizing",
      "processing",
    ].includes(s);
  }, [currentStatus]);

  useEffect(() => {
    let intervalId: NodeJS.Timeout | null = null;
    let isMounted = true;

    async function refreshData() {
      if (!isMounted) return;
      try {
        const latest = await getRepository(repoId);

        try {
          const jobsRes = await getJobs(repoId, 1);
          if (jobsRes.items && jobsRes.items.length > 0) {
            setMessage(jobsRes.items[0].message || "Processing...");
          }
        } catch {
          /* ignore */
        }

        if (latest && latest.status !== currentStatus) {
          router.refresh();
        }
        if (latest) {
          setRepo(latest);
        }
      } catch {
        /* ignore */
      }
    }

    if (isProcessing) {
      setPolling(true);
      refreshData();
      intervalId = setInterval(refreshData, 2000);
    } else {
      setPolling(false);
    }

    return () => {
      isMounted = false;
      if (intervalId) clearInterval(intervalId);
    };
  }, [repoId, isProcessing, currentStatus, router]);

  async function handleDelete() {
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteRepository(repoId);
      router.push("/repos");
      router.refresh();
    } catch (err) {
      setDeleteError(
        err instanceof Error ? err.message : "Failed to delete repository."
      );
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="surface-flat p-4">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-3">
            <RepoStatusBadge status={currentStatus} />
            {polling && (
              <span className="text-meta text-warning">Syncing…</span>
            )}
          </div>
          {!confirmOpen ? (
            <button
              onClick={() => {
                setConfirmOpen(true);
                setDeleteError(null);
              }}
              className="inline-flex items-center gap-1.5 rounded-[4px] border border-critical/30 bg-critical/5 px-3 py-1.5 text-meta font-medium text-critical hover:bg-critical/10 transition-colors"
            >
              <Trash2 size={13} />
              Delete Repository
            </button>
          ) : (
            <div className="flex items-center gap-2 flex-wrap">
              <span className="inline-flex items-center gap-1.5 text-meta text-critical">
                <AlertTriangle size={13} />
                Permanently remove repository &amp; all indexed data?
              </span>
              <button
                onClick={handleDelete}
                disabled={deleting}
                className="inline-flex items-center gap-1.5 rounded-[4px] bg-critical px-3 py-1.5 text-meta font-semibold text-white hover:opacity-90 disabled:opacity-50"
              >
                {deleting ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <Trash2 size={13} />
                )}
                {deleting ? "Deleting…" : "Confirm Delete"}
              </button>
              <button
                onClick={() => {
                  setConfirmOpen(false);
                  setDeleteError(null);
                }}
                disabled={deleting}
                className="rounded-[4px] border border-border px-3 py-1.5 text-meta text-muted hover:text-foreground"
              >
                Cancel
              </button>
            </div>
          )}
        </div>
        {deleteError && (
          <p className="mt-2 text-meta text-critical">{deleteError}</p>
        )}
      </div>
      <ActionConsole message={message} />
    </div>
  );
}
