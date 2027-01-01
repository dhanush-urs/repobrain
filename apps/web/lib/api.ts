import { API_BASE_URL } from "@/lib/config";
import {
  normalizeRepository,
  normalizeRepositories,
  normalizeRefreshJob,
  normalizeAskRepoResponse,
  normalizeSearchResponse,
  normalizeFileListResponse,
  normalizeHotspotResponse,
  normalizePRImpactResponse,
  normalizeFileDetailResponse,
} from "./normalizers";
import type {
  AskRepoResponse,
  FileDetailResponse,
  FileListResponse,
  HotspotListResponse,
  OnboardingDocumentResponse,
  PRImpactResponse,
  RefreshJob,
  RefreshJobListResponse,
  Repository,
  SemanticSearchResponse,
} from "@/lib/types";

/**
 * Internal helper to enforce a timeout on any promise
 */
async function withTimeout<T>(
  promise: Promise<T>,
  timeoutMs: number,
  errorMessage: string
): Promise<T> {
  let timeoutId: any;
  const timeoutPromise = new Promise<T>((_, reject) => {
    timeoutId = setTimeout(() => {
      reject(new Error(errorMessage));
    }, timeoutMs);
  });
  return Promise.race([promise, timeoutPromise]).finally(() => {
    clearTimeout(timeoutId);
  });
}

function deepFreeze<T>(obj: T): T {
  if (obj && typeof obj === "object") {
    Object.freeze(obj);
    Object.getOwnPropertyNames(obj).forEach((prop) => {
      const val = (obj as any)[prop];
      if (
        val !== null &&
        (typeof val === "object" || typeof val === "function") &&
        !Object.isFrozen(val)
      ) {
        deepFreeze(val);
      }
    });
  }
  return obj;
}

async function handleResponse<T>(
  response: Response,
  fallback: T,
  timeoutMs: number = 8000
): Promise<T> {
  if (!response.ok) {
    let errorMessage = `API Error ${response.status}`;
    try {
      // Try to get error detail with a short timeout
      const errorData = await withTimeout(
        response.json(),
        2000,
        "Error parsing timeout"
      );
      if (errorData && errorData.detail) {
        errorMessage =
          typeof errorData.detail === "string"
            ? errorData.detail
            : JSON.stringify(errorData.detail);
      }
    } catch (e) {
      // Not JSON or timed out
    }
    console.error(`[API] ${response.url} failed: ${errorMessage}`);
    throw new Error(errorMessage);
  }

  try {
    // Parse body with a timeout to prevent hanging on stalled streams
    const data = await withTimeout(
      response.json(),
      timeoutMs,
      `JSON parsing timed out for ${response.url}`
    );
    return deepFreeze(data);
  } catch (err) {
    console.error(
      `[API] Failed to parse JSON from ${response.url}:`,
      (err as any).message
    );
    if (fallback && typeof fallback === "object" && "answer" in fallback) {
      return {
        ...fallback,
        answer: `Debug Parse Error: ${(err as any).message}`,
      } as any;
    }
    return fallback;
  }
}

async function safeFetch<T>(
  endpoint: string,
  options: RequestInit = {},
  fallback: T,
  timeoutMs: number = 10000
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const url = `${API_BASE_URL}${endpoint}`;
    const res = await fetch(url, {
      ...options,
      signal: controller.signal,
    });

    // We pass half of the remaining timeout or at least 5s to handleResponse
    return await handleResponse(res, fallback, Math.max(5000, timeoutMs / 2));
  } catch (err) {
    const isAbort =
      (err as any).name === "AbortError" ||
      (err as any).message?.includes("timeout");
    console.error(
      `[API] ${isAbort ? "Timeout" : "Network error"} on ${endpoint}:`,
      (err as any).message
    );
    return fallback;
  } finally {
    clearTimeout(timer);
  }
}

export async function getRepositories(): Promise<Repository[]> {
  const data = await safeFetch("/repos", { cache: "no-store" }, []);
  return normalizeRepositories(data);
}

