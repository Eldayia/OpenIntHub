# syntax=docker/dockerfile:1
# OpenINT Hub frontend image (SvelteKit, adapter-node, `node server.mjs`,
# which proxies /api and /mcp before handing the rest to the adapter).
# Build from the repository root:
#   docker build -f frontend/Dockerfile .

# ---------------------------------------------------------------------------
# Stage 1: deps. Install exactly what package-lock.json pins.
# ---------------------------------------------------------------------------
FROM node:24-alpine AS deps
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# ---------------------------------------------------------------------------
# Stage 2: build. Compile the SvelteKit app, then drop dev dependencies.
# ---------------------------------------------------------------------------
FROM node:24-alpine AS build
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY frontend/ ./
ENV NODE_ENV=production
RUN npm run build && npm prune --omit=dev

# ---------------------------------------------------------------------------
# Stage 3: runtime. node server.mjs, non-root.
# ---------------------------------------------------------------------------
FROM node:24-alpine AS runtime
ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PORT=3000
WORKDIR /app
RUN addgroup -S appuser && adduser -S appuser -G appuser
COPY --from=build --chown=appuser:appuser /app/package.json ./package.json
COPY --from=build --chown=appuser:appuser /app/node_modules ./node_modules
COPY --from=build --chown=appuser:appuser /app/build ./build
COPY --from=build --chown=appuser:appuser /app/server.mjs ./server.mjs
USER appuser
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:3000/ || exit 1
CMD ["node", "server.mjs"]
