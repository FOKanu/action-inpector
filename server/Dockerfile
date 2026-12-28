FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

WORKDIR /app
COPY pyproject.toml ./
COPY live_graph_server ./live_graph_server
RUN uv sync --no-dev

EXPOSE 8090
CMD ["uv", "run", "--no-dev", "python", "-m", "live_graph_server"]
