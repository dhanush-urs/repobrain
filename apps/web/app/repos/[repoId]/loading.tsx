import { Clock } from "lucide-react";

export default function RepoLoadingState() {
  return (
    <div className="flex h-[50vh] w-full flex-col items-center justify-center space-y-4 animate-in fade-in duration-500">
      <div className="flex h-12 w-12 items-center justify-center rounded-lg border border-white/5 bg-slate-900/50 text-indigo-500/60 shadow-inner">
        <Clock size={20} className="animate-pulse" />
      </div>
      <div className="text-sm font-medium text-slate-400">
        Loading module...
      </div>
    </div>
  );
}
