FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

WORKDIR /app
COPY server/pyproject.toml ./
COPY server/live_graph_server ./live_graph_server
COPY schema ./schema
RUN uv sync --no-dev

EXPOSE 8090
CMD ["uv", "run", "--no-dev", "python", "-m", "live_graph_server"]
