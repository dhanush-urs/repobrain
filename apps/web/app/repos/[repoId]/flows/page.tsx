import { FlowCanvasShell } from "@/components/repo/FlowCanvasShell";
import { Workflow } from "lucide-react";
import { Suspense } from "react";
import { ContextStrip } from "@/components/common/ContextStrip";

type Props = {
  params: Promise<{ repoId: string }>;
  searchParams: Promise<{
    mode?: string;
    query?: string;
    changed?: string;
    source?: string;
    from?: string;
    file?: string;
    node?: string;
  }>;
};

export const dynamic = "force-dynamic";

export default async function FlowsPage({ params, searchParams }: Props) {
  const { repoId } = await params;
  const sp = await searchParams;

  const contextFile = sp.file ?? sp.from ?? null;
  const contextNode = sp.node ?? null;

  const subtitle = contextFile
    ? contextNode
      ? `Tracing execution from ${contextNode}() in ${contextFile.split("/").pop()}`
      : `Tracing execution paths through ${contextFile.split("/").pop()}`
    : "Infer and visualize likely execution paths through the repository.";

  return (
    <div className="space-y-6 pb-8">
      <Suspense>
        <ContextStrip repoId={repoId} />
      </Suspense>

      <header className="secondary-focus">
        <div className="flex items-center gap-3">
          <Workflow size={20} className="text-muted shrink-0" />
          <div>
            <h1 className="text-title">Execution Map</h1>
            <p className="text-body">{subtitle}</p>
          </div>
        </div>
      </header>

      <FlowCanvasShell
        repoId={repoId}
        initialMode={(sp.mode as any) || "primary"}
        initialQuery={sp.query || ""}
        initialChanged={sp.changed || ""}
      />
    </div>
  );
}
