import { getGuidedDemo } from "@/lib/api";
import { GuidedDemoClient } from "@/components/repo/GuidedDemoClient";
import { EmptyState } from "@/components/common/EmptyState";
import { Presentation } from "lucide-react";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function GuidedDemoPage({ params }: Props) {
  const { repoId } = await params;

  const initialResult = await getGuidedDemo(repoId).catch(() => null);

  return (
    <div className="space-y-6 pb-16">
      <header className="secondary-focus">
        <div className="flex items-center gap-3">
          <Presentation size={20} className="text-muted shrink-0" />
          <div>
            <h1 className="text-title">Guided Demo</h1>
            <p className="text-body">
              Step-by-step architecture walkthrough, execution paths, and viva
              Q&amp;A for this repository.
            </p>
          </div>
        </div>
      </header>

      <GuidedDemoClient repoId={repoId} initialResult={initialResult} />
    </div>
  );
}
