# live_graph inspector

Development-only retrieval inspector. It is not part of the Info Hub production backend or web app.

The backend never imports, calls, or depends on this folder. It only posts trace batches when `RETRIEVAL_TRACE_SINK_URL` is set.

## Isolation

- Own Compose project: `infohub-live-graph`
- Own Postgres, volume, credentials, and network
- Database bind: `127.0.0.1:5434`
- Server bind: `127.0.0.1` only
- Startup refuses to run if `DATABASE_URL` equals the Info Hub backend database URL

D8 (comparison mode), D9 (UI stack), and D10 (access method) are still open. This inspector does not lock those choices.

## Trace ingest

`POST /ingest` accepts the backend JSON array batches. Events stay in the inspector database for 24 hours. Payloads that contain `question`, `answer`, `search_query`, `prompt`, `history`, or user identifiers are rejected.

Export the schema from the backend:

```bash
cd backend
uv run python -m infohub.core.export_trace_schema ../live_graph/schema/trace-event.v1.json
```

## Layout

| Path | Role |
| --- | --- |
| `server/` | Inspector API |
| `web/` | Inspector UI placeholder until D9 is confirmed |
| `db/` | Inspector database init |
| `schema/` | Trace-event JSON Schema exported from the backend |
| `docker-compose.yml` | Isolated Compose project |

## HTTP

- `POST /ingest` stores validated trace batches
- `GET /traces`, `GET /traces/{id}`, `GET /traces/{id}/events`, `GET /traces/{id}/graph`
- `POST /runs` submits a developer query to the local chat API with `X-Request-ID`

Comparison mode stays off until D8 is confirmed.

## Start

From `live_graph/`:

```bash
docker compose up -d db
```

Copy `.env.example` to `.env` locally. Do not commit `.env`.

From `live_graph/server/`:

```bash
uv sync
uv run python -m live_graph_server
```

Set `INFOHUB_CHAT_BASE_URL` only after rechecking the live chat port.
