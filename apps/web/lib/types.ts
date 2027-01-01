export type Repository = {
  id: string;
  repo_url: string;
  name?: string;
  owner?: string;
  default_branch: string;
  status: string;
  /** Human-readable pipeline stage label, e.g. "Cloning repository" */
  current_stage?: string | null;
  /** File count persisted after ingest stage completes */
  total_files?: number;
  primary_language?: string | null;
  framework?: string | null;
  languages_used?: string[];
  created_at?: string;
  failure_type?: string | null;
  last_error?: string | null;
  failure_reason?: string | null;
  failure_stage?: string | null;
  traceback_summary?: string | null;
  parser_language?: string | null;
  file_count_processed?: number | null;
  memory_peak_mb?: number | null;
  indexing_duration_sec?: number | null;
  retry_count?: number;
  indexing_mode?: string | null;
};

export type OverviewInsights = {
  totalFiles: number;
  totalRepositoryFiles?: number;
  analyzedSourceFiles?: number;
  excludedFiles?: number;
  failedFiles?: number;
  excludedFilesDetails?: Array<{ path: string; reason: string }>;
  primaryFramework?: string | null;
  architectureMode?: string | null;
  analysisConfidence?: "HIGH" | "MEDIUM" | "LOW" | null;
  languages: Array<{ name: string; count: number; scaledCount?: number }>;
  stack: Record<
    string,
    Array<{
      name: string;
      confidence: number;
      confidence_pct?: number;
      evidence: string[];
    }>
  >;
  analysisState?: string;
  analysisComplete?: boolean;
  analysisCompletedAt?: string | null;
  repoMode?: string | null;
  intelligenceCompleteness?: string | null;
  framework_state?: any;
  // NEW: Repository classification
  repoType?: string | null;
  repoTypeConfidence?: number | null;
  domainModules?: Array<{
    name: string;
    confidence: number;
    signal_strength: number;
  }>;
  architecturePattern?: string | null;
  architecturePatternConfidence?: number | null;
  architectureEvidence?: string[];
  circularDeps?: Array<{ cycle: string; length: number }>;
  godModules?: Array<{
    file: string;
    inbound_deps: number;
    line_count: number;
    reason: string;
  }>;
  summary?: string | null;
  purpose?: string | null;
  dependencies?: {
    direct?: string[];
    optional?: string[];
    dev?: string[];
    testing_frameworks?: string[];
  } | null;
};

export type FileRecord = {
  id: string;
  path: string;
  language?: string | null;
  file_kind: string;
  line_count?: number | null;
  parse_status?: string;
};

export type FileListResponse = {
  repository_id?: string;
  status?: string | null;
  total: number;
  items: FileRecord[];
};

export type FileDetailResponse = {
  id: string;
  repository_id: string;
  path: string;
  language?: string | null;
  file_kind: string;
  line_count?: number | null;
  parse_status?: string | null;
  is_generated?: boolean;
  is_vendor?: boolean;
  content?: string | null;
  raw_url?: string | null;
  is_binary?: boolean;
};

export type SearchResultItem = {
  chunk_id: string;
  file_id?: string | null;
  file_path?: string | null;
  score: number;
  chunk_type: string;
  start_line?: number | null;
  end_line?: number | null;
  matched_lines?: number[];
  snippet: string;
  match_type?: string | null;
};

export type SemanticSearchResponse = {
  repository_id: string;
  query: string;
  total: number;
  items: SearchResultItem[];
};

export type RenameAnalysis = {
  symbol_name: string;
  new_name: string;
  declaration_line: number | string;
  same_file_references: Array<{ line_no: number; line_text: string }>;
  declaration_only_rename_breaks: boolean;
  full_rename_safe: boolean;
  language: string;
  error_if_partial: string;
};

