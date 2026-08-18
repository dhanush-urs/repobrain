# JSON Presentation Audit Report

## Issue Investigated
The user reported that raw backend JSON was being displayed directly to the user in the "Guided Demo / repository intelligence page" (under the "What This Repository Does" section), and requested to ensure there were no other similar JSON leaks in AskRepo, Agents, or Blueprint components.

## Root Cause
1. **Guided Demo Service**: In `apps/api/app/services/guided_demo_service.py`, the variable `what_it_does` was populated with `repository.summary`. If the LLM wasn't used or failed, it fell back to this database field. 
2. The `repository.summary` field is sometimes populated with raw classification JSON by `apps/api/app/services/overview_insights_service.py`.
3. The check `is_json_dump = repo_summary.strip().startswith("{") and "repo_type" in repo_summary` in `guided_demo_service.py` was too brittle. When it failed to trigger, or if it triggered but didn't actually overwrite `what_it_does` appropriately, the raw JSON string was passed directly to the frontend's `GuidedDemoClient.tsx` and rendered in a `<p>` tag.

## Fixes Implemented
1. **Backend parsing**: Updated `guided_demo_service.py` to correctly parse `repository.summary` as JSON.
2. **Deterministic Fallback**: If it is a JSON dump, the backend now extracts `repo_type`, `architecture_pattern`, and `domain_modules`, and constructs a clean, human-readable deterministic string: 
   `"Repository type: {repo_type}. Primary language: {lang}. Architecture: {arch}. The repository contains modules for {modules}. [DETERMINISTIC FALLBACK]"`
3. This completely prevents raw JSON from being sent to the frontend's text fields.

## Secondary Audits Performed
We performed an extensive search for `JSON.stringify` and `<pre>` tags across the React frontend (`apps/web/components/`).

- **AskRepo (`AskRepoForm.tsx`, `AskRepoChat.tsx`)**: The UI receives natural language responses from `ask_agents.py` and renders them through a custom Markdown-compatible `MessageBody` component. No JSON is dumped to the UI. The only `JSON.stringify` usages are for saving chat history to `sessionStorage` and sending the API request body.
- **Agents (`AgentsCommandCenterV2.tsx`)**: Agent findings are properly mapped to a structured UI, displaying impact, recommendations, and evidence snippets. The `<pre>` tags in this file are strictly used for displaying code snippets (`ev.snippet`), not JSON objects.
- **Blueprint (`BlueprintClient.tsx`)**: Blueprint responses are mapped into structured UI elements. `JSON.stringify` is used solely for the "Download JSON" developer feature.
- **Raw Data Viewer (`RawDataViewer.tsx`)**: This component is explicitly designed to show raw JSON to developers, but is collapsed by default.

## Conclusion
The raw JSON leak on the Guided Demo page has been resolved. No other JSON leaks exist in the primary user-facing views of AskRepo, Agents, or Blueprint. The application cleanly separates machine-readable data (internal/API responses) from human-readable presentation (UI components).
