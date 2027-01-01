import { cn } from "@/lib/utils";

type Props = {
  label: string;
  tone?: "green" | "blue" | "amber" | "rose" | "slate" | "yellow" | "indigo";
  className?: string;
};

export function Badge({ label, tone, className }: Props) {
  const l = label.toLowerCase();

  const tones: Record<string, string> = {
    green: "bg-success/10 text-success border-success/20",
    blue: "bg-info/10 text-info border-info/20",
    amber: "bg-warning/10 text-warning border-warning/20",
    yellow: "bg-warning/10 text-warning border-warning/20",
    rose: "bg-critical/10 text-critical border-critical/20",
    slate: "bg-accent text-muted-foreground border-border",
    indigo: "bg-info/10 text-info border-info/20",
  };

  const variantsByLabel: Record<string, string> = {
    ready: tones.green,
    indexed: tones.green,
    completed: tones.green,
    indexing: tones.blue,
    parsing: tones.blue,
    embedding: tones.blue,
    processing: tones.blue,
    running: tones.blue,
    pending: tones.amber,
    retrying: tones.amber,
    queued: tones.slate,
    failed: tones.rose,
    error: tones.rose,
    generated: tones.yellow,
  };

  const style = tone ? tones[tone] : variantsByLabel[l] || tones.slate;

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-tight transition-minimal",
        style,
        className
      )}
    >
      <span
        className={cn(
          "h-1 w-1 rounded-full shrink-0",
          l === "ready" || l === "completed" || l === "indexed"
            ? "bg-success"
            : l === "failed" || l === "error"
              ? "bg-critical"
              : l === "pending" || l === "queued" || l === "retrying"
                ? "bg-warning"
                : "bg-info"
        )}
      />
      {label}
    </span>
  );
}
