# Turbo Frontend and API

This part of the project is the web dashboard people use to work with the monitoring agent, plus the small API that connects the dashboard to the agent. A user uploads a model, the agent evaluates it, the user can run an experiment, and then approves or rejects the result. The agent never deploys a model on its own: a person always decides.

## What is in this part

The dashboard and the API are **two separate containers**, each in its own folder.

| Path | Container | Purpose |
|---|---|---|
| [`src/frontend/index.html`](index.html) | frontend | The dashboard page (markup only): upload, evaluation results, experiment, decision and final result. |
| [`src/frontend/css/styles.css`](css/styles.css) | frontend | All the dashboard's styles. |
| [`src/frontend/js/`](js/) | frontend | The dashboard's code, one file per job (see "Code organization" below). |
| [`src/frontend/tests/`](tests/) | – | Unit and end-to-end tests (Playwright) with a fake API. |
| [`src/frontend/nginx.conf`](nginx.conf) | frontend | Serves the dashboard and forwards every `/api/` request to the API container. |
| [`src/frontend/Dockerfile`](Dockerfile) | frontend | `nginx:alpine` image with the dashboard and the nginx configuration. |
| [`src/api/turbo_api.py`](../api/turbo_api.py) | turbo-api | FastAPI bridge: receives the dashboard's requests and runs the monitoring agent. |
| [`src/api/Dockerfile`](../api/Dockerfile) | turbo-api | Python image with the API and the agent's code from `src/agentic_model_monitor/` (unchanged). |
| [`src/frontend/screenshots/`](screenshots/) | – | Screenshots of each screen, used below. |
| [`src/docker-compose.yml`](../docker-compose.yml) | both | Starts the two containers together on one machine. |

## User interface and primary user flow

The design started as the MS1/MS2 mockup (a single `Turbo.html` file with sample data, later split into `index.html`, `css/` and `js/`) and is now connected to the real agent through the API. The screens below show the main flow, one screenshot per step. The left sidebar is a stepper that marks where the user is: Upload model → Evaluate → Experiment → Decide → Final result.

| Step | Screen | What the user does | What the system does |
|---|---|---|---|
| 1 | Start | Clicks **Upload model** | Nothing yet. The recommendation panel is empty. |
| 2 | Upload window | Drops a `.joblib` / `.pkl` file (max 150 MB) and clicks **Upload and evaluate** | The page checks the file type and size before sending it. |
| 3 | Evaluating | Waits | The API saves the model as `production_latest` and runs the agent. A notification shows the elapsed time. |
| 4 | Dashboard | Reads the results and clicks **Start experiment** | Shows the agent's result: model version, incident, findings by severity, summary and recommendation (action, why, expected benefit, risks, approval needed). |
| 5 | Experiment running | Waits | The API runs the agent again to train and compare a candidate model. |
| 6 | Experiment results | Clicks **Approve**, **Not approve** or **Re-run experiment** | Production vs candidate metrics: green = candidate better, red = worse. If the experiment fails, Approve is disabled and a red message is shown. |
| 7 | Final result | Can download the report (PDF) | Shows which model is now in production and its metrics. Only a person's approval replaces the production model. |

### 1. Start
![Start screen](screenshots/1_start.png)

### 2. Upload the model
![Upload window](screenshots/2_upload.png)

### 3. Evaluating
![Evaluating](screenshots/3_evaluating.png)

### 4. Dashboard and recommendation
![Dashboard](screenshots/4_dashboard.png)

### 5. Experiment running
![Experiment running](screenshots/5_experiment_running.png)

### 6. Experiment results and decision
![Experiment results](screenshots/6_experiment_result.png)

### 7. Final result
![Final result](screenshots/7_final.png)

Screenshots were taken from the dashboard (`index.html`) with an example agent response (based on a real run: drift in `month` and `event_name_1`, MAE up 8.75%). The experiment numbers are illustrative.

## Code organization

The dashboard is plain HTML, CSS and JavaScript (no build step). Each file has one job:

```
src/frontend/
├── index.html          page markup only
├── css/styles.css      all styles
├── js/
│   ├── config.js       API address and the shared state object
│   ├── helpers.js      small helpers (DOM lookup, HTML escaping, labels)
│   ├── api.js          requests to the API and job polling
│   ├── ui.js           toasts, step list, loading screen
│   ├── render.js       drawing findings, recommendation, experiments, final result
│   ├── flow.js         the user flow: evaluate, experiment, approve / reject
│   └── upload.js       the upload window and file checks
├── tests/              unit and end-to-end tests (Playwright) + a fake API
├── Dockerfile          nginx image with the files above
└── nginx.conf          serves the page and forwards /api/ to the API
```

The scripts are loaded in the order shown in `index.html`: each file uses what the ones above it define.

## Tests

| What | Where | Run it |
|---|---|---|
| API tests (pytest): health, upload, decisions, agent jobs, with the agent faked | `src/api/tests/` | `cd src/api && pip install -r requirements-test.txt && python -m pytest -v` |
| Dashboard unit tests: the helper functions | `src/frontend/tests/unit.spec.js` | `cd src/frontend && npm install && npx playwright install chromium && npm test` |
| Dashboard end-to-end tests: a real browser clicks through the flow against a fake API | `src/frontend/tests/e2e.spec.js` | same command as above |

The tests do not call the real agent, OpenAI, Supabase or Google Cloud, so they need no keys and run in seconds. They run automatically on every push and pull request (see `.github/workflows/ci.yml`).

## How the pieces connect

```mermaid
flowchart LR
    A["Browser<br/>index.html + css + js"] -->|/api/...| B["frontend container (src/frontend)<br/>nginx + dashboard files"]
    B --> C["turbo-api container (src/api)<br/>turbo_api.py"]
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
cd src
docker compose up --build
# open http://localhost:8080
```

`secrets/turbo.env` (outside the repository) holds `SUPABASE_URL`, `SUPABASE_KEY` and `OPENAI_API_KEY`.

The dashboard needs the API running. If it cannot reach the API, it shows "Can’t reach the Turbo server" when you upload a model.

## Deploy on Cloud Run

```bash
# API container: build from src/ (it needs the agent's folder and src/api)
cd src
docker build -f api/Dockerfile -t turbo-api .
# push it to Artifact Registry, then:
gcloud run deploy turbo-api --image <region>-docker.pkg.dev/ac215-507918/<repo>/turbo-api \
  --service-account <team service account> \
  --set-secrets SUPABASE_URL=supabase-url:latest,SUPABASE_KEY=supabase-key:latest,OPENAI_API_KEY=openai-api-key:latest

# Frontend container (from src/frontend)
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
