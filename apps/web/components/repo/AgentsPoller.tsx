"use client";

import { useEffect, useState, useCallback } from "react";
import { AgentsLayout } from "@/components/repo/AgentsLayout";
import type { SystemSignal } from "@/components/repo/SystemSignals";
import { getAgents } from "@/lib/api";

type Props = {
  repoId: string;
  initialData: any;
  signals: SystemSignal[];
  signalHint?: string;
  signalHintHref?: string;
};

export function mergeAgentData(raw: any): any {
  if (!raw) return raw;
  const agents = raw.agents ?? {};
  const arch = agents.architecture ?? {};
  const flow = agents.flow ?? {};
  const risk = agents.risk ?? {};
  const test = agents.test ?? {};
  const doc = agents.documentation ?? {};
  const refactor = agents.refactor ?? {};
  const onboarding = agents.onboarding ?? {};
  const coordinator = raw.coordinator ?? {};
  const refined = raw.refined_agents ?? {};
  const refinedRisk = refined.risk ?? {};
  const refinedArch = refined.architecture ?? {};

  return {
    // Preserve status at top level
    status: raw.status,
    // Architecture — merged: HEAD fields + blueprint quality score fields
    modules: arch.modules ?? refinedArch.modules ?? [],
    health_score: coordinator.health_score ?? arch.health_score ?? null,
    health_breakdown:
      coordinator.health_breakdown ?? arch.health_breakdown ?? null,
    architecture_summary: arch.summary ?? refinedArch.summary ?? null,
    architecture_style:
      arch.architecture_style ?? refinedArch.architecture_style ?? null,
    // Blueprint quality score fields
    architecture_score:
      arch.architecture_score ?? refinedArch.architecture_score ?? null,
    architecture_label:
      arch.architecture_label ?? refinedArch.architecture_label ?? null,
    coupling_issues: arch.coupling_issues ?? refinedArch.coupling_issues ?? [],
    // HEAD: ArchetypeService fields
    architecture_pattern:
      arch.architecture_pattern ?? refinedArch.architecture_pattern ?? null,
    architecture_pattern_confidence:
      arch.architecture_pattern_confidence ??
      refinedArch.architecture_pattern_confidence ??
      null,
    domain_modules: arch.domain_modules ?? refinedArch.domain_modules ?? [],
    // Flow
    flows: flow.flows ?? flow.workflows ?? [],
    // Risk
    risk_files: (risk.top_risks ?? refinedRisk.top_risks ?? []).map(
      (r: any) => ({
        ...r,
        file: r.file ?? r.path ?? r.name,
        risk: r.risk_level ?? r.risk ?? "medium",
        is_on_critical_path: r.is_on_critical_path ?? false,
      })
    ),
    risk_insight: risk.risk_insight ?? refinedRisk.risk_insight ?? null,
    // Test gaps
    test_gaps: (test.gaps ?? test.test_gaps ?? []).map((g: any) => ({
      ...g,
      file: g.file ?? g.path ?? g.name,
      priority: g.priority ?? g.risk_level ?? "medium",
    })),
    test_ratio: test.test_ratio ?? null,
    // Coordinator
    coordinator_summary: coordinator.summary ?? null,
    coordinator_insights:
      coordinator.insights ?? coordinator.cross_agent_insights ?? [],
    coordinator_recommendations: coordinator.recommendations ?? [],
    narrative_verdict: coordinator.narrative_verdict ?? null,
    health_label: coordinator.health_label ?? null,
    // Evolution
    confidence_evolution: raw.confidence_evolution ?? null,
    // Documentation
    doc_summary: doc.summary ?? null,
    doc_coverage_pct: doc.doc_coverage_pct ?? null,
    has_readme: doc.has_readme ?? null,
    has_changelog: doc.has_changelog ?? null,
    undocumented_modules: doc.undocumented_modules ?? [],
    // Refactor
    refactor_summary: refactor.summary ?? null,
    refactor_opportunities: refactor.opportunities ?? [],
    // Onboarding
    onboarding_summary: onboarding.summary ?? null,
    onboarding_path: onboarding.reading_path ?? [],
    // Raw for debugging
    _raw: raw,
  };
}

export function AgentsPoller({
  repoId,
  initialData,
  signals,
  signalHint,
  signalHintHref,
}: Props) {
  const [data, setData] = useState(() => mergeAgentData(initialData));
  const isRunning = data?.status === "running" || data?.status === "idle";

  const poll = useCallback(async () => {
    try {
      const fresh = await getAgents(repoId);
      setData(mergeAgentData(fresh));
    } catch {
      // silent — keep showing last data
    }
  }, [repoId]);

  useEffect(() => {
    if (!isRunning) return;
    // Poll every 4 seconds while running
    const id = setInterval(poll, 4000);
    return () => clearInterval(id);
  }, [isRunning, poll]);

  return (
    <AgentsLayout
      repoId={repoId}
      data={data}
      signals={signals}
      signalHint={signalHint}
      signalHintHref={signalHintHref}
    />
  );
}
