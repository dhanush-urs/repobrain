import { SearchForm } from "@/components/repo/SearchForm";
import { MessageSquare } from "lucide-react";
import { Suspense } from "react";
import { ContextStrip } from "@/components/common/ContextStrip";

type Props = {
  params: Promise<{ repoId: string }>;
  searchParams: Promise<{ q?: string; source?: string; from?: string; file?: string; node?: string }>;
};

export const dynamic = "force-dynamic";

export default async function AskRepoPage({ params, searchParams }: Props) {
  const { repoId } = await params;
  const sp = await searchParams;

  const initialQuery  = sp.q ?? "";
  const contextFile   = sp.file ?? sp.from ?? null;
  const contextNode   = sp.node ?? null;
  const contextSource = sp.source ?? null;

  const subtitle = contextFile
    ? contextNode
      ? `Asking about ${contextNode}() in ${contextFile.split("/").pop()} (from ${contextSource ?? "graph"})`
      : `Asking about ${contextFile.split("/").pop()} (from ${contextSource ?? "graph"})`
    : "Ask questions about this codebase. Search symbols, routes, services, and code patterns using semantic AI.";

  return (
    <div className="space-y-6 pb-16">
      <Suspense><ContextStrip repoId={repoId} /></Suspense>

      <header className="secondary-focus">
        <div className="flex items-center gap-3">
          <MessageSquare size={20} className="text-muted shrink-0" />
          <div>
            <h1 className="text-title">Ask Repo</h1>
            <p className="text-body">{subtitle}</p>
          </div>
        </div>
      </header>

      <div className="animate-in fade-in slide-in-from-bottom-4 duration-500">
        <SearchForm repoId={repoId} initialQuery={initialQuery} />
      </div>
    </div>
  );
}