export async function getJobs(
  repoId: string,
  limit = 1
): Promise<{ items: any[]; total: number }> {
  return safeFetch(
    `/jobs?repo_id=${repoId}&limit=${limit}`,
    { cache: "no-store" },
    { items: [], total: 0 }
  );
}

export async function getRepository(
  repoId: string
): Promise<Repository | null> {
  const data = await safeFetch(`/repos/${repoId}`, { cache: "no-store" }, null);
  return data ? normalizeRepository(data) : null;
}

export async function getOverviewInsights(
  repoId: string
): Promise<import("@/lib/types").OverviewInsights | null> {
  return safeFetch(
    `/repos/${repoId}/overview-insights`,
    { cache: "no-store" },
    null,
    8000
  );
}

export async function createRepository(payload: {
  repo_url: string;
  branch?: string;
}): Promise<Repository> {
  const url = `${API_BASE_URL}/repos`;
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    // Fast-path for duplicate repository (409)
    if (res.status === 409) {
      try {
        const errorData = await res.json();
        const repoId = errorData?.detail?.repository_id;
        if (repoId) {
          throw new Error(`REPO_EXISTS:${repoId}`);
        }
      } catch (e) {
        if (e instanceof Error && e.message.startsWith("REPO_EXISTS:")) throw e;
      }
    }

    let errorMessage = `API Error ${res.status}`;
    try {
      const errorData = await res.json();
      if (errorData && errorData.detail) {
        if (
          typeof errorData.detail === "object" &&
          errorData.detail.error_type === "schema_mismatch"
        ) {
          throw new Error("SCHEMA_MISMATCH: " + errorData.detail.message);
        }
        errorMessage =
          typeof errorData.detail === "string"
            ? errorData.detail
            : JSON.stringify(errorData.detail);
      }
    } catch (e) {
      if (e instanceof Error && e.message.startsWith("SCHEMA_MISMATCH"))
        throw e;
    }
    throw new Error(errorMessage);
  }

  const data = await res.json();
  return normalizeRepository(data);
}

