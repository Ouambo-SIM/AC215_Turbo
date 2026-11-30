# Turbo API

FastAPI service that connects the dashboard (`src/frontend/`) to the monitoring agent. It runs in its own container, separate from the frontend.

Each button in the dashboard calls this API, and the API runs `python -m agentic_monitoring.main` (no parameters) and returns the agent's `AgentResponse`. Endpoints, storage and configuration are described in [`src/frontend/README.md`](../frontend/README.md).

| File | Purpose |
|---|---|
| `turbo_api.py` | The API (FastAPI) |
| `Dockerfile` | The API image: Python 3.12 + the agent's locked dependencies + the API |

Build (from `src/`, because the image also copies the agent's code):

```bash
cd src
docker build -f api/Dockerfile -t turbo-api .
```

Run both containers together: `cd src && docker compose up --build`.
