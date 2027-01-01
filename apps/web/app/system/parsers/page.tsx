import { getParsersHealth } from "@/lib/api";
import { CheckCircle2, XCircle, Settings, Box } from "lucide-react";

export const dynamic = "force-dynamic";

export default async function ParsersHealthPage() {
  const data = await getParsersHealth();

  return (
    <div className="space-y-6 max-w-4xl mx-auto py-8">
      <div className="flex items-center gap-3 border-b border-border pb-6">
        <div className="h-10 w-10 rounded bg-accent flex items-center justify-center text-muted-foreground">
          <Settings size={20} />
        </div>
        <div>
          <h1 className="text-title">Language Parsers Health</h1>
          <p className="text-body mt-1">
            Validation of AST parser support for various programming languages.
          </p>
        </div>
      </div>

      {data.status === "error" ? (
        <div className="p-4 bg-critical/10 border border-critical/20 rounded text-critical flex items-center gap-3">
          <XCircle size={18} />
          <span>{data.message || "Failed to load parsers health state."}</span>
        </div>
      ) : (
        <>
          <div className="surface-flat p-4 flex items-center justify-between">
            <div>
              <p className="text-meta font-bold uppercase tracking-widest text-muted">
                Active Parsers
              </p>
              <p className="text-2xl font-bold font-mono tracking-tight mt-1">
                {data.count}
              </p>
            </div>
            <div className="flex items-center gap-2 text-success font-medium">
              <CheckCircle2 size={16} />
              System OK
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
            {data.parsers?.map((p, i) => (
              <div
                key={i}
                className="surface-flat p-4 flex items-center justify-between"
              >
                <div className="flex items-center gap-3">
                  <Box size={16} className="text-muted-foreground" />
                  <span className="font-mono text-sm">{p.language}</span>
                </div>
                <span className="text-[10px] uppercase font-bold tracking-widest px-2 py-0.5 rounded border border-success/20 bg-success/5 text-success">
                  {p.status}
                </span>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
