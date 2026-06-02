"use client";

import React, { useState, useCallback } from "react";
import {
  Map, RefreshCw, Copy, Check, Download, ChevronDown, ChevronRight,
  Layers, Box, GitBranch, Workflow, Users, Wrench, BookOpen, Terminal, Cpu,
  AlertCircle,
} from "lucide-react";
import {
  getBlueprint,
  generateBlueprint,
  type BlueprintResult,
  type BlueprintModule,
  type BlueprintWorkflow,
  type BlueprintBuildStep,
} from "@/lib/api";

type Props = { repoId: string };

// ---------------------------------------------------------------------------
// Collapsible card
// ---------------------------------------------------------------------------
function Section({
  title, icon, children, defaultOpen = true,
}: {
  title: string; icon: React.ReactNode; children: React.ReactNode; defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] overflow-hidden">
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center gap-3 px-5 py-4 text-left hover:bg-white/[0.02] transition-colors"
      >
        <span className="text-muted-foreground">{icon}</span>
        <span className="font-semibold text-sm flex-1">{title}</span>
        {open ? <ChevronDown size={14} className="text-muted-foreground" /> : <ChevronRight size={14} className="text-muted-foreground" />}
      </button>
      {open && <div className="px-5 pb-5">{children}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Copy button
// ---------------------------------------------------------------------------
function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = useCallback(() => {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }, [text]);
  return (
    <button
      onClick={copy}
      className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors"
    >
      {copied ? <Check size={12} className="text-emerald-400" /> : <Copy size={12} />}
      {copied ? "Copied!" : label}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Badge
// ---------------------------------------------------------------------------
function Tag({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-white/[0.06] text-muted-foreground border border-white/[0.05]">
      {children}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Section renderers
// ---------------------------------------------------------------------------

function ProjectOverviewSection({ data }: { data: BlueprintResult["project_overview"] }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Tag>{data.project_type}</Tag>
        <Tag>{data.architecture_style}</Tag>
        <Tag>{data.primary_language}</Tag>
        {data.detection_confidence && <Tag>Confidence: {data.detection_confidence}</Tag>}
      </div>
      <p className="text-sm text-muted-foreground leading-relaxed">{data.description}</p>
      {data.repository_url && (
        <p className="text-xs text-muted-foreground/60 font-mono">{data.repository_url}</p>
      )}
    </div>
  );
}

function TechStackSection({ data }: { data: BlueprintResult["technology_stack"] }) {
  const categories: Record<string, { label: string; color: string }> = {
    frontend: { label: "Frontend", color: "text-blue-400" },
    backend: { label: "Backend", color: "text-emerald-400" },
    database: { label: "Database", color: "text-amber-400" },
    ai: { label: "AI / ML", color: "text-purple-400" },
    infrastructure: { label: "Infrastructure", color: "text-slate-400" },
  };
  return (
    <div className="space-y-3">
      {Object.entries(categories).map(([key, { label, color }]) => {
        const items = (data as any)[key] as string[] | undefined;
        if (!items || items.length === 0) return null;
        return (
          <div key={key} className="flex items-start gap-3">
            <span className={`text-[11px] font-bold uppercase tracking-wider w-20 shrink-0 mt-0.5 ${color}`}>
              {label}
            </span>
            <div className="flex flex-wrap gap-1.5">
              {items.map(item => <Tag key={item}>{item}</Tag>)}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function ArchitectureSection({ data }: { data: BlueprintResult["architecture_overview"] }) {
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Tag>{data.style}</Tag>
      </div>
      <p className="text-sm text-muted-foreground leading-relaxed whitespace-pre-line">
        {data.explanation}
      </p>
      {data.layers && data.layers.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground/60">Layers</h4>
          <div className="space-y-1.5">
            {data.layers.map((layer, i) => (
              <div key={i} className="flex items-start gap-3 p-2.5 rounded-lg bg-white/[0.02] border border-white/[0.04]">
                <span className="text-[11px] font-bold text-muted-foreground/50 w-5 shrink-0 mt-0.5">{i + 1}</span>
                <div className="flex-1 min-w-0">
                  <span className="text-xs font-semibold text-foreground">{layer.name}</span>
                  <span className="text-xs text-muted-foreground ml-2">— {layer.responsibility}</span>
                </div>
                <span className="text-[10px] text-muted-foreground/50 shrink-0">{layer.file_count} files</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function ModulesSection({ data }: { data: BlueprintModule[] }) {
  return (
    <div className="space-y-3">
      {data.map((mod, i) => (
        <div key={i} className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01] space-y-2">
          <div className="flex items-start justify-between gap-2">
            <div>
              <span className="text-sm font-semibold text-foreground">{mod.name}</span>
              <span className="text-[11px] text-muted-foreground/50 ml-2 font-mono">{mod.directory}</span>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              <Tag>{mod.file_count} files</Tag>
              {mod.has_tests && <Tag>✓ tests</Tag>}
            </div>
          </div>
          <p className="text-xs text-muted-foreground">{mod.purpose}</p>
          {mod.key_files.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {mod.key_files.map(f => (
                <span key={f} className="text-[10px] font-mono bg-white/[0.04] rounded px-1.5 py-0.5 text-muted-foreground/60">
                  {f.split("/").slice(-2).join("/")}
                </span>
              ))}
            </div>
          )}
          {mod.languages.length > 0 && (
            <div className="flex gap-1">
              {mod.languages.map(l => <Tag key={l}>{l}</Tag>)}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function WorkflowsSection({ data }: { data: BlueprintWorkflow[] }) {
  return (
    <div className="space-y-4">
      {data.map((wf, i) => (
        <div key={i} className="p-3 rounded-lg border border-white/[0.05] bg-white/[0.01] space-y-3">
          <h4 className="text-sm font-semibold text-foreground">{wf.name}</h4>
          <div className="grid grid-cols-1 gap-2 text-xs">
            <div>
              <span className="font-semibold text-muted-foreground/60 uppercase tracking-wide text-[10px]">Trigger</span>
              <p className="text-muted-foreground mt-0.5">{wf.trigger}</p>
            </div>
            <div>
              <span className="font-semibold text-muted-foreground/60 uppercase tracking-wide text-[10px]">Steps</span>
              <ol className="mt-1 space-y-1">
                {wf.steps.map((step, si) => (
                  <li key={si} className="flex items-start gap-2 text-muted-foreground">
                    <span className="text-[10px] font-bold text-muted-foreground/40 w-4 shrink-0 mt-0.5">{si + 1}.</span>
                    {step}
                  </li>
                ))}
              </ol>
            </div>
            <div>
              <span className="font-semibold text-muted-foreground/60 uppercase tracking-wide text-[10px]">Output</span>
              <p className="text-muted-foreground mt-0.5">{wf.output}</p>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

function SystemComponentsSection({ data }: { data: BlueprintResult["system_components"] }) {
  const cats = [
    { key: "services", label: "Services" },
    { key: "apis", label: "APIs" },
    { key: "databases", label: "Databases" },
    { key: "storage", label: "Storage" },
    { key: "background_jobs", label: "Background Jobs" },
  ];
  return (
    <div className="space-y-4">
      {cats.map(({ key, label }) => {
        const items = (data as any)[key] as any[];
        if (!items || items.length === 0) return null;
        return (
          <div key={key}>
            <h4 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground/60 mb-2">{label}</h4>
            <div className="space-y-1">
              {items.map((item: any, i: number) => (
                <div key={i} className="flex items-start gap-2 text-xs p-2 rounded-md bg-white/[0.02]">
                  <span className="font-semibold text-foreground">{item.name}</span>
                  {(item.purpose || item.path || item.type) && (
                    <span className="text-muted-foreground">— {item.purpose || item.path || item.type}</span>
                  )}
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function OnboardingSection({ data }: { data: BlueprintResult["onboarding_guide"] }) {
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground leading-relaxed">{data.notes}</p>
      {data.recommended_reading_order.length > 0 && (
        <div>
          <h4 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground/60 mb-2">Recommended Reading Order</h4>
          <ol className="space-y-1">
            {data.recommended_reading_order.map((item, i) => (
              <li key={i} className="flex items-start gap-2 text-xs text-muted-foreground">
                <span className="text-muted-foreground/40 font-bold w-5 shrink-0">{i + 1}.</span>
                <span className="font-mono text-muted-foreground/80">{item}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
      {data.recommended_modules.length > 0 && (
        <div>
          <h4 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground/60 mb-2">Start with These Modules</h4>
          <div className="flex flex-wrap gap-1.5">
            {data.recommended_modules.map(m => <Tag key={m}>{m}</Tag>)}
          </div>
        </div>
      )}
      {data.high_attention_files.length > 0 && (
        <div>
          <h4 className="text-[11px] font-bold uppercase tracking-wider text-amber-500/70 mb-2">High-Attention Files (Risk)</h4>
          <div className="space-y-1">
            {data.high_attention_files.map((f, i) => (
              <div key={i} className="text-xs font-mono text-amber-400/80 bg-amber-400/5 px-2 py-1 rounded">
                {f}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function BuildPlanSection({ data }: { data: BlueprintBuildStep[] }) {
  return (
    <div className="space-y-2">
      {data.map((step, i) => (
        <div key={i} className="flex items-start gap-3 p-3 rounded-lg border border-white/[0.05] bg-white/[0.01]">
          <span className="flex items-center justify-center w-6 h-6 rounded-full bg-white/[0.06] text-[11px] font-bold shrink-0 mt-0.5">
            {step.step}
          </span>
          <div>
            <p className="text-sm font-semibold text-foreground">{step.title}</p>
            <p className="text-xs text-muted-foreground mt-0.5 leading-relaxed">{step.description}</p>
          </div>
        </div>
      ))}
    </div>
  );
}

function CodingPromptSection({ data }: { data: string }) {
  return (
    <div className="space-y-2">
      <div className="flex justify-end">
        <CopyButton text={data} label="Copy Prompt" />
      </div>
      <pre className="text-xs font-mono text-muted-foreground whitespace-pre-wrap leading-relaxed bg-white/[0.02] rounded-lg p-4 border border-white/[0.05] overflow-auto max-h-80">
        {data}
      </pre>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main client component
// ---------------------------------------------------------------------------

export function BlueprintClient({ repoId }: Props) {
  const [blueprint, setBlueprint] = useState<BlueprintResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [initialized, setInitialized] = useState(false);

  // On mount, try to load cached blueprint
  React.useEffect(() => {
    async function init() {
      setFetching(true);
      try {
        const cached = await getBlueprint(repoId);
        if (cached) setBlueprint(cached);
      } catch {
        // no cached blueprint, show empty state
      } finally {
        setFetching(false);
        setInitialized(true);
      }
    }
    init();
  }, [repoId]);

  const handleGenerate = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await generateBlueprint(repoId);
      setBlueprint(result);
    } catch (err: any) {
      setError(err.message || "Generation failed. Please try again.");
    } finally {
      setLoading(false);
    }
  }, [repoId]);

  const downloadMarkdown = useCallback(() => {
    if (!blueprint) return;
    const lines: string[] = [];
    const { project_overview: po, technology_stack: ts, architecture_overview: ao,
            major_modules, core_workflows, onboarding_guide, build_plan, coding_prompt } = blueprint;

    lines.push(`# Architecture Blueprint`);
    lines.push(`\n## 1. Project Overview`);
    lines.push(`**Type:** ${po.project_type}`);
    lines.push(`**Architecture:** ${po.architecture_style}`);
    lines.push(`**Language:** ${po.primary_language}`);
    lines.push(`\n${po.description}`);

    lines.push(`\n## 2. Technology Stack`);
    for (const [cat, items] of Object.entries(ts)) {
      if (items && (items as string[]).length > 0)
        lines.push(`**${cat}:** ${(items as string[]).join(", ")}`);
    }

    lines.push(`\n## 3. Architecture Overview`);
    lines.push(ao.explanation);

    lines.push(`\n## 4. Major Modules`);
    for (const m of major_modules) {
      lines.push(`\n### ${m.name}`);
      lines.push(`${m.purpose}`);
      lines.push(`Key files: ${m.key_files.join(", ")}`);
    }

    lines.push(`\n## 5. Core Workflows`);
    for (const wf of core_workflows) {
      lines.push(`\n### ${wf.name}`);
      lines.push(`**Trigger:** ${wf.trigger}`);
      lines.push(`**Steps:**\n${wf.steps.map((s, i) => `${i + 1}. ${s}`).join("\n")}`);
      lines.push(`**Output:** ${wf.output}`);
    }

    lines.push(`\n## 6. Developer Onboarding`);
    lines.push(onboarding_guide.notes);
    lines.push(`\n**Reading Order:**`);
    onboarding_guide.recommended_reading_order.forEach((f, i) => lines.push(`${i + 1}. ${f}`));

    lines.push(`\n## 7. Build Plan`);
    for (const step of build_plan) {
      lines.push(`\n### Step ${step.step}: ${step.title}`);
      lines.push(step.description);
    }

    lines.push(`\n## 8. AI Coding Prompt`);
    lines.push("```");
    lines.push(coding_prompt);
    lines.push("```");

    const blob = new Blob([lines.join("\n")], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `blueprint-${repoId}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }, [blueprint, repoId]);

  // Loading skeleton
  if (fetching) {
    return (
      <div className="max-w-4xl mx-auto space-y-4 animate-pulse">
        {[1,2,3].map(i => (
          <div key={i} className="h-32 rounded-xl bg-white/[0.03] border border-white/[0.05]" />
        ))}
      </div>
    );
  }

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <Map size={20} className="text-muted-foreground" />
          <div>
            <h1 className="text-lg font-semibold">Repository Blueprint</h1>
            <p className="text-xs text-muted-foreground">
              Reverse-engineered architecture map of this codebase
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {blueprint && (
            <>
              <button
                onClick={downloadMarkdown}
                className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors"
              >
                <Download size={12} /> Download .md
              </button>
              <button
                onClick={handleGenerate}
                disabled={loading}
                className="flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-white/[0.05] hover:bg-white/[0.08] text-muted-foreground hover:text-foreground transition-colors disabled:opacity-50"
              >
                <RefreshCw size={12} className={loading ? "animate-spin" : ""} />
                {loading ? "Regenerating..." : "Regenerate"}
              </button>
            </>
          )}
          {!blueprint && initialized && (
            <button
              onClick={handleGenerate}
              disabled={loading}
              className="flex items-center gap-2 text-sm font-semibold px-4 py-2 rounded-lg bg-foreground text-background hover:bg-foreground/90 transition-colors disabled:opacity-50"
            >
              <Map size={14} />
              {loading ? "Generating Blueprint..." : "Generate Blueprint"}
            </button>
          )}
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="flex items-start gap-3 p-4 rounded-xl border border-rose-500/20 bg-rose-500/5 text-sm text-rose-400">
          <AlertCircle size={16} className="shrink-0 mt-0.5" />
          <div>
            <p className="font-semibold">Generation failed</p>
            <p className="text-xs mt-0.5 text-rose-400/70">{error}</p>
          </div>
        </div>
      )}

      {/* Loading state */}
      {loading && !blueprint && (
        <div className="flex flex-col items-center justify-center py-20 gap-4">
          <div className="relative">
            <Map size={40} className="text-muted-foreground/30" />
            <RefreshCw size={18} className="absolute -top-1 -right-1 text-muted-foreground animate-spin" />
          </div>
          <div className="text-center">
            <p className="text-sm font-semibold">Analyzing repository...</p>
            <p className="text-xs text-muted-foreground mt-1">
              Gathering dependency graph, tech stack, and architecture signals
            </p>
          </div>
        </div>
      )}

      {/* Empty state */}
      {!blueprint && !loading && initialized && (
        <div className="flex flex-col items-center justify-center py-20 gap-4 rounded-xl border border-white/[0.05] bg-white/[0.01]">
          <Map size={40} className="text-muted-foreground/30" />
          <div className="text-center">
            <p className="text-sm font-semibold">No blueprint generated yet</p>
            <p className="text-xs text-muted-foreground mt-1">
              Click "Generate Blueprint" to reverse-engineer this repository's architecture
            </p>
          </div>
        </div>
      )}

      {/* Blueprint sections */}
      {blueprint && (
        <>
          {/* Metadata bar */}
          <div className="flex flex-wrap gap-2 text-[11px] text-muted-foreground">
            <Tag>{blueprint.metadata.total_files} files</Tag>
            <Tag>{blueprint.metadata.total_edges} edges</Tag>
            <Tag>{Math.round(blueprint.metadata.test_ratio * 100)}% test coverage</Tag>
            <Tag>{blueprint.generation_mode === "llm_enhanced" ? "AI-enhanced" : "Deterministic"}</Tag>
            {blueprint.llm_model && <Tag>{blueprint.llm_model}</Tag>}
            <span className="ml-auto text-muted-foreground/40">
              Generated {new Date(blueprint.generated_at).toLocaleString()}
            </span>
          </div>

          <Section title="1. Project Overview" icon={<Box size={15} />}>
            <ProjectOverviewSection data={blueprint.project_overview} />
          </Section>

          <Section title="2. Technology Stack" icon={<Cpu size={15} />}>
            <TechStackSection data={blueprint.technology_stack} />
          </Section>

          <Section title="3. Architecture Overview" icon={<Layers size={15} />}>
            <ArchitectureSection data={blueprint.architecture_overview} />
          </Section>

          <Section title="4. Major Modules" icon={<Box size={15} />}>
            <ModulesSection data={blueprint.major_modules} />
          </Section>

          <Section title="5. Core Workflows" icon={<Workflow size={15} />}>
            <WorkflowsSection data={blueprint.core_workflows} />
          </Section>

          <Section title="6. System Components" icon={<GitBranch size={15} />} defaultOpen={false}>
            <SystemComponentsSection data={blueprint.system_components} />
          </Section>

          <Section title="7. Developer Onboarding Guide" icon={<Users size={15} />}>
            <OnboardingSection data={blueprint.onboarding_guide} />
          </Section>

          <Section title="8. Build Plan" icon={<Wrench size={15} />}>
            <BuildPlanSection data={blueprint.build_plan} />
          </Section>

          <Section title="9. AI Coding Prompt" icon={<Terminal size={15} />} defaultOpen={false}>
            <CodingPromptSection data={blueprint.coding_prompt} />
          </Section>
        </>
      )}
    </div>
  );
}