export type AskRepoResponse = {
  question: string;
  answer: string;
  claims?: Array<{
    text: string;
    verified: boolean;
    confidence: number;
    evidence: Array<{ file: string }>;
  }>;
  citations: Array<{
    file_id?: string | null;
    file_path?: string | null;
    file?: string | null;
    path?: string | null;
    start_line?: number | null;
    end_line?: number | null;
    matched_lines?: number[];
    chunk_id?: string;
    match_type?: string | null;
    snippet?: string | null;
    score?: number | null;
  }>;

  mode: string;
  llm_model?: string | null;
  confidence?: string | number | null;
  confidence_label?: string | null;
  query_type?: string | null;
  resolved_file?: string | null;
  resolved_line_number?: number | null;
  matched_line?: string | null;
  enclosing_scope?: string | null;
  line_type?: string | null;
  rename_analysis?: RenameAnalysis | null;
  answer_mode?: string | null;
  notes?: string[] | null;
  snippet_found?: boolean | null;
  // Graph+RAG pipeline fields
  sources?: Array<{ path: string; score: number }>;
  evidence?: Array<any>;
  brain_used?: boolean;
  brain_context_types?: string[];
  debug?: any;
  /** Distinguishes real LLM generation from deterministic fallback.
   * "llm" = Gemma / Gemini / NVIDIA actually generated the text.
   * "deterministic_fallback" = LLM unavailable, showing structured data. */
  generation_source?: "llm" | "deterministic_fallback" | "not_found" | null;
  /** The configured LLM provider (e.g. "ollama", "gemini", "nvidia") */
  provider?: string | null;
  symbol_definitions?: Array<{
    name: string;
    qualified_name: string;
    symbol_type: string;
    file_path: string;
    start_line: number;
    end_line: number;
    is_overload?: boolean;
    is_copy?: boolean;
    is_inherited?: boolean;
    inherited_via?: string | null;
    href?: string | null;
  }>;
  ambiguous_symbol?: boolean;
  endpoint_inventory?: {
    routes?: Array<any>;
    backend_routes?: Array<any>;
    frontend_proxy_routes?: Array<any>;
    frontend_api_routes?: Array<any>;
    logical_operations?: Array<any>;
    counts?: {
      total_declarations: number;
      backend_routes: number;
      frontend_proxy_routes: number;
      frontend_api_routes: number;
      distinct_logical_operations: number;
    };
  } | null;
  // New: answer confidence and evidence breakdown
  answer_confidence?: "high" | "medium" | "low" | null;
  evidence_breakdown?: {
    exact_edges_used: number;
    inferred_edges_used: number;
    symbol_hits_used: number;
    semantic_hits_used: number;
    total_chunks: number;
  } | null;
  // New: structured answer for analyst console UI
  structured_answer?: {
    summary?: string;
    sections?: Array<{
      key: string;
      title: string;
      kind:
        | "summary"
        | "stack"
        | "architecture"
        | "capabilities"
        | "flow"
        | "files"
        | "risks"
        | "notes"
        | "symbol"
        | "usage"
        | "impact"
        | "evidence";
      content: string;
      priority: number;
      collapsible?: boolean;
      default_open?: boolean;
    }>;
    key_files?: Array<{
      path: string;
      reason?: string;
      role?: string | null;
    }>;
    evidence_preview?: Array<{
      file_path: string;
      line_start?: number | null;
      line_end?: number | null;
      label?: string;
      snippet?: string;
      match_type?: string | null;
    }>;
    answer_mode?:
      | "high_level"
      | "flow"
      | "symbol"
      | "impact"
      | "code"
      | "fallback";
  } | null;
};

export type HotspotItem = {
  file_id: string;
  path: string;
  language?: string | null;
  file_kind: string;
  risk_score: number;
  complexity_score: number;
  dependency_score: number;
  change_proneness_score: number;
  test_proximity_score: number;
  symbol_count: number;
  inbound_dependencies: number;
  outbound_dependencies: number;
  risk_level: string;
};

export type HotspotListResponse = {
  repository_id: string;
  total: number;
  items: HotspotItem[];
};

export type OnboardingDocumentResponse = {
  id: string;
  repository_id: string;
  version: number;
  title: string;
  content_markdown: string;
  generation_mode: string;
  llm_model?: string | null;
  created_at: string;
};

