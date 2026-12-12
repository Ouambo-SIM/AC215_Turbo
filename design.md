# Turbo — System Design

This document describes how the Turbo application is designed: what the user sees, how the pieces fit together, how data moves through the system, and how the code is organized.

**Turbo** helps a small retailer keep a demand-forecasting model healthy after deployment. A person uploads a model, a monitoring agent investigates it, the person can run an experiment with a candidate model, and then **a person decides** whether to replace the production model. The agent never deploys a model on its own.

## 1. Goals and design principles

| Principle | What it means in the design |
|---|---|
| **Human in the loop** | Only an explicit *Approve* click can replace the production model. The agent only recommends. |
| **Simple for the user** | One screen, five steps, always visible in a left stepper. |
| **Long work does not block the page** | The agent takes minutes, so the API answers at once with a job id and the dashboard polls for the result. |
| **Loosely coupled components** | The dashboard only knows the API. The API only knows the agent's output file. Each part can be tested with a fake of the next one. |
| **Local-demo safeguards** | Upload type and size are checked, agent jobs run one at a time, and decisions are logged. Serialized model files must only come from trusted sources; promotion is not independently gated on verified metric comparison. |

## 2. User interface and user flow

The design started as the MS1/MS2 mockup (a single `Turbo.html` with sample data), later split into `index.html`, `css/` and `js/`, and is now connected to the real agent through the API.

The left sidebar is a stepper: **Upload model → Evaluate → Experiment → Decide → Final result.**

| Step | Screen | User action | System behavior |
|---|---|---|---|
| 1 | Start | Clicks **Upload model** | Nothing yet; the recommendation panel is empty. |
| 2 | Upload window | Drops a `.joblib` / `.pkl` file (max 150 MB) and clicks **Upload and evaluate** | The page checks type and size before sending. |
| 3 | Evaluating | Waits | The API saves the model as the production baseline and runs the agent. A notice shows elapsed time. |
| 4 | Dashboard | Reads the result, clicks **Start experiment** | Shows model version, incident, findings by severity, summary and the agent's recommendation. |
| 5 | Experiment running | Waits | The API runs the agent again to train and compare a candidate model. |
| 6 | Experiment results | Clicks **Approve**, **Not approve** or **Re-run experiment** | Production vs candidate metrics (green = candidate better, red = worse). If the experiment fails, *Approve* is disabled. |
| 7 | Final result | Can download the report | Shows which model is in production. |

### Screens

**1. Start**

![Start](src/app/frontend/screenshots/1_start.png)

**2. Upload the model**

![Upload window](src/app/frontend/screenshots/2_upload.png)

**3. Evaluating**

![Evaluating](src/app/frontend/screenshots/3_evaluating.png)

**4. Dashboard and recommendation**

![Dashboard](src/app/frontend/screenshots/4_dashboard.png)

**5. Experiment running**

![Experiment running](src/app/frontend/screenshots/5_experiment_running.png)

**6. Experiment results and decision**

![Experiment results](src/app/frontend/screenshots/6_experiment_result.png)

**7. Final result**

![Final result](src/app/frontend/screenshots/7_final.png)

*The screenshots show the dashboard with an example agent response based on a real run (drift in `month` and `event_name_1`, MAE up 8.75 %). The experiment numbers are illustrative.*

## 3. Architecture

```mermaid
flowchart LR
    U([User]) --> FE

    subgraph Docker Compose
        FE["Frontend container<br/>nginx + dashboard<br/>(HTML / CSS / JS)"]
        API["Turbo API container<br/>FastAPI (turbo_api.py)"]
        FE -- "/api/* (proxy)" --> API
    end

    API -- "runs" --> AG["Monitoring agent<br/>(OpenAI Agents SDK)<br/>subprocess or Cloud Run service"]
    AG -- "reads sales_records" --> SB[(Supabase)]
    AG -- "calls LLM" --> OAI[OpenAI]
    AG -. "candidate training" .-> TR["Cloud Run training job<br/>(W&B tracking)"]
    AG -- "writes agent_decision.json" --> ART[("artifacts/<br/>local + GCS bucket")]
    API <-- "registry, models, decisions" --> ART
```

| Component | Technology | Responsibility |
|---|---|---|
| **Frontend** | Static HTML/CSS/JS served by nginx | The five-step interface; talks only to `/api/`. |
| **nginx** | nginx:alpine | Serves the page and forwards every `/api/` request to the API (same origin for the browser, so no CORS). Allows uploads up to 150 MB. |
| **Turbo API** | FastAPI, Python | Validates uploads, starts and tracks jobs, keeps the model registry, records decisions. |
| **Monitoring agent** | OpenAI Agents SDK | Investigates data quality and drift, evaluates candidates, writes a structured recommendation. Runs as a subprocess (`python -m agentic_monitoring.main`) or, if `AGENT_URL` is set, as a separate Cloud Run service (`POST /run`). |
| **Supabase** | Postgres | Source of the sales records. |
| **Storage** | Local `artifacts/` folder, optionally synced to a GCS bucket | Production model, registry, agent decisions, human decisions. |
| **Training job** | Cloud Run job + Weights & Biases | Trains and tunes candidate models. |

