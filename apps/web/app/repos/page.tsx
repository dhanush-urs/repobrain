import Link from "next/link";
import { getRepositories } from "@/lib/api";
import type { Repository } from "@/lib/types";
import { Card } from "@/components/common/Card";
import { Badge } from "@/components/common/Badge";
import { Button } from "@/components/common/Button";
import {
  Plus,
  ChevronRight,
  Github,
  GitBranch,
  Database,
  AlertCircle,
} from "lucide-react";
import { RepoLogDetails } from "./RepoLogDetails";

export const dynamic = "force-dynamic";

export default async function ReposPage() {
  let repos: Repository[] = [];
  let error: string | null = null;

  try {
    repos = await getRepositories();
  } catch (err) {
    console.error("Failed to load repositories:", err);
    error = "Failed to load repositories. Please try again later.";
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between border-b border-border pb-6">
        <div>
          <h1 className="text-title">Repositories</h1>
          <p className="text-body mt-1">
            Manage and explore indexed codebases.
          </p>
        </div>
        <Link href="/">
          <Button variant="primary" size="md">
            <Plus className="mr-2 h-3.5 w-3.5" />
            Add Repository
          </Button>
        </Link>
      </div>

      {error && (
        <div className="rounded bg-critical/10 border border-critical/20 p-3 text-meta text-critical flex items-center gap-3">
          <AlertCircle className="h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      {!repos || repos.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-16 text-center surface-flat border-dashed">
          <div className="mb-4 text-muted-foreground opacity-50">
            <Database className="h-8 w-8" />
          </div>
          <h3 className="text-section mb-1">No repositories found</h3>
          <p className="text-body max-w-xs mb-8">
            Connect a GitHub repository to start indexing and exploring.
          </p>
          <Link href="/">
            <Button variant="secondary" size="md">
              <Plus className="mr-2 h-3.5 w-3.5" />
              Add Repository
            </Button>
          </Link>
        </div>
      ) : (
        <div className="grid gap-2">
          {[...repos]
            .sort((a, b) => {
              const statusOrder: Record<string, number> = {
                ready: 0,
                indexing: 1,
                retrying: 2,
                failed: 3,
              };
              const aOrder = statusOrder[a.status?.toLowerCase() || ""] ?? 4;
              const bOrder = statusOrder[b.status?.toLowerCase() || ""] ?? 4;
              return aOrder - bOrder;
            })
            .map((repo) => (
              <Link
                key={repo.id}
                href={`/repos/${repo.id}`}
                prefetch={false}
                className="block"
              >
                <div className="surface-flat p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between hover:bg-accent/30 transition-minimal">
                  <div className="flex items-center gap-4 min-w-0">
                    <div className="h-8 w-8 rounded bg-accent flex items-center justify-center text-muted-foreground shrink-0 border border-border">
                      <Github className="h-4 w-4" />
                    </div>
                    <div className="min-w-0">
                      <h3 className="text-section truncate">
                        {repo.repo_url
                          ? repo.repo_url.split("/").pop()
                          : "Unnamed Repository"}
                      </h3>
                      {repo.status === "failed" ? (
                        <div className="flex flex-col mt-0.5">
                          <span className="text-xs text-critical font-medium">
                            {repo.failure_stage
                              ? `Indexing failed during [${repo.failure_stage.toUpperCase()}]`
                              : "Indexing failed"}
                          </span>
                          <div className="text-[11px] text-muted-foreground mt-0.5 truncate">
                            {repo.failure_reason ||
                              repo.last_error ||
                              "Unknown error"}
                          </div>
                          {(repo.traceback_summary || repo.last_error) && (
                            <RepoLogDetails
                              log={
                                repo.traceback_summary || repo.last_error || ""
                              }
                            />
                          )}
                        </div>
                      ) : (
                        <div className="flex items-center gap-2 mt-0.5 text-meta">
                          <span className="font-mono text-[11px] truncate max-w-[300px]">
                            {repo.repo_url}
                          </span>
                          <span className="opacity-30">|</span>
                          <span className="flex items-center gap-1">
                            <GitBranch className="h-3 w-3" />
                            {repo.default_branch || "main"}
                          </span>
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-4 shrink-0">
                    <Badge label={repo.status || "unknown"} />
                    <ChevronRight className="h-3.5 w-3.5 text-muted" />
                  </div>
                </div>
              </Link>
            ))}
        </div>
      )}
    </div>
  );
}
