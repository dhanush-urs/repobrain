import Link from "next/link";
import { getRepositories } from "@/lib/api";
import type { Repository } from "@/lib/types";
import { CreateRepoForm } from "@/components/forms/CreateRepoForm";
import { Database, GitBranch, Github, ChevronRight } from "lucide-react";
import { Badge } from "@/components/common/Badge";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  let repos: Repository[] = [];
  try {
    repos = await getRepositories();
  } catch (err) {
    console.error("Failed to load repositories:", err);
  }

  return (
    <div className="flex flex-col items-center max-w-4xl mx-auto pt-16 pb-24 px-4 min-h-screen">
      {/* Badge */}
      <div className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-white/5 border border-white/10 mb-8 backdrop-blur-sm shadow-sm">
        <div className="w-2 h-2 rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.8)]" />
        <span className="text-xs font-medium text-slate-300 tracking-wide">
          AI indexing system online
        </span>
      </div>

      {/* Hero Title and Subtitle */}
      <h1 className="text-4xl md:text-[3.5rem] font-bold tracking-tight text-white mb-6 text-center leading-tight">
        Repository Intelligence
      </h1>
      <p className="text-slate-400 text-center max-w-2xl mb-12 text-lg md:text-xl leading-relaxed">
        Index any GitHub repository and explore it with semantic search,
        dependency graphs, and AI-powered analysis.
      </p>

      {/* Unified Input Form */}
      <div className="w-full max-w-3xl mb-16">
        <CreateRepoForm inline existingRepos={repos} />
      </div>

      {/* Recent Repositories Section */}
      <div className="w-full max-w-3xl">
        <h3 className="text-xs font-bold text-slate-500 uppercase tracking-widest mb-4">
          RECENT REPOSITORIES
        </h3>

        {!repos || repos.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20 text-center rounded-2xl border border-white/10 bg-transparent">
            <div className="mb-4 text-slate-400/80">
              <Database className="h-8 w-8 stroke-[1.5]" />
            </div>
            <h3 className="text-base font-medium text-slate-200 mb-1">
              No repositories yet.
            </h3>
            <p className="text-sm text-slate-500">
              Add your first repository above to get started.
            </p>
          </div>
        ) : (
          <div className="grid gap-3">
            {repos.map((repo: any) => (
              <Link
                key={repo.id}
                href={`/repos/${repo.id}`}
                prefetch={false}
                className="block"
              >
                <div className="rounded-xl border border-white/10 bg-transparent p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between hover:bg-white/5 transition-colors">
                  <div className="flex items-center gap-4 min-w-0">
                    <div className="h-10 w-10 rounded bg-white/5 flex items-center justify-center text-slate-300 shrink-0 border border-white/10">
                      <Github className="h-5 w-5" />
                    </div>
                    <div className="min-w-0">
                      <h3 className="text-sm font-medium text-slate-200 truncate">
                        {repo.repo_url
                          ? repo.repo_url.split("/").pop()
                          : "Unnamed Repository"}
                      </h3>
                      <div className="flex items-center gap-2 mt-1 text-xs text-slate-500">
                        <span className="truncate max-w-[200px] sm:max-w-[300px]">
                          {repo.repo_url}
                        </span>
                        <span className="opacity-50">•</span>
                        <span className="flex items-center gap-1">
                          <GitBranch className="h-3 w-3" />
                          {repo.default_branch || "main"}
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-4 shrink-0">
                    <Badge label={repo.status || "unknown"} />
                    <ChevronRight className="h-4 w-4 text-slate-500" />
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
