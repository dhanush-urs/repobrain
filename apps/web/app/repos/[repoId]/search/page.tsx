import { PageHeader } from "@/components/common/PageHeader";
import { RepoSubnav } from "@/components/layout/RepoSubnav";
import { RepoNotReady } from "@/components/repo/RepoNotReady";
import { getRepository } from "@/lib/api";
import { SearchForm } from "@/components/repo/SearchForm";
import { Search } from "lucide-react";
import { getRepoReadiness, isAnalysisReady } from "@/lib/repoReadiness";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function RepoSearchPage({ params }: Props) {
  const { repoId } = await params;

  const repo = await getRepository(repoId).catch(() => null);
  const status = repo?.status ?? "unknown";
  const readiness = getRepoReadiness(status);
  const ready = isAnalysisReady(status);

  return (
    <div className="space-y-8 pb-16">
      <PageHeader
        title="Code Search"
        subtitle="Search symbols, routes, services, and code patterns across the indexed repository."
        icon={<Search className="h-5 w-5" />}
      />
      <RepoSubnav repoId={repoId} repoStatus={status} />
      {!ready ? (
        <RepoNotReady repoId={repoId} status={status} readiness={readiness} featureName="Code Search" />
      ) : (
        <div className="animate-in fade-in slide-in-from-bottom-4 duration-500">
          <SearchForm repoId={repoId} />
        </div>
      )}
    </div>
  );
}
