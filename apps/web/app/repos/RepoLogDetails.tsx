"use client";

/**
 * RepoLogDetails — Client Component.
 * Renders the collapsible [View Logs] details element for failed repos.
 * Must be a Client Component because <details onClick> requires an event handler.
 * Kept separate from the Server Component (page.tsx) intentionally.
 */
export function RepoLogDetails({ log }: { log: string }) {
  return (
    <details className="mt-1" onClick={(e) => e.stopPropagation()}>
      <summary className="text-[10px] text-muted-foreground cursor-pointer hover:text-foreground transition-colors select-none">
        [View Logs]
      </summary>
      <div className="mt-2 p-2 bg-black/40 rounded border border-critical/20 text-[10px] text-critical/80 font-mono overflow-x-auto max-h-32 whitespace-pre-wrap">
        {log}
      </div>
    </details>
  );
}
