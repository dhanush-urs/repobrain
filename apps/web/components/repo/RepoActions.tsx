"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ActionConsole } from "@/components/common/ActionConsole";
import { RepoStatusBadge } from "@/components/repo/RepoStatusBadge";
import { getRepository, getJobs } from "@/lib/api";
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

  const currentStatus = repo?.status || initialStatus;

  const isProcessing = useMemo(() => {
    const s = (currentStatus || "").toLowerCase();
    return ["queued", "running", "parsing", "indexing", "embedding", "processing"].includes(s);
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
        } catch { /* ignore */ }

        if (latest && latest.status !== currentStatus) {
          router.refresh();
        }
        if (latest) {
          setRepo(latest);
        }
      } catch { /* ignore */ }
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

  return (
    <div className="space-y-4">
      <div className="surface-flat p-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <RepoStatusBadge status={currentStatus} />
            {polling && (
              <span className="text-meta text-warning">Syncing…</span>
            )}
          </div>
        </div>
      </div>
      <ActionConsole message={message} />
    </div>
  );
}
