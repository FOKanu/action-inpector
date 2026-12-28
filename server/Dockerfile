FROM node:22-bookworm-slim AS web

WORKDIR /src
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/index.html web/tsconfig.json web/vite.config.ts ./
COPY web/src ./src
RUN npm run build

FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

WORKDIR /app
COPY server/pyproject.toml ./
COPY server/live_graph_server ./live_graph_server
COPY schema ./schema
COPY --from=web /src/dist /app/web/dist
ENV LIVE_GRAPH_WEB_DIST=/app/web/dist
RUN uv sync --no-dev

EXPOSE 8090
CMD ["uv", "run", "--no-dev", "python", "-m", "live_graph_server"]
