FROM node:22-slim

WORKDIR /app

# Enable pnpm
RUN corepack enable && corepack prepare pnpm@10.6.1 --activate

# Set pnpm home for store caching
ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"

# Copy root workspace files and web package file
# This ensures that pnpm can see the lockfile and workspace structure
COPY pnpm-lock.yaml pnpm-workspace.yaml package.json ./
COPY apps/web/package.json ./apps/web/

# Install dependencies for the web app only
# Use cache mount to persist the pnpm store between builds
RUN --mount=type=cache,id=pnpm,target=/pnpm/store pnpm install --filter repobrain-web...

# Copy the rest of the web app
COPY apps/web ./apps/web

# Set working directory to the web app for running commands
WORKDIR /app/apps/web

EXPOSE 3000

# Run dev server
CMD ["pnpm", "dev"]