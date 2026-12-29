# live_graph inspector

Development-only retrieval inspector. It is not part of the Info Hub production backend or web app.

The Info Hub backend never imports, calls, or depends on this repository. It only posts trace batches when `RETRIEVAL_TRACE_SINK_URL` is set.

The backend event schema is the source of truth. `schema/trace-event.v1.json` is the export copied from Info Hub commit `bffc515f38e746edac664172d3655d3247cd47c6`.

## Isolation

- Own Compose project: `infohub-live-graph`
- Own Postgres, volume, credentials, and network
- Database bind: `127.0.0.1:5434`
- Server bind: `127.0.0.1` only
- Startup refuses to run if `DATABASE_URL` equals the Info Hub backend database URL

D8 compares two stored traces. D9 is the Vite, TypeScript, and Cytoscape UI in `web/`. D10 is loopback on HERMIONE, opened from a Mac with an SSH local forward. See `DEC-034`.

## Trace ingest

`POST /ingest` accepts the backend JSON array batches. Events stay in the inspector database for 24 hours. Payloads that contain `question`, `answer`, `search_query`, `prompt`, `history`, or user identifiers are rejected.

To refresh the copy, export it from the Info Hub backend and replace `schema/trace-event.v1.json`:

```bash
uv run python -m infohub.core.export_trace_schema trace-event.v1.json
```

## Layout

| Path | Role |
| --- | --- |
| `server/` | Inspector API |
| `web/` | Vite, TypeScript, and Cytoscape UI. The API serves `web/dist` |
| `db/` | Inspector database init |
| `schema/` | Trace-event JSON Schema exported from the backend |
| `docker-compose.yml` | Isolated Compose project |

## HTTP

- `POST /ingest` stores validated trace batches
- `GET /traces`, `GET /traces/{id}`, `GET /traces/{id}/events`, `GET /traces/{id}/graph`
- `POST /runs` submits a developer query to the local chat API with `X-Request-ID`

The UI can place two stored traces side by side. That view does not change `/api/v1/chat`.

## Trace excerpts

Development traces may carry redacted corpus excerpts, capped at 240 characters (`DEC-012`). Before any production use, clear the backend `TODO(pre-deploy)` restriction, `TD-004`, and `GATE-001`: excerpts become public-documents-only, and student or staff documents contribute KB-IDs only.

## Start

From the Action Inspector repository root:

```bash
docker compose up -d db
```

Copy `.env.example` to `.env` locally. Do not commit `.env`.

From `server/`:

```bash
uv sync
uv run python -m live_graph_server
```

Set `INFOHUB_CHAT_BASE_URL` only after rechecking the live chat port.

## UI

From `web/`:

```bash
npm run typecheck
npm run build
```

`npm run dev` stays on `127.0.0.1` and does not open a browser. The production page is served by the inspector at `http://127.0.0.1:8090/` after the build.

## Mac access

On the Mac, forward the loopback inspector. Replace the placeholders. Do not put a private key path in this file.

```bash
ssh -L 8090:127.0.0.1:8090 <user>@<hermione-host>
```

Then open `http://127.0.0.1:8090/` on the Mac. Do not publish this port with Tailscale serve.
