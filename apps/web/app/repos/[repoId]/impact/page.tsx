import { PageHeader } from "@/components/common/PageHeader";
import { RepoSubnav } from "@/components/layout/RepoSubnav";
import { RepoNotReady } from "@/components/repo/RepoNotReady";
import { getRepository } from "@/lib/api";
import { Zap } from "lucide-react";
import { ImpactForm } from "@/components/forms/ImpactForm";
import { getRepoReadiness, isAnalysisReady } from "@/lib/repoReadiness";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function RepoImpactPage({ params }: Props) {
  const { repoId } = await params;

  const repo = await getRepository(repoId).catch(() => null);
  const status = repo?.status ?? "unknown";
  const readiness = getRepoReadiness(status);
  const ready = isAnalysisReady(status);

  return (
    <div className="space-y-8 pb-16">
      <PageHeader
        title="PR Impact Analysis"
        subtitle="Paste a diff or list changed files to analyze blast radius and review priority."
        icon={<Zap className="h-5 w-5" />}
      />
      <RepoSubnav repoId={repoId} repoStatus={status} />
      {!ready ? (
        <RepoNotReady repoId={repoId} status={status} readiness={readiness} featureName="PR Impact Analysis" />
      ) : (
        <ImpactForm repoId={repoId} />
      )}
    </div>
  );
}
