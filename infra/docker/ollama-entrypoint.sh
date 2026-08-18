#!/bin/bash
# =============================================================================
# RepoBrain Ollama Entrypoint
#
# 1. Start the Ollama server in the background.
# 2. Wait until the server accepts connections (using bash /dev/tcp — no curl needed).
# 3. If the configured model is not present, pull it (one-time only).
# 4. Signal readiness and stay alive so Docker can monitor the process.
#
# NOTE: The ollama/ollama image does NOT include curl or wget.
#       We use bash's built-in /dev/tcp for the readiness check instead.
# =============================================================================

set -e

MODEL="${OLLAMA_MODEL:-gemma3:12b}"

echo "[ollama-init] Starting Ollama server..."
ollama serve &
SERVE_PID=$!

echo "[ollama-init] Waiting for Ollama server to become ready..."
MAX_WAIT=60
waited=0
until (echo > /dev/tcp/127.0.0.1/11434) 2>/dev/null; do
  if [ "$waited" -ge "$MAX_WAIT" ]; then
    echo "[ollama-init] ERROR: Ollama server did not start within ${MAX_WAIT}s. Exiting."
    exit 1
  fi
  echo "[ollama-init] Server not ready yet (${waited}s)... retrying"
  sleep 2
  waited=$((waited + 2))
done

# Give the HTTP server a moment to finish initialising after the port opens
sleep 1

echo "[ollama-init] Ollama server is ready."

# Check whether the model already exists in the volume
if ollama list 2>/dev/null | grep -q "^${MODEL}"; then
  echo "[ollama-init] Model '${MODEL}' already present — skipping pull."
else
  echo "[ollama-init] Model '${MODEL}' not found. Pulling now..."
  echo "[ollama-init] This is a one-time download (~3 GB for 4b). Subsequent starts will be fast."
  if ! ollama pull "${MODEL}"; then
    echo "[ollama-init] ERROR: Failed to pull model '${MODEL}'. Check network connectivity."
    exit 1
  fi
  echo "[ollama-init] Model '${MODEL}' successfully pulled."
fi

echo "[ollama-init] Model '${MODEL}' is ready. Ollama is healthy."

# Keep the container alive by waiting on the background server process
wait "$SERVE_PID"
