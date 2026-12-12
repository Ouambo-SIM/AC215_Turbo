# Turbo FastAPI service

`turbo_api.py` connects the nginx dashboard to the monitoring agent. It accepts model uploads, starts asynchronous evaluation and experiment requests, exposes job status and records explicit human decisions.

| File | Purpose |
|---|---|
| `turbo_api.py` | FastAPI routes, agent invocation and artifact handling |
| `Dockerfile.integrated` | Integrated image containing the API and monitoring agent |
| `tests/` | API route and error-path tests |

Run from the **repository root**:

```bash
docker compose -f src/app/docker-compose.integration.yml up -d --build --wait
```

The dashboard is available at <http://127.0.0.1:8080>; nginx proxies `/api/*` to this service. See the root [README](../../../../README.md) for configuration, tests and operational notes, and [design.md](../../../../design.md) for the API contract.
