import Link from "next/link";
import { AlertTriangle, Clock, RefreshCw, History, ArrowLeft } from "lucide-react";
import { Button } from "@/components/common/Button";
import { type RepoReadinessState } from "@/lib/repoReadiness";

type Props = {
  repoId: string;
  status: string;
  readiness: RepoReadinessState;
  featureName: string;
};

export function RepoNotReady({ repoId, status, readiness, featureName }: Props) {
  const isFailed = readiness === "failed";
  const isInProgress = readiness === "in_progress";

  const headline = isFailed
    ? "Indexing Failed"
    : isInProgress
    ? "Indexing In Progress"
    : "Repository Not Ready";

  const subheadline = isFailed
    ? `${featureName} is unavailable because indexing failed.`
    : isInProgress
    ? `${featureName} will unlock when indexing completes.`
    : `${featureName} requires the repository to be successfully indexed.`;

  const explanation = isFailed
    ? "This repository could not be analyzed. Re-index it to enable analysis features."
    : isInProgress
    ? "Analysis features will become available automatically once indexing finishes."
    : "This feature becomes available after the repository is successfully indexed.";

  const borderColor = isFailed
    ? "border-rose-500/20"
    : isInProgress
    ? "border-amber-500/20"
    : "border-slate-500/20";

  const bgColor = isFailed
    ? "bg-rose-950/10"
    : isInProgress
    ? "bg-amber-950/10"
    : "bg-slate-900/30";

  const iconColor = isFailed ? "text-rose-400" : isInProgress ? "text-amber-400" : "text-slate-400";
  const Icon = isFailed ? AlertTriangle : isInProgress ? Clock : AlertTriangle;

  return (
    <div className={`rounded-xl border ${borderColor} ${bgColor} p-8 text-center space-y-5 max-w-lg mx-auto`}>
      <div className="flex justify-center">
        <div className={`h-14 w-14 rounded-xl flex items-center justify-center ring-1 ${isFailed ? "bg-rose-500/10 ring-rose-500/20" : isInProgress ? "bg-amber-500/10 ring-amber-500/20" : "bg-slate-500/10 ring-slate-500/20"}`}>
          <Icon size={24} className={iconColor} />
        </div>
      </div>

      <div className="space-y-2">
        <h3 className="text-base font-semibold text-white">{headline}</h3>
        <p className="text-sm text-slate-400">{subheadline}</p>
        <p className="text-xs text-slate-500 leading-relaxed">{explanation}</p>
      </div>

      {/* Status badge */}
      <div className="flex justify-center">
        <span className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-wider ${isFailed ? "border-rose-500/30 bg-rose-500/10 text-rose-400" : isInProgress ? "border-amber-500/30 bg-amber-500/10 text-amber-400" : "border-slate-500/30 bg-slate-500/10 text-slate-400"}`}>
          {isInProgress && <RefreshCw size={10} className="animate-spin" />}
          Status: {status}
        </span>
      </div>

      {/* Actions */}
      <div className="flex flex-wrap justify-center gap-2 pt-1">
        <Link href={`/repos/${repoId}/refresh-jobs`}>
          <Button variant="outline" size="sm" className="text-xs">
            <History size={13} className="mr-1.5" />
            View Refresh Logs
          </Button>
        </Link>
        <Link href={`/repos/${repoId}`}>
          <Button variant="ghost" size="sm" className="text-xs">
            <ArrowLeft size={13} className="mr-1.5" />
            Back to Overview
          </Button>
        </Link>
      </div>
    </div>
  );
}
