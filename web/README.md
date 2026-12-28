# Inspector UI

Vite, TypeScript, and Cytoscape.js. Node dependencies stay in this directory.

```bash
npm run typecheck
npm run build
```

The FastAPI inspector serves `dist/` on `127.0.0.1:8090`. The dev server also binds to `127.0.0.1` and does not open a browser.

Do not add inspector routes to `apps/web`.
