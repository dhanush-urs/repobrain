# Repair pass

- Fixed syntax errors and runtime failures in the Go/JS symbol graph extractors (regex groups, import tuple unpacking, undefined local variables, package IDs and repository-relative paths).
- Archived two invalid, unreferenced Java parser fragments as text under scratch/parser_fragments; the active Java parser remains unchanged.
- Deferred Gemini SDK imports until Gemini is selected.
- Corrected workspace script filters and added the missing web typecheck script.
- Aligned the example Ollama settings with the existing host-based Makefile workflow; added host gateway mapping for API and worker.

Validation: API application and test sources compile; isolated mixed-language graph regression test passes. Full pytest collection is blocked by missing Redis Python dependency in the review environment. Docker, pnpm, live databases, Ollama and frontend builds were not available for end-to-end validation. Existing reports are historical, not evidence of this repair's runtime success.

Run locally from this directory: copy .env.example to .env if no .env exists, start host Ollama and pull gemma3:4b, then run make up. Do not overwrite an existing configured .env. Open http://localhost:3000. For backend tests, install apps/api/requirements.txt and run python -m pytest from apps/api.
