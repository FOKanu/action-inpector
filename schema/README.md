# Trace-event schema

`trace-event.v1.json` is exported from the backend:

```bash
cd backend
uv run python -m infohub.core.export_trace_schema <path-to-Action-Inspector>/schema/trace-event.v1.json
```

Do not invent a second event schema.
