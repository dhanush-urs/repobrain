FROM node:22-slim

WORKDIR /app

# Enable pnpm
RUN corepack enable && corepack prepare pnpm@10.6.1 --activate

# Set pnpm home for store caching
ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"

COPY package.json ./

# Install dependencies for the web app only
# Use cache mount to persist the pnpm store between builds
RUN --mount=type=cache,id=pnpm,target=/pnpm/store pnpm install

# Copy the rest of the web app using targeted copies
COPY app/ ./app/
COPY components/ ./components/
COPY hooks/ ./hooks/
COPY lib/ ./lib/
COPY public/ ./public/
COPY *.ts *.js *.json ./

EXPOSE 3000

# Run dev server
CMD ["pnpm", "dev"]