"""Inspector HTTP API skeleton. Ingest and replay land in later steps."""

from __future__ import annotations

from fastapi import FastAPI

from live_graph_server.settings import refuse_shared_backend_database


def create_app() -> FastAPI:
    refuse_shared_backend_database()
    app = FastAPI(title="Info Hub live_graph inspector", docs_url=None, redoc_url=None)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