export async function deleteRepository(
  repoId: string
): Promise<{ deleted: boolean; repository_id: string }> {
  const res = await fetch(
    `${API_BASE_URL}/repos/${encodeURIComponent(repoId)}`,
    {
      method: "DELETE",
      cache: "no-store",
    }
  );
  if (!res.ok) {
    let msg = `Delete failed (HTTP ${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail && typeof data.detail === "string") msg = data.detail;
    } catch {}
    throw new Error(msg);
  }
  return await res.json();
}

export async function triggerParse(
  repoId: string
): Promise<{ message: string }> {
  return safeFetch(
    `/repos/${repoId}/parse`,
    { method: "POST", cache: "no-store" },
    { message: "Failed to trigger parse" }
  );
}

export async function triggerEmbed(repoId: string): Promise<{
  message: string;
  repository_id: string;
  job_id: string;
  task_id: string;
}> {
  return safeFetch(
    `/repos/${repoId}/embed`,
    { method: "POST", cache: "no-store" },
    {
      message: "Failed to trigger embedding",
      repository_id: repoId,
      job_id: "",
      task_id: "",
    }
  );
}

export async function getRepositoryFiles(
  repoId: string,
  limit = 100000
): Promise<FileListResponse> {
  const data = await safeFetch(
    `/repos/${repoId}/files?limit=${limit}`,
    { cache: "no-store" },
    { repository_id: repoId, status: "unknown", items: [], total: 0 }
  );
  return normalizeFileListResponse(data);
}

export async function getRepositoryFileDetail(
  repoId: string,
  fileId: string
): Promise<FileDetailResponse | null> {
  const data = await safeFetch(
    `/repos/${repoId}/files/${fileId}`,
    { cache: "no-store" },
    null
  );
  return data ? normalizeFileDetailResponse(data) : null;
}

export async function semanticSearch(
  repoId: string,
  payload: { query: string; top_k?: number }
): Promise<SemanticSearchResponse> {
  const data = await safeFetch(
    `/repos/${repoId}/search`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      body: JSON.stringify(payload),
    },
    { query: payload.query, results: [] },
    60000 // 60s timeout for vector search
  );
  return normalizeSearchResponse(data);
}

export async function askRepo(
  repoId: string,
  payload: { question: string; top_k?: number }
): Promise<AskRepoResponse> {
  const timeoutMs = 120000; // 120s — local LLM inference (especially Gemma 12B) can be slow
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const url = `${API_BASE_URL}/repos/${repoId}/ask-v2`;
    console.log(`[API Debug] Fetching ${url} ...`);
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      body: JSON.stringify({
        question: payload.question,
        top_k: payload.top_k ?? 8,
        use_graph: true,
      }),
      signal: controller.signal,
    });
    console.log(
      `[API Debug] Fetch resolved with status: ${res.status}, ok: ${res.ok}`
    );

    if (!res.ok) {
      // Surface structured HTTP errors instead of swallowing them
      let detail = `HTTP ${res.status}`;
      try {
        const errBody = await res.json();
        detail = errBody?.detail ?? detail;
      } catch {}

      let userMessage: string;
      if (res.status === 401 || res.status === 403) {
        userMessage =
          "Authentication error: the LLM API key is invalid or unauthorized. Please check the NVIDIA_API_KEY in .env.";
      } else if (res.status === 429) {
        userMessage =
          "Rate limit reached: the LLM provider quota is exhausted. Please wait and retry.";
      } else if (res.status === 404) {
        userMessage =
          "Repository or model not found. Verify the repository is indexed and the LLM model name is correct.";
      } else if (res.status >= 500) {
        userMessage = `LLM provider server error (${res.status}). The provider may be experiencing downtime.`;
      } else {
        userMessage = `Request failed (${detail}). Please retry.`;
      }

      return normalizeAskRepoResponse({
        question: payload.question,
        answer: userMessage,
        citations: [],
        mode: "error",
        confidence: 0,
        notes: [detail],
      });
    }

    // For AI queries, we allow more time for JSON parsing as the response can be large
    return normalizeAskRepoResponse(
      await handleResponse(
        res,
        normalizeAskRepoResponse({
          question: payload.question,
          answer: "The answer could not be parsed. Please retry.",
          citations: [],
          mode: "error",
        }),
        30000
      )
    );
  } catch (err: any) {
    const isAbort =
      err?.name === "AbortError" ||
      err?.message?.includes("timeout") ||
      err?.message?.includes("abort");
    const isNetwork =
      err?.message?.includes("fetch") ||
      err?.message?.includes("network") ||
      err?.message?.includes("Failed to fetch") ||
      err?.message?.includes("Load failed");

    let userMessage: string;
    if (isAbort) {
      userMessage =
        "The request timed out (120s). The LLM provider may be busy or unreachable. Please retry.";
    } else if (isNetwork) {
      userMessage =
        "Network error: could not reach the backend. Please check your connection and ensure the API server is running.";
    } else {
      userMessage =
        "An unexpected error occurred while processing your question. Please retry.";
    }

    console.error(
      `[API] askRepo ${isAbort ? "timeout" : "error"} for repo ${repoId}:`,
      err?.message
    );
    return normalizeAskRepoResponse({
      question: payload.question,
      answer: userMessage,
      citations: [],
      mode: "error",
      notes: [err?.message ?? "unknown error"],
    });
  } finally {
    clearTimeout(timer);
  }
}

export async function getHotspots(
  repoId: string
): Promise<HotspotListResponse> {
  const data = await safeFetch(
    `/repos/${repoId}/hotspots?limit=20`,
    { cache: "no-store" },
    { hotspots: [], total: 0 },
    20000 // 20s — hotspot scoring is CPU-intensive on large repos
  );
  return normalizeHotspotResponse(data);
}

export async function getOnboarding(
  repoId: string
): Promise<OnboardingDocumentResponse | null> {
  return safeFetch(`/repos/${repoId}/onboarding`, { cache: "no-store" }, null);
}

export async function generateOnboarding(repoId: string): Promise<{
  message: string;
  repository_id: string;
  document_id: string;
  generation_mode: string;
  llm_model?: string | null;
}> {
  return safeFetch(
    `/repos/${repoId}/onboarding/generate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      body: JSON.stringify({
        top_files: 10,
        include_hotspots: true,
        include_search_context: true,
      }),
    },
    {
      message: "Failed to generate onboarding",
      repository_id: repoId,
      document_id: "",
      generation_mode: "standard",
    }
  );
}