export type PRImpactResponse = {
  repository_id: string;
  changed_files: string[];
  changed_symbols: string[];
  impacted_count: number;
  risk_level: string;
  total_impact_score: number;
  summary: string;
  mode: string;
  impacted_files: Array<{
    file_id: string;
    path: string;
    language?: string | null;
    depth: number;
    inbound_dependencies: number;
    outbound_dependencies: number;
    risk_score: number;
    impact_score: number;
    impact_level: string;
    reasons: string[];
    edge_types: string[];
    is_directly_changed: boolean;
    categories: string[];
    primary_category: string;
    symbol_hits: string[];
    why_now: string;
    reason_tag?: string;
    evidence_strength?: string;
  }>;
  reviewer_suggestions: Array<{
    reviewer_hint: string;
    reason: string;
    why_now: string;
  }>;
  flow_paths: Array<{
    summary: string;
    score: number;
    nodes: Array<{ path: string; type: string; label: string }>;
  }>;
  notes: string[];
  // New enriched sections
  input_extraction?: {
    changed_files: string[];
    changed_symbols: string[];
    added_lines: number;
    removed_lines: number;
    analysis_source: string;
  };
  blast_radius?: {
    direct_dependents_count: number;
    upstream_dependencies_count: number;
    total_blast_radius_count: number;
    impacted_modules: string[];
  };
  risk_assessment?: {
    overall_risk_level: string;
    overall_risk_score: number;
    risk_reasons: string[];
  };
  affected_flows?: Array<{
    flow_name: string;
    confidence: number;
    summary: string;
    path_nodes: string[];
    why_relevant: string;
  }>;
  review_priorities?: Array<{
    file_id?: string | null;
    path: string;
    reason: string;
    priority_score: number;
    primary_category: string;
  }>;
  possible_regressions?: Array<{
    description: string;
    affected_area: string;
    confidence: string;
  }>;
  evidence?: Array<{
    signal: string;
    file_path: string;
    detail: string;
  }>;
  executive_summary?: string;
  partial_failure?: boolean;
  partial_failure_reasons?: string[];
  impact_confidence?: string;
  evidence_breakdown?: {
    exact_edges_used: number;
    inferred_edges_used: number;
    flow_links_used: number;
    symbol_links_used: number;
    semantic_only_hits: number;
    total_impacted: number;
  };
  // New: change classification and score explanation
  change_types?: string[];
  is_trivial_change?: boolean;
  score_explanation?: string;
};

export type RefreshJob = {
  id: string;
  repository_id: string;
  job_type: string;
  trigger_source: string;
  event_type: string;
  branch?: string | null;
  status: string;
  changed_files: string[];
  summary?: string | null;
  error_message?: string | null;
  created_at: string;
  updated_at?: string | null;
};

export type RefreshJobListResponse = {
  repository_id: string;
  total: number;
  items: RefreshJob[];
};

// ---------------------------------------------------------------------------
// Graph types
// ---------------------------------------------------------------------------

export type GraphNode = {
  id: string;
  path: string;
  name: string;
  folder: string;
  language: string | null;
  file_kind: string;
  line_count: number;
  is_generated: boolean;
  is_vendor: boolean;
  is_test: boolean;
  degree: number;
  // layout — assigned client-side
  x?: number;
  y?: number;
};

export type GraphEdge = {
  id: string;
  source: string;
  target: string;
  edge_type: "import" | "from_import" | "call" | "require" | "export" | string;
  count: number;
};

export type RepoGraphData = {
  nodes: GraphNode[];
  edges: GraphEdge[];
  total_files: number;
  total_resolved_edges: number;
  edge_type_counts: Record<string, number>;
  truncated: boolean;
};

// ---------------------------------------------------------------------------
// Knowledge Graph (multi-mode)
// ---------------------------------------------------------------------------

export type KnowledgeGraphNode = {
  id: string;
  type: "cluster" | "file";
  label: string;
  path: string;
  name?: string;
  folder?: string;
  cluster_id: string | null;
  risk_score: number;
  size: number;
  degree: number;
  language: string | null;
  file_kind: string;
  line_count?: number;
  is_generated?: boolean;
  is_vendor?: boolean;
  is_test?: boolean;
  meta: {
    file_count: number;
    changed: boolean;
    impacted: boolean;
  };
};

export type KnowledgeGraphEdge = {
  id: string;
  source: string;
  target: string;
  type: string;
  edge_type: string;
  weight: number;
  count: number;
  meta: {
    is_inferred?: boolean;
    resolved_count?: number;
    inferred_count?: number;
    all_types?: string[];
    [key: string]: unknown;
  };
};

