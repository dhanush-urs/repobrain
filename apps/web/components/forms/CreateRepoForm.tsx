"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { createRepository } from "@/lib/api";
import { Button } from "@/components/common/Button";
import { Input } from "@/components/common/Input";
import { Github, Plus, Book, GitBranch } from "lucide-react";

export function CreateRepoForm({
  inline = false,
  existingRepos = [],
}: {
  inline?: boolean;
  existingRepos?: any[];
}) {
  const router = useRouter();
  const [repoUrl, setRepoUrl] = useState("");
  const [branch, setBranch] = useState("");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [existingRepoId, setExistingRepoId] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setMessage(null);

    try {
      const trimmedBranch = branch.trim();
      const repo = await createRepository(
        trimmedBranch
          ? { repo_url: repoUrl, branch: trimmedBranch }
          : { repo_url: repoUrl }
      );

      if (!repo || !repo.id) {
        throw new Error("Repository queued for background analysis");
      }

      router.push(`/repos/${repo.id}`);
      router.refresh();
    } catch (err) {
      let msg =
        err instanceof Error ? err.message : "Failed to create repository";

      // Duplicate repo — navigate directly without showing any banner
      if (msg.startsWith("REPO_EXISTS:")) {
        const repoId = msg.replace("REPO_EXISTS:", "").trim();
        router.push(`/repos/${repoId}`);
        router.refresh();
        return;
      }

      if (msg.includes("SCHEMA_MISMATCH")) {
        msg =
          "Database schema outdated. Please run migrations on the backend to add missing columns.";
      } else if (msg.includes('"status":"exists"')) {
        try {
          const parsed = JSON.parse(msg);
          if (parsed.repository_id) {
            router.push(`/repos/${parsed.repository_id}`);
            router.refresh();
            return;
          }
        } catch {
          msg = "Repository already indexed";
        }
      } else if (
        msg.includes("Failed to create repository: No data returned") ||
        msg.includes("fetch") ||
        msg.includes("abort")
      ) {
        msg = "Repository queued for background analysis";
      }
      setMessage(msg);
    } finally {
      setLoading(false);
    }
  }

  if (existingRepoId) {
    if (inline) {
      return (
        <div className="w-full relative flex items-center justify-between bg-[#1e2028] border border-white/10 rounded-xl p-1.5 shadow-sm">
          <div className="flex items-center gap-3 px-3">
            <Book className="h-5 w-5 text-info shrink-0" />
            <span className="text-sm text-slate-200">
              Repository already indexed
            </span>
          </div>
          <Button
            onClick={() => {
              router.push(`/repos/${existingRepoId}`);
              router.refresh();
            }}
            className="shrink-0 bg-white/10 hover:bg-white/20 text-slate-200 h-10 px-5 rounded-lg flex items-center border border-transparent transition-colors"
          >
            Open Repository
          </Button>
        </div>
      );
    }
    return (
      <div className="space-y-4">
        <div className="rounded-lg bg-info/10 border border-info/20 p-4 flex flex-col items-center gap-3">
          <span className="text-sm text-info font-medium">
            Repository already indexed
          </span>
          <Button
            className="w-full"
            variant="secondary"
            onClick={() => {
              router.push(`/repos/${existingRepoId}`);
              router.refresh();
            }}
          >
            Open Repository
          </Button>
        </div>
      </div>
    );
  }

  if (inline) {
    return (
      <div className="w-full relative">
        <form
          onSubmit={onSubmit}
          className="flex items-center w-full bg-[#1e2028] border border-white/10 rounded-xl p-1.5 focus-within:border-white/20 transition-all shadow-sm"
        >
          <div className="flex-1 flex items-center px-3 gap-3">
            <Book className="h-5 w-5 text-slate-400 shrink-0" />
            <input
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              placeholder="https://github.com/owner/repo"
              className="bg-transparent border-none focus:ring-0 text-sm text-slate-200 placeholder:text-slate-500 w-full outline-none py-2"
              required
            />
          </div>

          <div className="h-8 w-px bg-white/10 mx-1" />

          <div className="flex items-center gap-2 px-4 shrink-0">
            <GitBranch className="h-4 w-4 text-slate-400" />
            <input
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              placeholder="auto"
              title="Leave blank to auto-detect default branch"
              className="bg-transparent border-none focus:ring-0 text-sm text-slate-200 placeholder:text-slate-500 w-16 outline-none font-medium"
            />
          </div>

          <Button
            type="submit"
            isLoading={loading}
            disabled={!repoUrl.trim() || loading}
            className="shrink-0 bg-white/10 hover:bg-white/20 text-slate-200 font-medium h-10 px-5 rounded-lg flex items-center border border-transparent transition-colors"
          >
            <Plus className="mr-2 h-4 w-4" />
            Add Repository
          </Button>
        </form>
        {message && (
          <div className="absolute top-full left-0 right-0 mt-2 rounded-lg bg-rose-500/10 border border-rose-500/20 p-3 text-xs text-rose-400">
            {message}
          </div>
        )}
      </div>
    );
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <div className="space-y-2">
        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
          GitHub Repository URL
        </label>
        <div className="relative">
          <Github className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <Input
            value={repoUrl}
            onChange={(e) => setRepoUrl(e.target.value)}
            placeholder="https://github.com/owner/repo"
            className="pl-10"
            required
          />
        </div>
      </div>

      <div className="space-y-2">
        <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
          Branch (optional — auto-detected)
        </label>
        <Input
          value={branch}
          onChange={(e) => setBranch(e.target.value)}
          placeholder="Auto-detect default branch"
        />
      </div>

      {message ? (
        <div className="rounded-lg bg-rose-500/10 border border-rose-500/20 p-3 text-xs text-rose-400">
          {message}
        </div>
      ) : null}

      <Button
        type="submit"
        isLoading={loading}
        disabled={!repoUrl.trim() || loading}
        className="w-full"
        variant="indigo"
      >
        <Plus className="mr-2 h-4 w-4" />
        Add Repository
      </Button>
    </form>
  );
}