export async function analyzeImpact(
  repoId: string,
  payload: {
    diff?: string;
    changed_files?: string[];
    notes?: string;
    max_depth?: number;
  }
): Promise<PRImpactResponse> {
  const data = await safeFetch(
    `/repos/${repoId}/impact`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      body: JSON.stringify(payload),
    },
    {
      repository_id: repoId,
      changed_files: [],
      impacted_count: 0,
      risk_level: "unknown",
      total_impact_score: 0,
      summary: "Impact analysis unavailable.",
      mode: "error",
      impacted_files: [],
      reviewer_suggestions: [],
      notes: [],
    }
  );
  return normalizePRImpactResponse(data);
}

export async function getRepositoryRefreshJobs(
  repoId: string
): Promise<RefreshJobListResponse> {
  const data = await safeFetch(
    `/jobs?repo_id=${repoId}&limit=50`,
    { cache: "no-store" },
    { items: [] }
  );
  return {
    repository_id: repoId,
    total: Array.isArray(data?.items) ? data.items.length : 0,
    items: Array.isArray(data?.items)
      ? data.items.map(normalizeRefreshJob)
      : [],
  };
}

export async function getRefreshJob(jobId: string): Promise<RefreshJob | null> {
  const data = await safeFetch(`/jobs/${jobId}`, { cache: "no-store" }, null);
  return data ? normalizeRefreshJob(data) : null;
}

export async function getRepoGraph(
  repoId: string,
  params?: {
    edge_types?: string;
    max_nodes?: number;
    min_degree?: number;
  }
): Promise<import("@/lib/types").RepoGraphData> {
  const qs = new URLSearchParams();
  if (params?.edge_types) qs.set("edge_types", params.edge_types);
  if (params?.max_nodes != null) qs.set("max_nodes", String(params.max_nodes));
  if (params?.min_degree != null)
    qs.set("min_degree", String(params.min_degree));
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return safeFetch(
    `/repos/${repoId}/graph/data${query}`,
    { cache: "no-store" },
    {
      nodes: [],
      edges: [],
      total_files: 0,
      total_resolved_edges: 0,
      edge_type_counts: {},
      truncated: false,
    }
  );
}

export async function getKnowledgeGraph(
  repoId: string,
  params?: {
    view?: "clusters" | "files" | "hotspots" | "impact";
    changed?: string;
    max_nodes?: number;
    edge_types?: string;
    graph_type?: "all" | "compile" | "runtime";
  }
): Promise<import("@/lib/types").KnowledgeGraphData> {
  const qs = new URLSearchParams();
  if (params?.view) qs.set("view", params.view);
  if (params?.changed) qs.set("changed", params.changed);
  if (params?.max_nodes != null) qs.set("max_nodes", String(params.max_nodes));
  if (params?.edge_types) qs.set("edge_types", params.edge_types);
  if (params?.graph_type) qs.set("graph_type", params.graph_type);
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return safeFetch(
    `/repos/${repoId}/graph${query}`,
    { cache: "no-store" },
    {
      view: params?.view || "clusters",
      repo_id: repoId,
      nodes: [],
      edges: [],
      legend: {},
      total_files: 0,
      total_resolved_edges: 0,
      truncated: false,
    } as import("@/lib/types").KnowledgeGraphData,
    20000 // 20s — graph queries can be slow on large repos
  );
}