export type KnowledgeGraphData = {
  view: "clusters" | "files" | "hotspots" | "impact";
  repo_id: string;
  nodes: KnowledgeGraphNode[];
  edges: KnowledgeGraphEdge[];
  legend: Record<string, string>;
  edge_type_counts?: Record<string, number>;
  total_files: number;
  total_resolved_edges: number;
  total_inferred_edges?: number;
  truncated: boolean;
  graph_stats?: {
    node_count: number;
    edge_count: number;
    resolved_edge_count: number;
    inferred_edge_count: number;
    isolated_node_count?: number;
    disconnected_clusters?: number;
    density: number;
    sparse: boolean;
  };
};

// ---------------------------------------------------------------------------
// Execution Flow Map types
// ---------------------------------------------------------------------------

export type FlowNode = {
  id: string;
  file_id: string | null; // stable file identifier for deep-linking
  label: string;
  type: string; // route_handler | service | repository | model | utility | middleware | worker | external_client | module
  path: string;
  symbol: string | null;
  role: string;
  language: string | null;
  line_count: number;
  changed: boolean;
  impacted: boolean;
};

export type FlowEdge = {
  source: string;
  target: string;
  type: string; // calls | depends_on | impacts
};

export type FlowPath = {
  id: string;
  score: number;
  explanation: string;
  nodes: FlowNode[];
  edges: FlowEdge[];
};

export type FlowSummary = {
  entrypoint: string;
  estimated_confidence: number;
  path_count: number;
  notes: string[];
};

export type FlowData = {
  mode: "route" | "file" | "function" | "impact" | "primary";
  query: string;
  repo_id: string;
  summary: FlowSummary;
  paths: FlowPath[];
  // primary mode extras
  entrypoint_candidates?: Array<{
    path: string;
    name: string;
    confidence: number;
    role: string;
    language: string | null;
  }>;
  selected_entrypoint?: string;
};

// ---------------------------------------------------------------------------
// Multi-Agent Repo Intelligence Types
// ---------------------------------------------------------------------------

export type AgentStatus =
  | "idle"
  | "running"
  | "completed"
  | "failed"
  | "timeout"
  | "error"
  | "empty"
  | "partial";

export type ArchitectureAgentResult = {
  status?: AgentStatus;
  error?: string;
  repo_name?: string;
  total_files?: number;
  primary_language?: string;
  detected_frameworks?: string;
  languages?: Array<{
    language: string;
    file_count: number;
    percentage: number;
  }>;
  layers?: Array<{
    name: string;
    description: string;
    file_count: number;
    example_files: string[];
    risky_file_count?: number;
    risk_signal?: string;
  }>;
  modules?: Array<{
    name: string;
    path: string;
    layer: string;
    file_count: number;
    source_files: number;
    test_files: number;
    total_lines: number;
    primary_language?: string | null;
    outgoing_connections: number;
    in_critical_workflow?: boolean;
    has_risky_files?: boolean;
    collaboration_signals?: string[];
  }>;
  key_directories?: Array<{
    path: string;
    role: string;
    description: string;
    file_count: number;
  }>;
  critical_modules?: Array<{
    name: string;
    path: string;
    layer: string;
    file_count: number;
  }>;
  total_edges?: number;
  summary?: string;
  collaboration_status?: string;
  collaboration_notes?: string[];
  refinement_signals?: Record<string, number>;
  // Architecture quality score — derived from structural signals
  architecture_score?: number | null;
  architecture_label?: string | null;
  coupling_issues?: string[];
  coupling_score?: number | null;
};

export type FlowAgentResult = {
  status?: AgentStatus;
  error?: string;
  entrypoints?: Array<{
    path: string;
    name: string;
    confidence: number;
    role: string;
    language?: string | null;
    outgoing_edges: number;
    risk_score?: number;
    risk_level?: string;
  }>;
  workflows?: Array<{
    id: string;
    score: number;
    explanation: string;
    step_count: number;
    steps: Array<{
      file: string;
      path: string;
      role: string;
      type: string;
      risk_score?: number;
      risk_level?: string;
      is_untested?: boolean;
      collaboration_signals?: string[];
    }>;
    edge_types: Record<string, number>;
    confidence: number;
    confidence_basis: string;
    workflow_risk_score?: number;
    risky_step_count?: number;
    has_untested_steps?: boolean;
    risk_label?: string;
    collaboration_signals?: string[];
  }>;
  role_distribution?: Record<string, number>;
  total_source_files?: number;
  files_with_edges?: number;
  connectivity_ratio?: number;
  confidence?: number;
  confidence_basis?: string;
  notes?: string[];
  summary?: string;
  collaboration_status?: string;
  collaboration_notes?: string[];
  refinement_signals?: Record<string, number>;
};