### Key design decisions

- **Asynchronous jobs.** `POST /evaluations` and `POST /experiments` return `{"job_id": ...}` immediately. The dashboard polls `GET /jobs/{id}` every 3 seconds. This avoids browser and proxy timeouts on runs that take minutes.
- **One agent run at a time.** A second request while one is running gets `409`, which protects the shared data and the cost of LLM calls.
- **The agent's output file is the contract.** The API reads `artifacts/<incident_id>/agent_decision.json` and returns it unchanged, so the agent and the API can change independently as long as that file keeps its shape.
- **Two ways to run the agent.** A subprocess is the simplest for a laptop demo; a separate Cloud Run service (`AGENT_URL`) lets the agent scale and deploy on its own.
- **Shared state in GCS.** Before each run the API pulls the production model and registry from the bucket, and after each run or decision it uploads the new files, so teammates and Cloud Run see the same state. Without a bucket everything stays local.

## 4. Data flow

```mermaid
flowchart TD
    A["Model file<br/>.joblib / .pkl"] -->|upload| B["production_latest<br/>(baseline model)"]
    S[(Supabase<br/>sales_records)] --> G
    B --> G["Agent: data checks,<br/>drift, error analysis"]
    G --> D["agent_decision.json<br/>(findings, recommendation)"]
    D -->|"GET /jobs/{id}"| UI["Dashboard"]
    UI -->|"Start experiment"| E["Agent runs candidate<br/>experiment"]
    E --> C["Candidate model<br/>training_result.joblib"]
    C --> UI
    UI -->|"Approve"| P["Candidate copied over<br/>production_latest"]
    UI -->|"Reject"| K["Production model kept"]
    P --> R[("registry.json<br/>+ human_decision.json")]
    K --> R
```

What is stored and where:

| Data | Location | Written by |
|---|---|---|
| Production model | `artifacts/production_latest/` (and GCS) | Upload, or an *Approve* decision |
| Previous production model (backup) | Same folder, before each overwrite | API |
| Registry (production version and history of events) | `artifacts/registry.json` | API |
| Agent result | `artifacts/<incident_id>/agent_decision.json` | Agent / API |
| Candidate model | `artifacts/<incident_id>/<experiment_id>/training_result.joblib` | Agent or training job |
| Human decision | `artifacts/<incident_id>/human_decision.json` | API |
| Job status | In memory in the API (`JOBS`) | API |

## 5. Sequence diagram — main user flow

```mermaid
sequenceDiagram
    actor User
    participant FE as Dashboard
    participant API as Turbo API
    participant AG as Monitoring agent
    participant ST as Storage (GCS / local)

    User->>FE: Choose model file, click "Upload and evaluate"
    FE->>API: POST /models/upload (file)
    API->>ST: Save production_latest, update registry
    API-->>FE: {model_version, model_uri}
    FE->>API: POST /evaluations
    API-->>FE: {job_id}
    API->>AG: Run agent (background thread)
    loop every 3 s
        FE->>API: GET /jobs/{job_id}
        API-->>FE: {status: running}
    end
    AG->>ST: Write agent_decision.json
    AG-->>API: Decision JSON
    FE->>API: GET /jobs/{job_id}
    API-->>FE: {status: done, result}
    FE-->>User: Findings and recommendation

    User->>FE: Click "Start experiment"
    FE->>API: POST /experiments
    API-->>FE: {job_id}
    Note over FE,AG: Same polling loop as above
    FE-->>User: Production vs candidate metrics

    alt User approves
        User->>FE: Approve
        FE->>API: POST /decisions {decision: approve, ...}
        API->>ST: Copy candidate to production_latest, log decision
        API-->>FE: {production_model_version, model_promoted: true}
    else User rejects
        User->>FE: Not approve
        FE->>API: POST /decisions {decision: reject, ...}
        API->>ST: Log decision only
        API-->>FE: {model_promoted: false}
    end
    FE-->>User: Final result
```

## 6. API contract

The browser calls these through nginx as `/api/<path>`. The API itself serves the paths below.

