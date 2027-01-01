"""Inspector HTTP API. Query text is stored only for inspector-submitted runs."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from live_graph_server.graph import build_graph
from live_graph_server.schema import validate_batch
from live_graph_server.settings import chat_base_url, refuse_shared_backend_database, web_dist
from live_graph_server.store import (
    ensure_schema,
    get_run,
    get_trace,
    insert_events,
    list_events,
    list_traces,
    purge_expired,
    save_run,
)

_RETENTION_SECONDS = 600
_background_runs: set[asyncio.Task[None]] = set()


class RunRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    refuse_shared_backend_database()
    ensure_schema()
    purge_expired()
    task = asyncio.create_task(_retention_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def create_app() -> FastAPI:
    refuse_shared_backend_database()
    app = FastAPI(
        title="Info Hub live_graph inspector",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/ingest")
    async def ingest(request: Request) -> dict[str, int]:
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Ingest body must be JSON.") from exc
        try:
            events = validate_batch(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        stored = insert_events(events)
        return {"accepted": len(events), "stored": stored}

    @app.get("/traces")
    def traces() -> dict[str, Any]:
        return {"traces": list_traces()}

    @app.get("/traces/{trace_id}")
    def trace_detail(trace_id: str) -> dict[str, Any]:
        detail = get_trace(trace_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Unknown trace.")
        run = detail.get("run")
        if run is None:
            detail["answer"] = None
            detail["citations"] = []
            detail["query"] = None
        return detail

    @app.get("/traces/{trace_id}/events")
    async def trace_events(
        trace_id: str,
        request: Request,
        last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    ) -> StreamingResponse:
        after = _parse_last_event_id(last_event_id)

        async def stream() -> AsyncIterator[str]:
            cursor = after
            idle_rounds = 0
            sent = False
            while True:
                if await request.is_disconnected():
                    return
                events = list_events(trace_id, after_sequence=cursor)
                if events:
                    idle_rounds = 0
                    sent = True
                    for event in events:
                        sequence = int(event["sequence"])
                        cursor = sequence
                        yield (
                            f"id: {sequence}\n"
                            f"event: {event['event_type']}\n"
                            f"data: {json.dumps(event)}\n\n"
                        )
                    if _trace_complete(list_events(trace_id)):
                        break
                else:
                    idle_rounds += 1
                    if _stream_should_close(trace_id, sent=sent, idle_rounds=idle_rounds):
                        break
                await asyncio.sleep(0.2)
            yield "event: end\ndata: {}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/traces/{trace_id}/graph")
    def trace_graph(trace_id: str, through_sequence: int | None = None) -> dict[str, Any]:
        if through_sequence is not None and through_sequence < 0:
            raise HTTPException(status_code=400, detail="through_sequence must be a sequence.")
        events = list_events(trace_id)
        if through_sequence is not None:
            events = [event for event in events if int(event["sequence"]) <= through_sequence]
        if not events:
            raise HTTPException(status_code=404, detail="Unknown trace.")
        return build_graph(events)

    @app.post("/runs")
    async def submit_run(body: RunRequest) -> dict[str, Any]:
        base = chat_base_url()
        if not base:
            raise HTTPException(
                status_code=503,
                detail="INFOHUB_CHAT_BASE_URL is not set. Recheck the live chat port first.",
            )
        trace_id = str(uuid4())
        save_run(trace_id, query=body.query, answer=None, citations=[], status="submitted")
        task = asyncio.create_task(_finish_run(trace_id, body.query, base))
        _background_runs.add(task)
        task.add_done_callback(_background_runs.discard)
        return {"trace_id": trace_id, "status": "submitted"}

    index = web_dist() / "index.html"
    if index.is_file():
        app.mount("/", StaticFiles(directory=index.parent, html=True), name="ui")

    return app


async def _retention_loop() -> None:
    while True:
        await asyncio.sleep(_RETENTION_SECONDS)
        purge_expired()


def _parse_last_event_id(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Last-Event-ID must be a sequence.") from exc
    if parsed < 0:
        raise HTTPException(status_code=400, detail="Last-Event-ID must be a sequence.")
    return parsed


def _trace_complete(events: list[dict[str, Any]]) -> bool:
    types = {event.get("event_type") for event in events}
    return "generation_completed" in types or "trace_failed" in types


def _stream_should_close(trace_id: str, *, sent: bool, idle_rounds: int) -> bool:
    """Keep a submitted run open until the stored run finishes or the client leaves."""
    run = get_run(trace_id)
    if run is not None and run.get("status") == "submitted":
        return False
    if run is not None and run.get("status") != "completed":
        return True
    if run is not None:
        return idle_rounds >= 3
    return (sent and idle_rounds >= 3) or idle_rounds >= 25


async def _finish_run(trace_id: str, query: str, base: str) -> None:
    """Store the chat result after POST /runs has already returned the trace id."""
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{base.rstrip('/')}/api/v1/chat",
                json={"messages": [{"role": "user", "content": query}]},
                headers={"X-Request-ID": trace_id},
            )
    except httpx.HTTPError:
        save_run(trace_id, query=query, answer=None, citations=[], status="backend_unreachable")
        return
    if response.status_code >= 400:
        save_run(
            trace_id,
            query=query,
            answer=None,
            citations=[],
            status=f"backend_{response.status_code}",
        )
        return
    payload = response.json()
    citations = payload.get("citations") if isinstance(payload.get("citations"), list) else []
    answer = payload.get("content") if isinstance(payload.get("content"), str) else None
    action = payload.get("action") if isinstance(payload.get("action"), str) else None
    save_run(
        trace_id,
        query=query,
        answer=answer,
        citations=citations,
        status="completed",
        action=action,
    )
