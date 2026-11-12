# Turbo Frontend and API

This part of the project is the web dashboard people use to work with the monitoring agent, plus the small API that connects the dashboard to the agent. A user uploads a model, the agent evaluates it, the user can run an experiment, and then approves or rejects the result. The agent never deploys a model on its own: a person always decides.

## What is in this part

| Path | Purpose |
|---|---|
| [`src/frontend/Turbo.html`](Turbo.html) | The dashboard: upload, evaluation results, experiment, decision and final result. |
| [`src/frontend/nginx.conf`](nginx.conf) | Serves the dashboard and forwards every `/api/` request to the Turbo API. |
| [`src/frontend/Dockerfile`](Dockerfile) | `nginx:alpine` image with the dashboard and the nginx configuration. |
| [`src/frontend/docker-compose.yml`](docker-compose.yml) | Starts the dashboard and the API together on one machine. |
| [`src/frontend/turbo_api.py`](turbo_api.py) | FastAPI bridge: receives the dashboard's requests and runs the monitoring agent. |
| [`src/frontend/Dockerfile.api`](Dockerfile.api) | Image for the API. Built from `src/`, it copies the agent's code and dependencies from `src/agentic_model_monitor/` (unchanged) and adds `turbo_api.py`. |

## How the pieces connect

```mermaid
flowchart LR
    A["Browser<br/>Turbo.html"] -->|/api/...| B["frontend container<br/>nginx"]
    B --> C["turbo-api container<br/>turbo_api.py"]
    C -->|python -m agentic_monitoring.main| D["Monitoring agent"]
    D --> E["Supabase<br/>sales_records"]
    C <--> F["Shared GCS bucket<br/>models, reports, decisions"]
```

The browser only talks to the frontend container. nginx forwards `/api/` calls to the API, so the page and the API share one address and there are no cross-origin (CORS) problems.

## User flow

```mermaid
flowchart TD
    A["1. Upload model (.joblib / .pkl)"] --> B["2. Evaluating model…<br/>the agent runs"]
    B --> C["3. Dashboard<br/>summary, findings, recommendation"]
    C --> D["4. Start experiment<br/>the agent runs again"]
    D --> E["5. Decide"]
    E -->|Approve| F["6. Final result<br/>candidate becomes production"]
    E -->|Not approve| G["6. Final result<br/>current model kept"]
    E -->|Re-run| D
```

| Step | What the user sees | What happens behind |
|---|---|---|
| Upload model | Drag-and-drop window | The file is saved as the production baseline `production_latest`. |
| Evaluate | "Evaluating model…" notification | The API runs the agent and reads its `agent_decision.json`. |
| Dashboard | Model version, incident, findings by severity, executive summary, recommendation (action, rationale, expected benefit, risks, approval needed) | The page shows the agent's `AgentResponse`. |
| Start experiment | Loading notification, then production vs candidate metrics (MAE, WAPE, bias) | The API runs the agent again. |
| Approve / Not approve / Re-run | Three buttons | Approve copies the candidate model into production. Not approve only records the decision. Re-run runs the agent again. |
| Final result | The model in production and its metrics | The decision is saved in the registry. |

## API endpoints

The agent takes minutes, so the endpoints that run it answer at once with a job id. The dashboard asks `/jobs/{job_id}` every 3 seconds until the job is done.

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/health` | – | `{status, storage}` |
| `POST` | `/models/upload` | model file | `{model_version, model_uri}` |
| `POST` | `/evaluations` | – | `{job_id}` (runs the agent) |
| `POST` | `/experiments` | – | `{job_id}` (runs the agent again) |
| `GET` | `/jobs/{job_id}` | – | `{status: running \| done \| error, result, error}` |
| `POST` | `/decisions` | `{decision: approve \| reject, incident_id, experiment_id}` | `{production_model_version, decision, model_promoted}` |

Each run calls `python -m agentic_monitoring.main` with no parameters, the same command used from the terminal. The result is the `AgentResponse` the agent writes to `artifacts/<incident_id>/agent_decision.json`.

## Storage

The API uses the team's shared bucket. The agent works with its local `artifacts/` folder, so the API keeps both in sync: it downloads the production model and the registry before each run, and uploads new files after each run, upload or decision.

```
gs://<GS_BUCKET>/agentic_model_monitor/artifacts/
├── production_latest/training_result.joblib   production model
├── <incident_id>/agent_decision.json          agent result for each run
├── <incident_id>/<experiment_id>/             candidate models
├── <incident_id>/human_decision.json          approve / not approve
└── registry.json                              which model is in production, and every decision
```

When a model is replaced, the previous one is kept as `previous_<timestamp>.joblib`. Without `GS_BUCKET`, everything stays in the local `artifacts/` folder.

## Configuration

| Variable | Used by | Purpose |
|---|---|---|
| `SUPABASE_URL`, `SUPABASE_KEY` | agent | Read the sales data |
| `OPENAI_API_KEY` | agent | The agent's LLM |
| `WANDB_API_KEY` | agent | Only if the agent uses Weights & Biases |
| `GOOGLE_CLOUD_PROJECT` | API | GCP project (`ac215-507918`) |
| `GS_BUCKET`, `GCS_PREFIX` | API | Shared bucket and folder (empty bucket = local only) |
| `GOOGLE_APPLICATION_CREDENTIALS` | API | Google credentials for local runs |
| `API_UPSTREAM` | frontend | Where nginx forwards `/api/` |

Keep keys outside the repository: in `secrets/turbo.env` for local runs and in Secret Manager on Cloud Run. Never commit them.

## Run locally

```bash
gcloud auth application-default login     # once: Google access for the shared bucket
cd src/frontend
docker compose up --build
# open http://localhost:8080
```

`secrets/turbo.env` (outside the repository) holds `SUPABASE_URL`, `SUPABASE_KEY` and `OPENAI_API_KEY`.

The dashboard needs the API running. If it cannot reach the API, it shows "Can’t reach the Turbo server" when you upload a model.

## Deploy on Cloud Run

```bash
# API: build the image from src/ (it needs the agent's folder and this one)
cd src
docker build -f frontend/Dockerfile.api -t turbo-api .
# push it to Artifact Registry, then:
gcloud run deploy turbo-api --image <region>-docker.pkg.dev/ac215-507918/<repo>/turbo-api \
  --service-account <team service account> \
  --set-secrets SUPABASE_URL=supabase-url:latest,SUPABASE_KEY=supabase-key:latest,OPENAI_API_KEY=openai-api-key:latest

# Frontend (from src/frontend)
cd frontend
gcloud run deploy turbo-frontend --source . --port 80 \
  --set-env-vars API_UPSTREAM=https://<turbo-api-url>.run.app
```

On Cloud Run the API reaches the bucket through the attached service account, so no key file is needed. Use `--port 80` for the frontend because nginx listens on port 80.

## Current implementation boundaries

- The API runs one agent job at a time. A second request while the agent is working gets a "busy" message.
- Job status is kept in memory. If the API restarts during a run, that job is lost; results already saved in the bucket are kept.
- "Approve" replaces the production model only when the run produced a candidate at `artifacts/<incident_id>/<experiment_id>/training_result.joblib`. Otherwise the page says the model was not replaced.
- Experiment metrics are read from `baseline_metrics` and `candidate_metrics` in each experiment summary. Other fields are listed as they come.
- The agent decides what to do inside each run. Whether it trains with its own trainer or sends the job to the training container does not change this API.