export async function getExecutionFlow(
  repoId: string,
  params: {
    mode: "route" | "file" | "function" | "impact" | "primary";
    query?: string;
    changed?: string;
    depth?: number;
  }
): Promise<import("@/lib/types").FlowData> {
  const qs = new URLSearchParams();
  qs.set("mode", params.mode);
  if (params.query) qs.set("query", params.query);
  if (params.changed) qs.set("changed", params.changed);
  if (params.depth != null) qs.set("depth", String(params.depth));
  return safeFetch(
    `/repos/${repoId}/flows?${qs.toString()}`,
    { cache: "no-store" },
    {
      mode: params.mode,
      query: params.query || params.changed || "",
      repo_id: repoId,
      summary: {
        entrypoint: "",
        estimated_confidence: 0,
        path_count: 0,
        notes: [],
      },
      paths: [],
    } as import("@/lib/types").FlowData,
    20000 // 20s — flow topology load can be slow on large repos
  );
}

export type FileIntelligenceRecord = {
  file_id: string;
  path: string;
  name: string;
  language: string | null;
  file_kind: string;
  line_count: number;
  role: string;
  role_confidence: number;
  importance_score: number;
  inbound_edge_count: number;
  outbound_edge_count: number;
  semantic_edge_count: number;
  symbol_count: number;
  is_entrypoint: boolean;
  is_frontend: boolean;
  is_generated: boolean;
  is_vendor: boolean;
  is_test: boolean;
};

export type FileIntelligenceResponse = {
  repository_id: string;
  files: FileIntelligenceRecord[];
  total: number;
  error?: string;
};

export async function getFileIntelligence(
  repoId: string,
  limit = 200
): Promise<FileIntelligenceResponse> {
  return safeFetch(
    `/repos/${repoId}/intelligence?limit=${limit}`,
    { cache: "no-store" },
    { repository_id: repoId, files: [], total: 0 },
    15000
  );
}

// ---------------------------------------------------------------------------
// Guided Demo
// ---------------------------------------------------------------------------

export type GuidedDemoSummary = {
  title: string;
  what_it_does: string;
  architecture_style: string;
  primary_language: string;
  detected_languages: string[];
  project_type: string;
  archetype: string;
  archetype_confidence: string;
  archetype_evidence: string[];
};

export type GuidedDemoModule = {
  name: string;
  directory: string;
  description: string;
  file_count: number;
  key_paths: string[];
};

export type GuidedDemoWorkflow = {
  name: string;
  description: string;
  related_paths: string[];
  confidence: number;
  flow_link: string | null;
};

export type GuidedDemoHotspot = {
  path: string;
  reason: string;
  risk_score: number;
  risk_level: string;
  symbol_count: number;
  inbound_dependencies: number;
};

export type GuidedDemoStartingPoint = {
  path: string;
  reason: string;
  priority: number;
};

export type GuidedDemoVivaQuestion = {
  question: string;
  short_answer: string;
  long_answer: string;
};

export type GuidedDemoResult = {
  repo_id: string;
  generated_at: string;
  generation_mode: string;
  llm_model: string | null;
  summary: GuidedDemoSummary;
  modules: GuidedDemoModule[];
  workflows: GuidedDemoWorkflow[];
  hotspots: GuidedDemoHotspot[];
  starting_points: GuidedDemoStartingPoint[];
  viva_questions: GuidedDemoVivaQuestion[];
  links: {
    graph: string;
    flows: string;
    hotspots: string;
    impact: string;
    chat: string;
  };
  notes: string[];
};

export async function getGuidedDemo(
  repoId: string
): Promise<GuidedDemoResult | null> {
  try {
    const url = `${API_BASE_URL}/repos/${repoId}/guided-demo`;
    const res = await fetch(url, { cache: "no-store" });
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  } catch (err) {
    console.warn("[API] getGuidedDemo error:", (err as any).message);
    return null;
  }
}

export async function generateGuidedDemo(
  repoId: string
): Promise<GuidedDemoResult> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 60000); // 60s for generation
  try {
    const url = `${API_BASE_URL}/repos/${repoId}/guided-demo/generate`;
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      signal: controller.signal,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err?.detail || `HTTP ${res.status}`);
    }
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

// ---------------------------------------------------------------------------
// Multi-Agent Repo Intelligence
// ---------------------------------------------------------------------------

