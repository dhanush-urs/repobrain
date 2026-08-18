# Ollama + Gemma 3 12B Integration

RepoBrain uses **Ollama** as its default local LLM provider, running **Gemma 3 12B** inside Docker. No cloud API keys are required for local LLM inference.

## Architecture

```
make up
  └── Docker Compose
        ├── postgres (healthy)
        ├── redis (started)
        ├── neo4j (started)
        ├── ollama (healthy = server up + gemma3:12b pulled)
        │     └── ollama-entrypoint.sh
        │           ├── Start: ollama serve &
        │           ├── Wait: until /api/tags responds
        │           ├── Check: gemma3:12b in ollama list?
        │           ├── Pull: ollama pull gemma3:12b  (only if missing)
        │           └── Wait: on server process (keeps container alive)
        ├── api  (waits for ollama: service_healthy)
        ├── worker
        └── web
```

The API container's `depends_on: ollama: condition: service_healthy` ensures
the backend only starts after Gemma 3 12B is fully available.

## Request Flow

```
User Question (frontend)
  ↓
Ask Repo API (/api/v1/repos/{id}/ask-v2)
  ↓
Query Router → intent classification
  ↓
GraphRAG / Symbol Graph / Vector Search → retrieve evidence
  ↓
Evidence Engine → grounding + confidence scoring
  ↓
OllamaChatProvider.answer(system_prompt, user_prompt)
  ↓  POST http://ollama:11434/api/chat
  ↓  model: gemma3:12b, stream: false
Gemma 3 12B (local, grounded on evidence only)
  ↓
Structured answer + citations + confidence → frontend
```

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | Active provider: `ollama \| nvidia \| gemini \| none` |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Ollama service URL inside Docker network |
| `OLLAMA_MODEL` | `gemma3:12b` | Model to use. Override with any Ollama model tag |
| `OLLAMA_TIMEOUT` | `120.0` | Per-request timeout in seconds (Gemma 12B is slow on CPU) |

### Mac host development (optional)
If you have Ollama running natively on macOS (not in Docker), set:
```dotenv
OLLAMA_BASE_URL=http://host.docker.internal:11434
```
But `make up` (Docker stack) should be preferred for a self-contained environment.

## Model Persistence

Models are stored in the `repobrain-ollama-models` Docker volume at `/root/.ollama`.

- **`make down && make up`** → model is NOT re-downloaded (volume persists)
- **`make down -v && make up`** → volume removed, model re-downloaded on next start
- **`docker volume ls | grep ollama`** → inspect the volume

## Switching Models

Change `OLLAMA_MODEL` in `.env`:
```dotenv
OLLAMA_MODEL=gemma3:4b        # Faster, 3 GB
OLLAMA_MODEL=llama3.2:3b      # Very fast, 2 GB
OLLAMA_MODEL=gemma3:12b       # Default, best quality
```
Then restart: `make down && make up`

## Switching Back to Cloud Providers

```dotenv
# Use NVIDIA NIM (requires NVIDIA_API_KEY)
LLM_PROVIDER=nvidia

# Use Gemini (requires GEMINI_API_KEY + ENABLE_GEMINI=true)
LLM_PROVIDER=gemini
ENABLE_GEMINI=true
```

## Grounding Rules

Gemma 3 12B receives the **same strict system prompt** as all other providers:

- Answer ONLY from provided repository evidence
- Never invent file names, function names, or APIs
- Return `Not found in repository context` when evidence is insufficient
- Every claim must trace to a specific file/line in the provided context

## Timeouts & Safety

| Setting | Value |
|---|---|
| `OLLAMA_TIMEOUT` | 120s (configurable via `.env`) |
| Max retries | 0 (fail fast, no retry loops) |
| Docker healthcheck retries | 80 × 15s = 20 minutes |

On timeout, `ask_repo_v2.py` classifies the error as `llm_timeout` and degrades gracefully to a deterministic fallback — no hang, no crash.

## Verifying the Stack

```bash
# 1. Start
make up

# 2. Check Ollama health
curl http://localhost:11434/api/tags | python3 -m json.tool

# 3. Check model is listed
curl -s http://localhost:11434/api/tags | python3 -c \
  "import sys,json; d=json.load(sys.stdin); [print(m['name']) for m in d.get('models',[])]"

# 4. Test LLM generation directly
curl -s http://localhost:11434/api/chat -d '{
  "model": "gemma3:12b",
  "messages": [{"role": "user", "content": "Say OK"}],
  "stream": false
}' | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['message']['content'])"

# 5. Check provider in backend
docker exec repobrain-api python3 -c "
from app.llm.providers import get_chat_provider
p = get_chat_provider()
print('provider:', type(p).__name__)
print('model:', p.model_name if p else 'None')
"

# 6. Shell into Ollama
make ollama-shell
```

## Troubleshooting

### Ollama still downloading (slow first start)
The Docker healthcheck polls every 15s with 80 retries (20 min total).
Watch progress: `docker logs repobrain-ollama -f`

### API starts before Ollama is ready
This cannot happen — `api` has `depends_on: ollama: condition: service_healthy`.
If the `api` starts anyway, check your Docker Compose version supports healthcheck conditions.

### Out of memory
Gemma 3 12B requires ~8 GB RAM. If your system is tight:
```dotenv
OLLAMA_MODEL=gemma3:4b   # ~3 GB
```

### Port 11434 already in use
A host Ollama instance may be running. Either stop it or use:
```dotenv
OLLAMA_BASE_URL=http://host.docker.internal:11434
```
and remove the `ports:` mapping from the compose file.