export type RiskAgentResult = {
  status?: AgentStatus;
  error?: string;
  total_analyzed?: number;
  overall_risk?: "high" | "medium" | "low";
  risk_distribution?: { high: number; medium: number; low: number };
  top_risks?: Array<{
    file_id: string;
    path: string;
    name: string;
    language?: string | null;
    risk_score: number;
    risk_level: string;
    complexity_score: number;
    dependency_score: number;
    inbound_dependencies: number;
    outbound_dependencies: number;
    symbol_count: number;
    reasons: string[];
    appears_in_workflows?: string[];
    is_on_critical_path?: boolean;
    is_untested?: boolean;
    compound_risk?: boolean;
    impact_explanation?: string;
    collaboration_signals?: string[];
  }>;
  compound_risks?: Array<{ name: string; path: string; risk_score: number }>;
  most_central_file?: { path: string; inbound_dependencies: number } | null;
  summary?: string;
  collaboration_status?: string;
  collaboration_notes?: string[];
  refinement_signals?: Record<string, number>;
};

export type TestAgentResult = {
  status?: AgentStatus;
  error?: string;
  total_source_files?: number;
  total_test_files?: number;
  test_ratio?: number;
  test_frameworks?: string[];
  untested_count?: number;
  critical_untested_count?: number;
  workflow_untested_count?: number;
  top_untested_files?: Array<{
    path: string;
    name: string;
    role: string;
    language?: string | null;
    line_count: number;
    risk_score: number;
    risk_level: string;
    in_workflow?: boolean;
    is_compound_risk?: boolean;
    test_priority?: string;
    collaboration_signals?: string[];
  }>;
  weak_areas?: Array<{
    area: string;
    description: string;
    untested_count: number;
    high_risk_untested: number;
    top_files: string[];
    priority: "high" | "medium" | "low";
    in_workflow?: boolean;
    collaboration_signals?: string[];
  }>;
  suggestions?: string[];
  summary?: string;
  collaboration_status?: string;
  collaboration_notes?: string[];
  refinement_signals?: Record<string, number>;
};

export type CoordinatorResult = {
  summary: string;
  insights: string[];
  recommendations: string[];
  cross_agent_insights?: string[];
  narrative_verdict?: string;
  health_score: number | null;
  health_label: "excellent" | "good" | "fair" | "needs_attention" | null;
  llm_used?: boolean;
  llm_model?: string | null;
  error?: string;
  debate_resolution?: string;
  debate_log?: {
    challenges: Array<{
      challenger: string;
      challenged: string;
      claim: string;
      severity: "low" | "medium" | "high";
    }>;
    resolution: string;
    confidence_downgraded: boolean;
    downgrade_amount: number;
    challenge_count: number;
  };
};

export type AgentAnalysisResult = {
  repo_id: string;
  status: AgentStatus | "completed";
  agents: {
    architecture: ArchitectureAgentResult;
    flow: FlowAgentResult;
    risk: RiskAgentResult;
    test: TestAgentResult;
  };
  refined_agents?: {
    architecture: ArchitectureAgentResult;
    flow: FlowAgentResult;
    risk: RiskAgentResult;
    test: TestAgentResult;
  };
  coordinator: CoordinatorResult;
  confidence_evolution?: {
    has_previous: boolean;
    previous_score?: number;
    current_score?: number;
    delta?: number;
    trend?: "improved" | "declined" | "stable";
    message: string;
    previous_run_at?: string;
  };
  generated_at: string | null;
  duration_ms?: number;
  timing?: {
    pass1_ms: number;
    pass2_ms: number;
    coordinator_ms: number;
  };
};
