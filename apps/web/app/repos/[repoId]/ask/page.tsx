import { MessageSquare } from "lucide-react";
import { AskRepoChat } from "@/components/repo/AskRepoChat";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function AskRepoPage({ params }: Props) {
  const { repoId } = await params;

  return (
    <div className="space-y-6 pb-16">
      <header className="secondary-focus">
        <div className="flex items-center gap-3">
          <MessageSquare size={20} className="text-muted shrink-0" />
          <div>
            <h1 className="text-title">Ask Repo</h1>
            <p className="text-body">
              Ask any question about this codebase. Powered by repository
              knowledge and AI.
            </p>
          </div>
        </div>
      </header>

      <AskRepoChat repoId={repoId} />
    </div>
  );
}
