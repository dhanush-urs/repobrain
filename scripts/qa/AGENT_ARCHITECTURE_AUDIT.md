# Agent Architecture Audit

## 1. Agent Registry & Orchestration
**Location:** `apps/api/app/agents/agent_orchestrator.py`
**Observation:** The system currently runs two parallel sets of agents:
- **V1 Agents**: LLM-heavy (`FlowAgent`, `RiskAgent`, `TestAgent`, `CoordinatorAgent`). They hallucinate metrics and debate with each other.
- **V2 Agents**: Regex/query-based deterministic agents (`SecurityAgent`, `PerformanceAgent`, `WorkflowAgentV2`, `CriticAgent`). They run in parallel and emit findings with structured evidence.

## 2. V2 Specialized Agents
**Location:** `apps/api/app/agents/v2/*.py`
**Observation:** V2 Agents are deterministic but extremely naive.
- **SecurityAgent**: Uses static regex patterns (e.g., `r'(?:password|token|secret|key|api_key)=[^&\s]{4,}'` for "Sensitive data in URL"). This incorrectly flags UI input fields (like `st.text_input`) as URL leaks.
- **PerformanceAgent**: Flags `requests.get` as a sync call inside an async handler, but uses simplistic string matching.

## 3. Critic & Verification Logic
**Location:** `apps/api/app/agents/v2/critic_agent.py`
**Observation:** The Critic is flawed.
- It checks: 1) File exists, 2) Line range is valid, 3) The `snippet` is physically present in the file text.
- **Critical Flaw:** It does NOT evaluate whether the `snippet` actually proves the `finding`. If the agent emits a completely false claim but attaches a real line of code, the Critic blindly marks it `VERIFIED`.

## 4. Confidence Calculation
**Location:** `apps/api/app/agents/v2/evidence.py`
**Observation:** Confidence is hardcoded based on the number of evidence items (e.g. 1 item = 50%, 2 items = 65%). This is arbitrary and does not reflect actual proof certainty.

## 5. What makes a finding VERIFIED vs REJECTED?
- **VERIFIED:** The file exists, line number is within bounds, and the `snippet` text is present in the file.
- **REJECTED:** The file does not exist, or it is a duplicate finding.

## 6. Can the agent hallucinate?
- V1 agents hallucinate freely using LLM synthesis.
- V2 agents do not "hallucinate" in the LLM sense, but they produce **false positives** (e.g., misinterpreting code context) and the Critic fails to filter them out. The result is the same: the UI presents unproven claims to the user as VERIFIED.

## Conclusion
The agent system requires a deterministic `EvidenceValidator` that evaluates whether the structural facts *actually* support the claim, and Gemma should only be used to synthesize and explain these validated facts, never to invent them.
