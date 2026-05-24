#!/usr/bin/env bash

# scripts/doctor.sh
# Checks the local filesystem and Docker configurations for anti-patterns
# that cause massive slowdowns during "load build context" in Docker Desktop.

echo "================================================================="
echo "RepoBrain Doctor: Docker Build Context & Sync Diagnostics"
echo "================================================================="

ERRORS=0

# 1. Check for `COPY . .` in Dockerfiles
echo "[1/4] Checking for broad COPY operations..."
for dockerfile in $(find apps -name "Dockerfile"); do
  if grep -E "^COPY \. \." "$dockerfile" > /dev/null; then
    echo "  [ERROR] $dockerfile contains 'COPY . .'!"
    echo "          This forces Docker to stat the entire repository tree."
    echo "          Replace it with targeted copies (e.g. COPY app/ ./app/)."
    ERRORS=$((ERRORS + 1))
  fi
done

if [ "$ERRORS" -eq 0 ]; then
  echo "  [OK] No broad COPY statements found."
fi

# 2. Check for `context: .` or `context: ../../` in docker-compose.dev.yml
echo "[2/4] Checking docker-compose contexts..."
COMPOSE_FILE="infra/compose/docker-compose.dev.yml"
if grep -E "^ *context: \.$" "$COMPOSE_FILE" > /dev/null; then
  echo "  [ERROR] docker-compose.dev.yml uses 'context: .'"
  echo "          This causes Docker to traverse the entire monorepo."
  ERRORS=$((ERRORS + 1))
elif grep -E "^ *context: \.\./\.\.$" "$COMPOSE_FILE" > /dev/null; then
  echo "  [ERROR] docker-compose.dev.yml uses 'context: ../..'"
  echo "          This causes Docker to traverse the entire monorepo."
  ERRORS=$((ERRORS + 1))
else
  echo "  [OK] Compose contexts are appropriately scoped."
fi

# 3. Check for massive directories in the project root
echo "[3/4] Checking for massive host directories..."
if [ -d "data" ]; then
  DATA_SIZE=$(find data -type f 2>/dev/null | wc -l)
  if [ "$DATA_SIZE" -gt 10000 ]; then
    echo "  [ERROR] Found large 'data/' folder ($DATA_SIZE files) in project root."
    echo "          Even if ignored by .dockerignore, Docker Desktop spends minutes stat-ing"
    echo "          this folder. Move this to ~/repobrain-storage/data and update .env"
    ERRORS=$((ERRORS + 1))
  else
    echo "  [OK] No massive 'data/' folder detected."
  fi
else
  echo "  [OK] No 'data/' folder detected in root."
fi

# 4. Check for nested git repositories in the source tree
echo "[4/4] Checking for nested .git directories..."
NESTED_GIT=$(find apps packages -type d -name ".git" 2>/dev/null | wc -l)
if [ "$NESTED_GIT" -gt 0 ]; then
  echo "  [WARNING] Found nested .git directories inside the source tree!"
  echo "            These will cause Docker build context generation to crawl."
  find apps packages -type d -name ".git" 2>/dev/null | sed 's/^/            - /'
  ERRORS=$((ERRORS + 1))
else
  echo "  [OK] No nested .git directories detected."
fi

# 5. Check for problematic macOS project locations
echo "[5/7] Checking project directory location..."
CURRENT_DIR=$(pwd)
if [[ "$CURRENT_DIR" == *"Desktop"* ]] || [[ "$CURRENT_DIR" == *"Documents"* ]] || [[ "$CURRENT_DIR" == *"Library/CloudStorage"* ]]; then
  echo "  [WARNING] Project is located in a synced directory: $CURRENT_DIR"
  echo "            macOS iCloud syncing severely degrades Docker Desktop filesystem virtualization."
  echo "            Docker 'load build context' can take 200+ seconds due to sync locks."
  echo "            RECOMMENDATION: Move this repo to ~/Projects/repobrain or ~/dev/repobrain"
  ERRORS=$((ERRORS + 1))
else
  echo "  [OK] Project location seems safe from iCloud sync locks."
fi

# 6. Check for active Spotlight indexing
echo "[6/7] Checking Spotlight indexing status..."
if command -v mdutil > /dev/null; then
  if mdutil -s "$CURRENT_DIR" | grep -q "Indexing enabled"; then
    echo "  [WARNING] Spotlight indexing is ENABLED for this directory."
    echo "            This can deadlock Docker filesystem access for giant monorepos."
    echo "            RECOMMENDATION: Add this directory to Spotlight Privacy exclusions."
  else
    echo "  [OK] Spotlight indexing appears disabled or restricted for this directory."
  fi
else
  echo "  [OK] Not on macOS or mdutil not found. Skipping Spotlight check."
fi

# 7. Provide Docker Desktop Engine warnings
echo "[7/7] Verifying Docker Desktop Virtualization..."
echo "  [INFO] Please manually verify your Docker Desktop settings:"
echo "         1. Go to Docker Desktop -> Settings -> General"
echo "         2. Ensure 'Use VirtioFS' is ENABLED (recommended for macOS)."
echo "         3. If VirtioFS is extremely slow, test falling back to gRPC FUSE."
echo "         4. Avoid osxfs fallback entirely."

echo "================================================================="
if [ "$ERRORS" -gt 0 ]; then
  echo "DIAGNOSTICS FAILED: Found $ERRORS issue(s). Docker builds will be extremely slow."
  exit 1
else
  echo "DIAGNOSTICS PASSED: Docker environment is optimized."
  exit 0
fi
