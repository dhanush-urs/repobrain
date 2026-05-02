import { PageHeader } from "@/components/common/PageHeader";
import { AskRepoForm } from "@/components/forms/AskRepoForm";
import { RepoSubnav } from "@/components/layout/RepoSubnav";
import { RepoNotReady } from "@/components/repo/RepoNotReady";
import { getRepository } from "@/lib/api";
import { getRepoReadiness, isAnalysisReady } from "@/lib/repoReadiness";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function RepoChatPage({ params }: Props) {
  const { repoId } = await params;
  const repo = await getRepository(repoId).catch(() => null);
  const status = repo?.status ?? "unknown";
  const readiness = getRepoReadiness(status);
  const ready = isAnalysisReady(status);

  return (
    <div className="space-y-8 pb-20">
      <PageHeader title="Ask Repo" subtitle="Ask grounded questions about the indexed repository." />
      <RepoSubnav repoId={repoId} repoStatus={status} />
      {!ready ? (
        <RepoNotReady repoId={repoId} status={status} readiness={readiness} featureName="Ask Repo" />
      ) : (
        <AskRepoForm repoId={repoId} />
      )}
    </div>
  );
}