export type AgentRunResponse = {
  repo_id: string;
  run_id?: string;
  status:
    | "running"
    | "idle"
    | "completed"
    | "partial"
    | "failed"
    | "cancelled"
    | "timed_out";
  objective?: string | null;
  anchors?: string[];
  message?: string;
};

export type AgentRunPayload = {
  objective?: string;
  anchors?: string[];
  force?: boolean;
  include_llm?: boolean;
};

export async function runAgents(
  repoId: string,
  payload?: AgentRunPayload
): Promise<AgentRunResponse> {
  return safeFetch(
    `/repos/${repoId}/agents/run`,
    {
      method: "POST",
      headers: payload ? { "Content-Type": "application/json" } : undefined,
      body: payload ? JSON.stringify(payload) : undefined,
      cache: "no-store",
    },
    {
      repo_id: repoId,
      status: "failed" as const,
      message: "Failed to start analysis",
    },
    15000
  );
}

export async function cancelAgents(repoId: string): Promise<AgentRunResponse> {
  return safeFetch(
    `/repos/${repoId}/agents/cancel`,
    { method: "POST", cache: "no-store" },
    {
      repo_id: repoId,
      status: "failed" as const,
      message: "Failed to cancel analysis",
    },
    10000
  );
}

export async function retryAgents(
  repoId: string,
  payload?: AgentRunPayload
): Promise<AgentRunResponse> {
  return safeFetch(
    `/repos/${repoId}/agents/retry`,
    {
      method: "POST",
      headers: payload ? { "Content-Type": "application/json" } : undefined,
      body: payload ? JSON.stringify(payload) : undefined,
      cache: "no-store",
    },
    {
      repo_id: repoId,
      status: "failed" as const,
      message: "Failed to retry analysis",
    },
    15000
  );
}

export async function getAgents(
  repoId: string
): Promise<import("@/lib/types").AgentAnalysisResult> {
  return safeFetch(
    `/repos/${repoId}/agents`,
    { cache: "no-store" },
    {
      repo_id: repoId,
      status: "idle" as const,
      agents: {
        architecture: {} as import("@/lib/types").ArchitectureAgentResult,
        flow: {} as import("@/lib/types").FlowAgentResult,
        risk: {} as import("@/lib/types").RiskAgentResult,
        test: {} as import("@/lib/types").TestAgentResult,
      },
      coordinator: {
        summary: "",
        insights: [],
        recommendations: [],
        health_score: null,
        health_label: null,
      },
      generated_at: null,
    },
    30000
  );
}

// ---------------------------------------------------------------------------
// Self-Healing System
// ---------------------------------------------------------------------------

export type SystemHealthReport = {
  repo_id: string;
  health_score: number;
  health_label: "good" | "fair" | "degraded";
  health_color: "green" | "yellow" | "red";
  status: string;
  issues: string[];
  signals: {
    indexing_status?: string;
    failure_type?: string | null;
    retry_count?: number;
    file_count?: number;
    chunk_count?: number;
    edge_count?: number;
    graph_density?: number;
    flow_confidence?: number;
    flow_basis?: string;
    test_count?: number;
    test_ratio?: number;
    truthful_status?: string;
  };
  jarvis_message: string;
  computed_at: string;
  available_actions?: string[];
  can_self_heal?: boolean;
  // self-heal response extras
  recovery_triggered?: boolean;
  actions_triggered?: string[];
  message?: string;
};

export async function getSystemHealth(
  repoId: string
): Promise<SystemHealthReport | null> {
  return safeFetch(
    `/repos/${repoId}/system-health`,
    { cache: "no-store" },
    null,
    8000
  );
}

export type ParsersHealthResponse = {
  status: string;
  parsers?: Array<{ language: string; status: string }>;
  count?: number;
  message?: string;
};

export async function getParsersHealth(): Promise<ParsersHealthResponse> {
  return safeFetch(
    `/health/parsers`,
    { cache: "no-store" },
    { status: "error", message: "Failed to fetch parsers health" },
    8000
  );
}

export async function triggerSelfHeal(
  repoId: string
): Promise<SystemHealthReport | null> {
  return safeFetch(
    `/repos/${repoId}/self-heal`,
    { method: "POST", cache: "no-store" },
    null,
    15000
  );
}

