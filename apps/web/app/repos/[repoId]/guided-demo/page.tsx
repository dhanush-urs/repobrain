import { PageHeader } from "@/components/common/PageHeader";
import { RepoSubnav } from "@/components/layout/RepoSubnav";
import { getGuidedDemo, getRepository } from "@/lib/api";
import { Presentation } from "lucide-react";
import { GuidedDemoClient } from "@/components/repo/GuidedDemoClient";
import { RepoNotReady } from "@/components/repo/RepoNotReady";
import { getRepoReadiness, isAnalysisReady } from "@/lib/repoReadiness";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function GuidedDemoPage({ params }: Props) {
  const { repoId } = await params;

  const repo = await getRepository(repoId).catch(() => null);
  const status = repo?.status ?? "unknown";
  const readiness = getRepoReadiness(status);
  const ready = isAnalysisReady(status);

  const initialResult = ready ? await getGuidedDemo(repoId).catch(() => null) : null;

  return (
    <div className="space-y-6 pb-12">
      <PageHeader
        title="Guided Demo"
        subtitle="AI-generated architecture walkthrough and viva preparation"
        icon={<Presentation className="h-5 w-5" />}
        className="mb-0"
      />
      <RepoSubnav repoId={repoId} repoStatus={status} />
      {!ready ? (
        <RepoNotReady repoId={repoId} status={status} readiness={readiness} featureName="Guided Demo" />
      ) : (
        <GuidedDemoClient repoId={repoId} initialResult={initialResult} />
      )}
    </div>
  );
}
