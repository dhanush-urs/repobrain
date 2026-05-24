import Link from "next/link";
import { Card } from "@/components/common/Card";
import { CreateRepoForm } from "@/components/forms/CreateRepoForm";
import { Button } from "@/components/common/Button";
import { ArrowRight } from "lucide-react";

export default function HomePage() {
  return (
    <div className="space-y-8">
      {/* Hero - Human tone, tight spacing */}
      <div>
        <h1 className="text-title mb-2">Repository Intelligence</h1>
        <p className="text-body max-w-lg">
          Ingest repositories, parse structure, and build semantic graphs for
          search, Q&A, and risk analysis.
        </p>
      </div>

      <div className="grid gap-8 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Card className="hover:bg-accent/30">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="text-section mb-1">Browse Repositories</h3>
                <p className="text-body">
                  Manage indexed codebases and start exploration.
                </p>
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

        <div>
          <Card>
            <h2 className="text-section mb-1">Add Repository</h2>
            <p className="text-body mb-6">
              Connect a GitHub repository to start indexing.
            </p>
            <CreateRepoForm />
          </Card>
        </div>
      </div>
    </div>
  );
}
