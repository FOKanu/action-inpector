# live_graph inspector

Development-only retrieval inspector. It is not part of the Info Hub production backend or web app.

The backend never imports, calls, or depends on this folder. It only posts trace batches when `RETRIEVAL_TRACE_SINK_URL` is set.

## Isolation

- Own Compose project: `infohub-live-graph`
- Own Postgres, volume, credentials, and network
- Database bind: `127.0.0.1:5434`
- Server bind: `127.0.0.1` only
- Startup refuses to run if `DATABASE_URL` equals the Info Hub backend database URL

D8 (comparison mode), D9 (UI stack), and D10 (access method) are still open. This skeleton does not lock those choices.

## Layout

| Path | Role |
| --- | --- |
| `server/` | Inspector API |
| `web/` | Inspector UI placeholder until D9 is confirmed |
| `db/` | Inspector database init |
| `schema/` | Trace-event JSON Schema exported from the backend |
| `docker-compose.yml` | Isolated Compose project |

## Start

From `live_graph/`:

```bash
docker compose up -d db
```

Copy `.env.example` to `.env` locally. Do not commit `.env`.
