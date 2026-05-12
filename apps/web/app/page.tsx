import Link from "next/link";
import { Card } from "@/components/common/Card";
import { CreateRepoForm } from "@/components/forms/CreateRepoForm";
import { Button } from "@/components/common/Button";
import { Search, MessageSquare, Zap, ShieldAlert, ArrowRight } from "lucide-react";

export default function HomePage() {
  return (
    <div className="space-y-12">
      {/* Hero - Human tone, tight spacing */}
      <div>
        <h1 className="text-title mb-2">Repository Intelligence</h1>
        <p className="text-body max-w-lg">
          Ingest repositories, parse structure, and build semantic graphs for search, Q&A, and risk analysis.
        </p>
      </div>

      <div className="grid gap-8 lg:grid-cols-3">
        <div className="lg:col-span-2 space-y-6">
          <div className="grid gap-4 sm:grid-cols-2">
            <FeatureItem icon={<Search size={14} />} title="Semantic Search" description="Query knowledge using embeddings." />
            <FeatureItem icon={<MessageSquare size={14} />} title="Ask Repo" description="Grounded Q&A via retrieval context." />
            <FeatureItem icon={<ShieldAlert size={14} />} title="Risk Hotspots" description="Identify high-centrality components." />
            <FeatureItem icon={<Zap size={14} />} title="Impact Analysis" description="Estimate change blast radius." />
          </div>

          <Card className="hover:bg-accent/30">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="text-section mb-1">Browse Repositories</h3>
                <p className="text-body">Manage indexed codebases and start exploration.</p>
              </div>
              <Link href="/repos" className="shrink-0">
                <Button variant="primary" size="md">
                  View Repositories
                  <ArrowRight className="ml-2 h-3.5 w-3.5" />
                </Button>
              </Link>
            </div>
          </Card>
        </div>

        <div className="space-y-6">
          <Card>
            <h2 className="text-section mb-1">Add Repository</h2>
            <p className="text-body mb-6">Connect a GitHub repository to start indexing.</p>
            <CreateRepoForm />
          </Card>
        </div>
      </div>
    </div>
  );
}

function FeatureItem({ icon, title, description }: { icon: React.ReactNode; title: string; description: string }) {
  return (
    <div className="surface-flat p-4 transition-minimal hover:bg-accent/20">
      <div className="flex items-center gap-3 mb-2">
        <div className="text-muted-foreground">{icon}</div>
        <div className="text-[13px] font-semibold text-foreground">{title}</div>
      </div>
      <div className="text-meta">{description}</div>
    </div>
  );
}
