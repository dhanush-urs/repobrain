import { cn } from "@/lib/utils";

type Props = {
  status: string;
  className?: string;
};

type Config = {
  label: string;
  dot: string;
  text: string;
  bg: string;
};

function getStatusConfig(status: string): Config {
  const s = status.toLowerCase();
  if (s === "ready" || s === "embedded")
    return {
      label: "READY",
      dot: "bg-emerald-400",
      text: "text-emerald-400",
      bg: "bg-emerald-400/10 border-emerald-400/20",
    };
  if (s === "failed" || s === "error")
    return {
      label: "ERROR",
      dot: "bg-rose-400",
      text: "text-rose-400",
      bg: "bg-rose-400/10 border-rose-400/20",
    };
  if (["parsing", "embedding", "running"].includes(s))
    return {
      label: "ANALYZING",
      dot: "bg-purple-400 animate-pulse",
      text: "text-purple-400",
      bg: "bg-purple-400/10 border-purple-400/20",
    };
  if (s === "finalizing")
    return {
      label: "FINALIZING",
      dot: "bg-purple-400 animate-pulse",
      text: "text-purple-400",
      bg: "bg-purple-400/10 border-purple-400/20",
    };
  if (["indexing", "scanning"].includes(s))
    return {
      label: "SCANNING",
      dot: "bg-blue-400 animate-pulse",
      text: "text-blue-400",
      bg: "bg-blue-400/10 border-blue-400/20",
    };
  if (s === "cloning")
    return {
      label: "CLONING",
      dot: "bg-blue-400 animate-pulse",
      text: "text-blue-400",
      bg: "bg-blue-400/10 border-blue-400/20",
    };
  if (["connected", "pending", "queued"].includes(s))
    return {
      label: "QUEUED",
      dot: "bg-slate-400",
      text: "text-slate-400",
      bg: "bg-slate-400/10 border-slate-400/20",
    };
  return {
    label: "UNKNOWN",
    dot: "bg-slate-400",
    text: "text-slate-400",
    bg: "bg-slate-400/10 border-slate-400/20",
  };
}

export function RepoStatusBadge({ status, className }: Props) {
  const config = getStatusConfig(status);
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1",
        "text-[10px] font-semibold uppercase tracking-wider",
        config.bg,
        config.text,
        className
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full shrink-0", config.dot)} />
      {config.label}
    </span>
  );
}