// ---------------------------------------------------------------------------
// Explainability + Limitations
// ---------------------------------------------------------------------------

export type ScoreFactor = {
  name: string;
  impact: number;
  reason: string;
};

export type ScoreBreakdown = {
  repo_id: string;
  score: number;
  health_label: string;
  factors: ScoreFactor[];
  reasoning: string;
  issues: string[];
  recovery_actions: Array<{
    action: string;
    recovery_reason: string;
    priority: number;
  }>;
  computed_at: string;
};

export type SystemLimitations = {
  repo_id: string;
  health_score: number;
  capabilities: string[];
  limitations: string[];
  analysis_basis: {
    flow_type: string;
    graph_coverage: string;
    embedding_coverage: string;
    test_coverage: string;
  };
  disclaimer: string;
  computed_at: string;
};

export type DebateChallenge = {
  challenger: string;
  challenged: string;
  claim: string;
  severity: "low" | "medium" | "high";
};

export type ConfidenceEvolution = {
  has_previous: boolean;
  previous_score?: number;
  current_score?: number;
  delta?: number;
  trend?: "improved" | "declined" | "stable";
  message: string;
  previous_run_at?: string;
};

export async function getScoreBreakdown(
  repoId: string
): Promise<ScoreBreakdown | null> {
  return safeFetch(
    `/repos/${repoId}/score-breakdown`,
    { cache: "no-store" },
    null,
    8000
  );
}

export async function getSystemLimitations(
  repoId: string
): Promise<SystemLimitations | null> {
  return safeFetch(
    `/repos/${repoId}/limitations`,
    { cache: "no-store" },
    null,
    8000
  );
}

// ---------------------------------------------------------------------------
// Predictive Intelligence
// ---------------------------------------------------------------------------

export type SimulationFactor = {
  name: string;
  impact: number;
  old_deduction: number;
  new_deduction: number;
  reason: string;
};

export type SimulationResult = {
  repo_id: string;
  current_score: number;
  projected_score: number;
  delta: number;
  changes_applied: string[];
  factors: SimulationFactor[];
  projection_message: string;
  current_signals: Record<string, number>;
  projected_signals: Record<string, number>;
  computed_at: string;
};

export type ActionPriority = {
  action: string;
  label: string;
  description: string;
  score_gain: number;
  projected_score: number;
  effort: "low" | "medium" | "high";
  rationale: string;
};

export type ActionPriorityResult = {
  repo_id: string;
  current_score: number;
  actions: ActionPriority[];
  top_recommendation: string;
  computed_at: string;
};

export type RiskForecastResult = {
  repo_id: string;
  changed_files: string[];
  resolved_changed_files: string[];
  unresolved_files: string[];
  affected_files: Array<{
    file_id: string;
    path: string;
    name: string;
    dependency_depth: number;
    risk_score: number;
    risk_level: string;
  }>;
  affected_count: number;
  downstream_dependencies: number;
  flow_paths_affected: number;
  risk_increase: number;
  forecast_message: string;
  computed_at: string;
};

export type ConfidenceStability = {
  repo_id: string;
  score_history: Array<{ score: number; generated_at: string | null }>;
  mean_score: number;
  variance: number;
  std_dev: number;
  min_score: number;
  max_score: number;
  range: number;
  stability_label: "stable" | "variable" | "unstable";
  stability_message: string;
  computed_at: string;
};

