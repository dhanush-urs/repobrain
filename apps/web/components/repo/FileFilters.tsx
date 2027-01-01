"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import type { FileRecord } from "@/lib/types";
import { getFileIntelligence, type FileIntelligenceRecord } from "@/lib/api";
import { Input } from "@/components/common/Input";
import {
  Search,
  Filter,
  FileCode,
  GitBranch,
  Workflow,
  MessageSquare,
  ArrowUpDown,
  PanelRightClose,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { FileInspectorPane } from "./FileInspectorPane";

type Props = {
  repoId: string;
  files: FileRecord[];
};

// ---------------------------------------------------------------------------
// Intelligence Tags & Language Inference
// ---------------------------------------------------------------------------

const TAG_COLORS: Record<string, string> = {
  API: "bg-blue-500/10 text-blue-400 border-blue-500/20",
  MODEL: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
  SERVICE: "bg-indigo-500/10 text-indigo-400 border-indigo-500/20",
  MIGRATION: "bg-orange-500/10 text-orange-400 border-orange-500/20",
  AUTH: "bg-rose-500/10 text-rose-400 border-rose-500/20",
  TEST: "bg-yellow-500/10 text-yellow-400 border-yellow-500/20",
  UI: "bg-pink-500/10 text-pink-400 border-pink-500/20",
  CONFIG: "bg-slate-500/10 text-slate-400 border-slate-500/20",
  RETRIEVAL: "bg-cyan-500/10 text-cyan-400 border-cyan-500/20",
  AGENT: "bg-purple-500/10 text-purple-400 border-purple-500/20",
  UTIL: "bg-zinc-500/10 text-zinc-400 border-zinc-500/20",
  DATABASE: "bg-teal-500/10 text-teal-400 border-teal-500/20",
  CORE: "bg-indigo-500/10 text-indigo-400 border-indigo-500/20",
  VECTOR: "bg-cyan-500/10 text-cyan-400 border-cyan-500/20",
  EMBEDDING: "bg-cyan-500/10 text-cyan-400 border-cyan-500/20",
  DEFAULT: "bg-slate-500/10 text-slate-400 border-slate-500/20",
};

const guessLanguage = (path: string, defaultLang?: string | null) => {
  if (
    defaultLang &&
    defaultLang !== "unknown" &&
    defaultLang !== "code" &&
    defaultLang !== "text"
  )
    return defaultLang;
  const ext = path.split(".").pop()?.toLowerCase();
  switch (ext) {
    case "py":
      return "Python";
    case "ts":
    case "tsx":
      return "TypeScript";
    case "js":
    case "jsx":
      return "JavaScript";
    case "rs":
      return "Rust";
    case "go":
      return "Go";
    case "json":
      return "JSON";
    case "md":
    case "mdx":
      return "Markdown";
    case "sh":
    case "bash":
      return "Shell";
    case "html":
      return "HTML";
    case "css":
      return "CSS";
    case "yml":
    case "yaml":
      return "YAML";
    case "toml":
      return "TOML";
    case "sql":
      return "SQL";
    case "c":
    case "cpp":
    case "h":
    case "hpp":
      return "C/C++";
    case "java":
      return "Java";
    default:
      return "text";
  }
};

const guessRole = (path: string, defaultRole?: string | null) => {
  const p = path.toLowerCase();

  // Specific YAML / Infra Heuristics
  if (p.includes(".github/workflows/")) return "CI PIPELINE";
  if (p.includes("docker-compose")) return "CONTAINER ORCHESTRATION";
  if (p.includes("dockerfile")) return "CONTAINER IMAGE";
  if (
    p.includes("chart.yaml") ||
    p.includes("values.yaml") ||
    p.includes("/helm/")
  )
    return "KUBERNETES MANIFEST";
  if (
    p.includes("package.json") ||
    p.includes("pnpm-lock.yaml") ||
    p.includes("yarn.lock") ||
    p.includes("requirements.txt")
  )
    return "DEPENDENCY LOCK";

  if (
    p.includes("/api/") ||
    p.includes("/routes/") ||
    p.includes("/controllers/")
  )
    return "API";
  if (
    p.includes("/models/") ||
    p.includes("/entities/") ||
    p.includes("/schema/")
  )
    return "MODEL";
  if (p.includes("/services/") || p.includes("/core/")) return "SERVICE";
  if (p.includes("/migrations/") || p.includes("/alembic/")) return "MIGRATION";
  if (p.includes("/auth/") || p.includes("/security/")) return "AUTH";
  if (
    p.includes("/tests/") ||
    p.includes("/__tests__/") ||
    p.includes("/spec/")
  )
    return "TEST";
  if (p.includes("/components/") || p.includes("/ui/") || p.includes("/views/"))
    return "UI";
  if (p.includes("config") || p.includes("settings") || p.includes(".env"))
    return "CONFIG";
  if (
    p.includes("retrieval") ||
    p.includes("embeddings") ||
    p.includes("vector")
  )
    return "RETRIEVAL";
  if (p.includes("agent") || p.includes("llm")) return "AGENT";
  if (p.includes("utils/") || p.includes("helpers/")) return "UTIL";
  if (p.includes("/db/") || p.includes("/database/")) return "DATABASE";
  if (defaultRole && defaultRole !== "unknown")
    return defaultRole.toUpperCase();
  return null;
};

type SortMode = "importance" | "path";

export function FileFilters({ repoId, files }: Props) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const selectedFileId = searchParams.get("file");
  const pathParam = searchParams.get("path");
  const lineParam = searchParams.get("line");
  const highlightLines = lineParam
    ? [parseInt(lineParam, 10)].filter((n) => !isNaN(n))
    : undefined;

  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("all");

  useEffect(() => {
    if (pathParam && files.length > 0) {
      const targetFile = files.find((f) => f.path === pathParam);
      if (targetFile) {
        const nextQuery = lineParam
          ? `?file=${encodeURIComponent(targetFile.id)}&line=${encodeURIComponent(lineParam)}`
          : `?file=${encodeURIComponent(targetFile.id)}`;
        router.replace(nextQuery, { scroll: false });
      }
    }
  }, [pathParam, lineParam, files, router]);
  const [sortMode, setSortMode] = useState<SortMode>("importance");
  const [visibleCount, setVisibleCount] = useState(100);

  useEffect(() => {
    setVisibleCount(100);
  }, [query, kind, sortMode]);

  // Canonical intelligence — fetched once, used as primary source
  const [intel, setIntel] = useState<Map<string, FileIntelligenceRecord>>(
    new Map()
  );
  const [intelByPath, setIntelByPath] = useState<
    Map<string, FileIntelligenceRecord>
  >(new Map());

  useEffect(() => {
    let cancelled = false;
    getFileIntelligence(repoId, 500)
      .then((res) => {
        if (cancelled || !res.files?.length) return;
        const byId = new Map<string, FileIntelligenceRecord>();
        const byPath = new Map<string, FileIntelligenceRecord>();
        for (const rec of res.files) {
          byId.set(rec.file_id, rec);
          byPath.set(rec.path, rec);
        }
        setIntel(byId);
        setIntelByPath(byPath);
      })
      .catch(() => {
        /* degrade gracefully — keep empty maps */
      });
    return () => {
      cancelled = true;
    };
  }, [repoId]);

  const kinds = useMemo(() => {
    const values = Array.from(new Set(files.map((f) => f.file_kind))).sort();
    return ["all", ...values];
  }, [files]);

  // Enrich each file with canonical intelligence (preferred) or local fallback
  const filesEnriched = useMemo(
    () =>
      files.map((f) => {
        const rec = intel.get(f.id) || intelByPath.get(f.path);
        const role = rec ? rec.role : guessRole(f.path, "unknown");
        const importanceScore = rec?.importance_score ?? null;
        const inbound = rec?.inbound_edge_count ?? null;
        const semantic = rec?.semantic_edge_count ?? null;
        const symbols = rec?.symbol_count ?? null;
        return {
          ...f,
          _role: role,
          _importance: importanceScore,
          _inbound: inbound,
          _semantic: semantic,
          _symbols: symbols,
        };
      }),
    [files, intel, intelByPath]
  );

  const filtered = useMemo(() => {
    // Pre-filter: remove cache, build artifacts, lock files, and generated files
    // Keep important dotfiles (.gitignore, .env.example, etc.)
    const JUNK_PATTERNS = [
      /\/__pycache__\//,
      /\.pyc$/,
      /\.pyo$/,
      /\/\.pytest_cache\//,
      /\/node_modules\//,
      /\/dist\//,
      /\/build\//,
      /\/\.next\//,
      /\/\.cache\//,
      /\/coverage\//,
      /\/\.mypy_cache\//,
      /\/\.ruff_cache\//,
      /\/\.tox\//,
      /\/venv\//,
      /\/\.venv\//,
      /\/env\//,
      /\/\.env\//,
      /\/htmlcov\//,
      /\/\.eggs\//,
      /\/.*\.egg-info\//,
      /package-lock\.json$/,
      /pnpm-lock\.yaml$/,
      /yarn\.lock$/,
      /poetry\.lock$/,
      /Pipfile\.lock$/,
      /Cargo\.lock$/,
      /composer\.lock$/,
      /Gemfile\.lock$/,
    ];

    const ALWAYS_KEEP = [
      ".gitignore",
      ".gitattributes",
      ".editorconfig",
      ".env.example",
      ".nvmrc",
      "Makefile",
      "Dockerfile",
    ];

    let result = filesEnriched.filter((file) => {
      const p = file.path || "";
      // Always keep important dotfiles and config files regardless of other rules
      if (ALWAYS_KEEP.some((k) => p.endsWith(k) || p.endsWith("/" + k)))
        return true;
      // Exclude junk patterns
      if (JUNK_PATTERNS.some((rx) => rx.test(p))) return false;
      // Also exclude files the backend flagged as generated or vendor (fields exist at runtime)
      if ((file as any).is_generated || (file as any).is_vendor) return false;
      return true;
    });

    result = result.filter((file) => {
      let matchesQuery = true;
      const q = query.trim().toLowerCase();

      if (q) {
        // Advanced Query Routing
        if (q.startsWith("ext:")) {
          const ext = q.replace("ext:", "").trim();
          matchesQuery = file.path.toLowerCase().endsWith(`.${ext}`);
        } else if (q.startsWith("role:")) {
          const r = q.replace("role:", "").trim();
          matchesQuery = (file._role || "").toLowerCase().includes(r);
        } else if (q.startsWith("path:")) {
          const p = q.replace("path:", "").trim();
          matchesQuery = file.path.toLowerCase().includes(p);
        } else {
          // Default strict path search
          matchesQuery = (file.path || "").toLowerCase().includes(q);
        }
      }

      const matchesKind = kind === "all" || (file.file_kind || "file") === kind;
      return matchesQuery && matchesKind;
    });

    if (sortMode === "importance") {
      result = [...result].sort((a, b) => {
        // Prefer canonical importance_score; fall back to role-priority heuristic
        const ia = a._importance;
        const ib = b._importance;
        if (ia !== null && ib !== null) return ib - ia;
        if (ia !== null) return -1;
        if (ib !== null) return 1;
        // Both null — use role priority
        const _ROLE_PRI: Record<string, number> = {
          entrypoint: 0,
          route: 1,
          service: 2,
          model: 3,
          schema: 3,
          repository: 4,
          frontend: 5,
          config: 6,
          utility: 7,
          test: 8,
        };
        const pa = a._role ? (_ROLE_PRI[a._role] ?? 9) : 9;
        const pb = b._role ? (_ROLE_PRI[b._role] ?? 9) : 9;
        if (pa !== pb) return pa - pb;
        return a.path.localeCompare(b.path);
      });
    }

    return result;
  }, [filesEnriched, query, kind, sortMode]);

  return (
    <div className="flex flex-col flex-1 min-w-0 space-y-4 p-4 h-full">
      {/* Search + filter + sort bar */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search files... (try ext:tsx or role:api)"
            className="pl-9 h-8 text-xs bg-slate-900 border-white/5 focus:border-indigo-500/30 transition-colors rounded-md w-full"
          />
        </div>
        <div className="flex items-center gap-2">
          <Filter size={14} className="text-slate-700 shrink-0" />
          <select
            value={kind}
            onChange={(e) => setKind(e.target.value)}
            className="rounded-md border border-white/5 bg-slate-900 px-2 py-1 h-8 text-[11px] font-semibold text-slate-400 outline-none focus:border-indigo-500/30 transition-colors"
          >
            {kinds.map((value) => (
              <option key={value} value={value} className="bg-slate-950">
                {value === "all" ? "All types" : value}
              </option>
            ))}
          </select>
          <button
            onClick={() =>
              setSortMode((s) => (s === "importance" ? "path" : "importance"))
            }
            className={cn(
              "flex items-center gap-1.5 h-8 rounded-md border px-3 py-1 text-[11px] font-bold uppercase tracking-wider transition-all",
              sortMode === "importance"
                ? "border-indigo-500/20 bg-indigo-500/5 text-indigo-400"
                : "border-white/5 bg-slate-900 text-slate-600 hover:text-slate-400 hover:bg-white/5"
            )}
            title="Toggle sort: importance / path"
          >
            <ArrowUpDown size={12} />
            {sortMode === "importance" ? "Importance" : "Path"}
          </button>
        </div>
      </div>

      <div className="text-xs text-slate-500 px-1 mb-2">
        {filtered.length} of {files.length} files
      </div>

      {/* Split Pane Container */}
      <div className="flex flex-1 min-h-0 overflow-hidden rounded-lg border border-border/40 shadow-premium relative">
        {/* Left: File list */}
        <div
          className={cn(
            "flex flex-col overflow-hidden bg-slate-950/40 relative transition-all duration-300",
            selectedFileId
              ? "w-1/2 border-r border-border/40 hidden md:flex"
              : "w-full"
          )}
        >
          <div
            className="flex-1 overflow-y-auto overflow-x-auto custom-scrollbar flex flex-col relative"
            onScroll={(e) => {
              const target = e.currentTarget;
              if (
                target.scrollHeight - target.scrollTop <=
                target.clientHeight + 200
              ) {
                if (visibleCount < filtered.length) {
                  setVisibleCount((v) => v + 50);
                }
              }
            }}
          >
            <div className="grid grid-cols-12 min-w-[600px] border-b border-white/5 bg-slate-900/95 backdrop-blur-md px-4 py-2 text-[10px] font-bold uppercase tracking-wider text-slate-600 sticky top-0 z-10">
              <div className="col-span-12 sm:col-span-6">File Path</div>
              <div className="hidden sm:col-span-2 sm:block text-center">
                Role
              </div>
              <div className="hidden sm:col-span-2 sm:block text-center">
                Signals
              </div>
              <div className="hidden sm:col-span-2 sm:block text-right">
                Actions
              </div>
            </div>

            <div className="divide-y divide-white/[0.04] pb-2">
              {filtered.slice(0, visibleCount).map((file) => {
                const role = guessRole(file.path, file._role);
                const roleLabel = role ? role : null;
                const roleColor = role
                  ? TAG_COLORS[role] || TAG_COLORS.DEFAULT
                  : null;

                const language = guessLanguage(file.path, file.language);

                // Compact signals from canonical intelligence
                const signals: string[] = [];
                if (file._inbound && file._inbound >= 3)
                  signals.push(`↙ ${file._inbound}`);
                if (file._semantic && file._semantic >= 1)
                  signals.push(`⬡ ${file._semantic}`);
                if (file._symbols && file._symbols >= 1)
                  signals.push(`ƒ ${file._symbols}`);

                return (
                  <div
                    key={file.id}
                    className="group grid grid-cols-12 min-w-[600px] items-center px-4 py-1.5 hover:bg-white/[0.01] transition-colors relative border-b border-white/[0.02] last:border-0"
                  >
                    {/* Path */}
                    <div className="col-span-12 sm:col-span-6 flex items-center gap-2.5 min-w-0">
                      <div className="rounded bg-slate-900/50 p-1 text-slate-700 border border-white/5 group-hover:text-indigo-400 group-hover:border-indigo-500/20 transition-all shrink-0 shadow-inner">
                        <FileCode size={13} />
                      </div>
                      <div
                        onClick={() =>
                          router.push(`?file=${file.id}`, { scroll: false })
                        }
                        className="min-w-0 flex-1 hover:underline decoration-white/20 underline-offset-4 cursor-pointer"
                      >
                        <div className="truncate text-[12px] text-slate-300 group-hover:text-slate-100 transition-colors font-medium">
                          {file.path}
                        </div>
                        <div className="flex items-center gap-2 sm:hidden mt-0.5">
                          <span className="text-[10px] text-slate-600 font-mono">
                            {language}
                          </span>
                          {roleLabel && roleColor && (
                            <span
                              className={cn(
                                "rounded border px-1.5 py-0 text-[9px] font-bold uppercase tracking-wider",
                                roleColor
                              )}
                            >
                              {roleLabel}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* Role badge — canonical preferred */}
                    <div className="hidden sm:col-span-2 sm:flex items-center justify-center">
                      {roleLabel && roleColor ? (
                        <span
                          className={cn(
                            "rounded border px-1.5 py-0 text-[9px] font-bold uppercase tracking-wider",
                            roleColor
                          )}
                        >
                          {roleLabel}
                        </span>
                      ) : (
                        <span className="text-[10px] text-slate-800 tracking-widest">
                          —
                        </span>
                      )}
                    </div>

                    {/* Signals — from canonical intelligence */}
                    <div className="hidden sm:col-span-2 sm:flex items-center justify-center gap-1.5">
                      {signals.length > 0 ? (
                        signals.slice(0, 2).map((s, i) => (
                          <span
                            key={i}
                            className="text-[9px] font-mono text-slate-600 bg-white/[0.02] border border-white/5 rounded px-1 py-0.5"
                          >
                            {s}
                          </span>
                        ))
                      ) : (
                        <span className="text-[10px] text-slate-800 font-mono">
                          {language}
                        </span>
                      )}
                    </div>

                    {/* Quick actions - Only visible on hover */}
                    <div className="hidden sm:col-span-2 sm:flex items-center justify-end gap-1 opacity-0 group-hover:opacity-100 transition-opacity absolute right-4 bg-slate-950/80 backdrop-blur-sm pl-2 rounded-l-md">
                      <Link
                        href={`/repos/${repoId}/files/${file.id}`}
                        title="View file"
                        className="relative z-20"
                      >
                        <button className="rounded-lg p-1.5 text-slate-500 hover:text-indigo-400 hover:bg-indigo-500/10 transition-colors">
                          <FileCode className="h-3.5 w-3.5" />
                        </button>
                      </Link>
                      <Link
                        href={`/repos/${repoId}/graph?view=files`}
                        title="Open in graph"
                        className="relative z-20"
                      >
                        <button className="rounded-lg p-1.5 text-slate-500 hover:text-cyan-400 hover:bg-cyan-500/10 transition-colors">
                          <GitBranch className="h-3.5 w-3.5" />
                        </button>
                      </Link>
                      <Link
                        href={`/repos/${repoId}/flows?mode=file&query=${encodeURIComponent(file.path)}`}
                        title="Trace flow"
                        className="relative z-20"
                      >
                        <button className="rounded-lg p-1.5 text-slate-500 hover:text-violet-400 hover:bg-violet-500/10 transition-colors">
                          <Workflow className="h-3.5 w-3.5" />
                        </button>
                      </Link>
                      <Link
                        href={`/repos/${repoId}/ask`}
                        title="Ask about file"
                        className="relative z-20"
                      >
                        <button className="rounded-lg p-1.5 text-slate-500 hover:text-amber-400 hover:bg-amber-500/10 transition-colors">
                          <MessageSquare className="h-3.5 w-3.5" />
                        </button>
                      </Link>
                    </div>
                  </div>
                );
              })}

              {filtered.length === 0 && (
                <div className="flex flex-col items-center justify-center py-16 px-6 text-center">
                  <Search className="h-6 w-6 text-slate-600 mb-3" />
                  <h4 className="text-sm font-semibold text-white mb-1">
                    No matches
                  </h4>
                  <p className="text-xs text-slate-500">
                    Refine your search or change the type filter.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Right: Inspector Pane */}
        {selectedFileId && (
          <div className="flex-1 min-w-0 relative bg-slate-950 flex flex-col z-20">
            <FileInspectorPane
              repoId={repoId}
              fileId={selectedFileId}
              highlightLines={highlightLines}
              onClose={() => router.push("?", { scroll: false })}
            />
          </div>
        )}
      </div>
    </div>
  );
}
