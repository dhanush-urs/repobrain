import { Card } from "@/components/common/Card";
import { PageHeader } from "@/components/common/PageHeader";
import { RepoSubnav } from "@/components/layout/RepoSubnav";
import { FileFilters } from "@/components/repo/FileFilters";
import { getRepository, getRepositoryFiles } from "@/lib/api";
import { Clock, Database } from "lucide-react";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function RepoFilesPage({ params }: Props) {
  const { repoId } = await params;

  const repo = await getRepository(repoId).catch(() => null);
  const repoStatus = repo?.status ?? "unknown";

  // Always attempt to fetch files — degrade gracefully when unavailable
  let data = null;
  try {
    data = await getRepositoryFiles(repoId, 100000);
  } catch {
    data = null;
  }

  return (
    <div className="flex flex-1 flex-col relative min-w-0 overflow-hidden space-y-6 pb-12 h-full">
      <PageHeader
        title="File Explorer"
        subtitle="Browse and inspect indexed repository files."
        className="mb-0 shrink-0"
      />

      <div className="shrink-0">
        <RepoSubnav repoId={repoId} repoStatus={repoStatus} />
      </div>

      <FilesContent repoId={repoId} data={data} repoStatus={repoStatus} />
    </div>
  );
}

function FilesContent({ repoId, data, repoStatus }: { repoId: string; data: any; repoStatus: string }) {
  const hasData = data && Array.isArray(data.items);
  const isEmpty = !hasData || data.items.length === 0;
  const dataStatus = (data?.status || repoStatus || "unknown").toLowerCase();
  const inProgressStates = ["connected", "pending", "queued", "running", "syncing", "indexing", "parsing", "embedding"];
  const isInProgress = inProgressStates.includes(dataStatus);

  if (isEmpty) {
    return (
      <Card className="flex flex-col items-center justify-center py-16 text-center border border-dashed border-white/5 bg-white/[0.01]">
        <div className="mb-4 rounded bg-slate-900/50 p-4 text-slate-700 border border-white/5 shadow-inner">
          {isInProgress ? (
            <Clock size={20} className="animate-pulse text-indigo-500/60" />
          ) : (
            <Database size={20} />
          )}
        </div>
        <h3 className="text-base font-bold text-slate-200 mb-1 tracking-tight">
          {isInProgress ? "Files are being indexed…" : "No Files Detected"}
        </h3>
        <p className="text-[12px] text-slate-600 max-w-sm mx-auto leading-relaxed font-medium">
          {isInProgress
            ? "Repository files will appear here as indexing progresses."
            : "No indexed files found. Try re-indexing the repository."}
        </p>
        {isInProgress && (
          <div className="mt-6 flex items-center gap-2 px-2.5 py-1 rounded border border-indigo-500/20 bg-indigo-500/5 text-[9px] font-bold text-indigo-400 uppercase tracking-widest">
            <div className="h-1 w-1 rounded-full bg-indigo-500/50 animate-pulse" />
            Indexing in progress
          </div>
        )}
      </Card>
    );
  }

  return (
    <div className="flex-1 flex flex-col min-w-0 space-y-4 animate-in fade-in slide-in-from-bottom-2 duration-500">
      {isInProgress && (
        <div className="flex items-center gap-3 rounded border border-indigo-500/20 bg-indigo-500/5 px-4 py-3 text-[11px] text-indigo-300/80 backdrop-blur-sm shrink-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded bg-slate-900 border border-indigo-500/20 text-indigo-400 shadow-inner">
            <Clock size={14} className="animate-pulse" />
          </div>
          <div className="min-w-0">
            <span className="font-bold text-indigo-400 uppercase tracking-wider">Analysis Active</span>
            <span className="ml-2 text-slate-500 font-medium leading-relaxed hidden sm:inline">
              Codebase metadata and structural inventory are currently being synthesized.
            </span>
          </div>
        </div>
      )}
      <div className="flex-1 flex flex-col min-w-0 relative">
        <Card className="flex-1 flex flex-col p-0 overflow-hidden border-border/40 bg-slate-900/40 shadow-premium min-w-0 relative max-w-full">
          <FileFilters repoId={repoId} files={data?.items || []} />
        </Card>
      </div>
    </div>
  );
}