| Method | Path | Request | Success response | Errors |
|---|---|---|---|---|
| `GET` | `/health` | – | `{"status": "ok", "storage": "local" \| "gs://bucket/prefix"}` | – |
| `POST` | `/models/upload` | `multipart/form-data`, field `file` (`.joblib` or `.pkl`, max 150 MB) | `{"model_version": "production_latest", "model_uri": "..."}` | `400` wrong extension or no file; `413` file too large |
| `POST` | `/evaluations` | JSON body (optional) | `{"job_id": "..."}` | `409` an agent run is already in progress |
| `POST` | `/experiments` | JSON body (optional, e.g. `incident_id`) | `{"job_id": "..."}` | `409` an agent run is already in progress |
| `GET` | `/jobs/{job_id}` | – | `{"job_id", "kind", "status": "running" \| "done" \| "error", "started_at", "finished_at"?, "result"?, "error"?}` | `404` unknown job |
| `POST` | `/decisions` | `{"decision": "approve" \| "reject", "incident_id"?, "experiment_id"?}` | `{"production_model_version", "decision", "model_promoted"}` | `400` invalid decision |

**Job statuses**

| Status | Meaning | Extra fields |
|---|---|---|
| `running` | The agent is working | `started_at` |
| `done` | Finished | `result` = the agent's decision JSON, `finished_at` |
| `error` | Failed or timed out (default limit 900 s) | `error` message, `finished_at` |

**The agent's decision (`result`)** includes the incident id, findings with severity, a summary, a recommendation (action, rationale, expected benefit, risks, whether approval is needed) and, after an experiment, a list of experiments with their metrics.

**Agent service** (optional, when `AGENT_URL` is set): `GET /health` and `POST /run`, which returns the same decision JSON.

**Configuration (environment variables)**

| Variable | Purpose |
|---|---|
| `SUPABASE_URL`, `SUPABASE_KEY` | Sales data |
| `OPENAI_API_KEY` | Agent's language model |
| `GS_BUCKET`, `GCS_PREFIX` | Shared storage (empty bucket = local only) |
| `AGENT_URL` | Use a deployed agent service instead of a subprocess |
| `AGENT_TIMEOUT_SECONDS` | Agent time limit (default 900) |
| `API_UPSTREAM` (frontend) | Where nginx forwards `/api/` |

Secrets should never be committed. For local Compose integration, a private `secrets/turbo.env` file and host Google ADC credentials are currently required.

## 7. Code organization

The repository separates ingestion, preprocessing, agent, training, API, frontend, and tests. The API and dashboard are implemented under `src/app/`.

```text
.
├── README.md
├── design.md
├── pyproject.toml  uv.lock      # locked shared Python test environment
├── .github/workflows/ci.yml
├── justfile  pytest.ini  .coveragerc  ruff.toml
├── scripts/                    # doctor, smoke test, demo checks
├── tests/
│   ├── unit/
│   └── integration/
└── src/
    ├── sales_ingestion/
    ├── data_processor/
    ├── agentic_model_monitor/
    ├── training/
    └── app/
        ├── api/                 # turbo_api.py and API tests
        ├── frontend/            # index.html, css/, js/, screenshots/
        └── docker-compose.integration.yml
```

The JavaScript dashboard splits API calls, upload flow, rendering, UI state, and helpers across `src/app/frontend/js/`. FastAPI endpoint tests are in `src/app/api/tests/`. Browser tests are under the frontend's Playwright test directory.

## 8. Error handling

| Situation | What happens |
|---|---|
| Wrong file type or file over 150 MB | The page and the API reject it with a clear message. |
| API not reachable | The dashboard shows "Can't reach the Turbo server. Check that the API is running." |
| Agent fails or times out | The job ends with `status: error`; the dashboard shows the message and lets the user retry. |
| Another run is in progress | `409`; the user waits and tries again. |
| Experiment produces no model | *Approve* is disabled; the user can re-run or keep the current model. |
| Unknown or invalid input to `/decisions` | `400` with an explanation; nothing is changed. |

## 9. Security and safety

- Keys and credentials are read from environment variables or a secrets file outside the repository, never committed.
- Uploads accept only `.joblib` and `.pkl` and are size-limited.
- Incident and experiment identifiers are sanitized before they are used in file paths.
- Server-side approval currently checks model existence, not validated metric improvement. Keep the dashboard local and do not approve unknown artifacts.
- Every approval or rejection is written to the registry with a timestamp.
- Tests use fakes and a test bucket, never the shared production bucket.

## 10. Testing

| Level | What is tested |
|---|---|
| Unit | Upload validation, decision parsing, job handling, dashboard helper functions |
| Integration | API ↔ agent hand-off (subprocess and service), error paths |
| System | Full API requests and the dashboard in a real browser against a fake API |

The commands and the CI workflow are described in [`tests/README.md`](tests/README.md).

## 11. Known limitations and future work

- Job status is kept in memory, so jobs are lost if the API restarts.
- Only one agent run can be active at a time.
- The training and data-processor handoffs are not fully automated end to end.
- The interface has no user accounts; anyone who can reach the dashboard can approve a model.
