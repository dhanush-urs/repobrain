#!/usr/bin/env bash

# check_mounts.sh
# Ensures the Docker container isn't crippled by massive recursive bind mounts
# running on Docker Desktop's VirtioFS.

echo "================================================================="
echo "[STARTUP CHECK] Validating Docker Bind Mounts..."

# 1. Check if node_modules is leaked into the python environment
if [ -d "/app/node_modules" ]; then
  echo "[WARNING] Detected /app/node_modules in Python context!"
  echo "          This indicates you mounted the entire monorepo root (.:/app)"
  echo "          instead of the specific apps/api directory."
  echo "          This will cause massive filesystem sync lag on macOS."
fi

# 2. Check if .git is mounted where it shouldn't be
if [ -d "/app/.git" ]; then
  echo "[WARNING] Detected /app/.git. The host repository is mounted into the container."
  echo "          This can cause extreme latency during filesystem synchronization."
fi

# 3. Check /app/data for huge local mounts
if mount | grep -q "on /app/data type virtiofs"; then
  echo "[WARNING] /app/data is mounted via VirtioFS!"
  echo "          This means you are using a host bind mount for the data directory."
  echo "          For large repositories, this will hang the 'load build context' phase."
  echo "          Please use a Docker Named Volume for /app/data."
fi

# 4. Count files roughly (timeout to avoid hanging during check)
FILE_COUNT=$(find /app -maxdepth 3 -type f 2>/dev/null | head -n 5000 | wc -l)
if [ "$FILE_COUNT" -ge 5000 ]; then
  echo "[WARNING] High file count detected in bind mounts (>5000 files in shallow depth)."
  echo "          Ensure you are not mounting vector databases, embeddings, or large indexed data."
fi

echo "[STARTUP CHECK] Validation complete."
echo "================================================================="