export async function simulateChanges(
  repoId: string,
  changes: Array<{ type: string; value?: number }>
): Promise<SimulationResult | null> {
  return safeFetch(
    `/repos/${repoId}/simulate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      body: JSON.stringify({ hypothetical_changes: changes }),
    },
    null,
    10000
  );
}

export async function getActionPriority(
  repoId: string
): Promise<ActionPriorityResult | null> {
  return safeFetch(
    `/repos/${repoId}/action-priority`,
    { cache: "no-store" },
    null,
    8000
  );
}

export async function getRiskForecast(
  repoId: string,
  changedFiles: string[]
): Promise<RiskForecastResult | null> {
  return safeFetch(
    `/repos/${repoId}/risk-forecast`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      body: JSON.stringify({ changed_files: changedFiles }),
    },
    null,
    10000
  );
}

export async function getConfidenceStability(
  repoId: string
): Promise<ConfidenceStability | null> {
  return safeFetch(
    `/repos/${repoId}/confidence-stability`,
    { cache: "no-store" },
    null,
    8000
  );
}

// ---------------------------------------------------------------------------
// Blueprint Generator
// ---------------------------------------------------------------------------

export type BlueprintProjectOverview = {
  project_type: string;
  architecture_style: string;
  primary_language: string;
  description: string;
  repository_url: string;
  detection_confidence: string;
};

export type BlueprintTechStack = {
  frontend?: string[];
  backend?: string[];
  database?: string[];
  ai?: string[];
  infrastructure?: string[];
};

export type BlueprintArchitectureOverview = {
  style: string;
  explanation: string;
  layers: Array<{ name: string; responsibility: string; file_count: number }>;
};

export type BlueprintModule = {
  name: string;
  purpose: string;
  directory: string;
  file_count: number;
  key_files: string[];
  languages: string[];
  has_tests: boolean;
};

export type BlueprintWorkflow = {
  name: string;
  trigger: string;
  steps: string[];
  output: string;
};

export type BlueprintSystemComponents = {
  services: Array<{ name: string; purpose: string }>;
  apis: Array<{ name: string; path: string }>;
  databases: Array<{ name: string; type: string }>;
  storage: Array<{ name: string; path: string }>;
  background_jobs: Array<{ name: string; path: string }>;
};

export type BlueprintOnboardingGuide = {
  recommended_reading_order: string[];
  recommended_modules: string[];
  high_attention_files: string[];
  notes: string;
};

export type BlueprintBuildStep = {
  step: number;
  title: string;
  description: string;
};

export type BlueprintResult = {
  repo_id: string;
  generated_at: string;
  generation_mode: string;
  llm_model: string | null;
  project_overview: BlueprintProjectOverview;
  technology_stack: BlueprintTechStack;
  architecture_overview: BlueprintArchitectureOverview;
  major_modules: BlueprintModule[];
  core_workflows: BlueprintWorkflow[];
  system_components: BlueprintSystemComponents;
  onboarding_guide: BlueprintOnboardingGuide;
  build_plan: BlueprintBuildStep[];
  coding_prompt: string;
  // New v2 sections
  api_specification?: any[];
  data_models?: any[];
  configuration_map?: any[];
  dependency_graph?: any;
  function_call_graph?: any[];
  database_schema?: any;
  frontend_backend_map?: any[];
  architecture_diagrams?: any;
  rebuild_prompts?: any;
  confidence_report?: any;
  repository_risks?: any[];
  gap_analysis?: any[];
  metadata: {
    total_files: number;
    total_edges: number;
    test_ratio: number;
    languages: string[];
    architecture_style: string;
    project_type: string;
    apis_detected?: number;
    models_detected?: number;
    tables_detected?: number;
    env_vars_detected?: number;
    risks_detected?: number;
    gaps_detected?: number;
    content_coverage_pct?: number;
    overall_confidence?: number;
  };
};

export async function getBlueprint(
  repoId: string
): Promise<BlueprintResult | null> {
  try {
    const url = `${API_BASE_URL}/repos/${repoId}/blueprint?allow_empty=true`;
    const res = await fetch(url, { cache: "no-store" });
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();
    if (payload && typeof payload === "object" && "blueprint" in payload) {
      return payload.blueprint ?? null;
    }
    return payload;
  } catch (err) {
    console.warn("[API] getBlueprint error:", (err as any).message);
    return null;
  }
}

export async function generateBlueprint(
  repoId: string
): Promise<BlueprintResult> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 600000); // 600s for generation
  try {
    const url = `${API_BASE_URL}/repos/${repoId}/blueprint/generate`;
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      signal: controller.signal,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err?.detail || `HTTP ${res.status}`);
    }
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}
