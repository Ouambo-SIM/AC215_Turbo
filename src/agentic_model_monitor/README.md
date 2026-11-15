# Agentic Model Monitor

This directory contains a retail-forecast monitoring and experiment workflow. An OpenAI Agents SDK agent inspects sales data, invokes registered diagnostics, and can train and compare a candidate regression model. Its final recommendation is structured data; the agent does not deploy models.

## What is in this directory

| Path | Purpose |
|---|---|
| [`agentic_monitoring/main.py`](agentic_monitoring/main.py) | Command-line entry point: checks runtime credentials, creates an incident, runs the agent, and writes the final response JSON. |
| [`agentic_monitoring/agent/monitoring_agent.py`](agentic_monitoring/agent/monitoring_agent.py) | Loads the system prompt and skill documents, configures the SDK agent and tools, fetches data, and runs an investigation with shared context. |
| [`agentic_monitoring/agent/prompts/system_prompt.md`](agentic_monitoring/agent/prompts/system_prompt.md) | Defines the agent's role, evidence requirements, workflow expectations, and safety boundaries. |
| [`agentic_monitoring/agent/skills/`](agentic_monitoring/agent/skills/) | Markdown guidance for incident decisions, drift investigation, experiment planning/evaluation, and incident retrieval. These are instructions for the agent, not Python tool implementations. |
| [`agentic_monitoring/agent/schemas/`](agentic_monitoring/agent/schemas/) | Pydantic and dataclass definitions for agent output, experiment specifications, monitoring context, workflow memory, and trained results. |
| [`agentic_monitoring/agent/tools/`](agentic_monitoring/agent/tools/) | Data access, diagnostics, EDA, experiment training/evaluation, memory, and the callable-tool registry. |
| [`Analysis.ipynb`](Analysis.ipynb) | Exploratory notebook for inspecting and prototyping the data workflow. |
| [`agentic_monitoring/agent/tools/utilities.py`](agentic_monitoring/agent/tools/utilities.py) | Synchronous Google Cloud Storage helper for uploading/downloading files, JSON, and DataFrames as CSV. |
| [`pyproject.toml`](pyproject.toml) | Python project metadata and runtime dependencies. |
| [`Dockerfile`](Dockerfile) and [`docker-shell.sh`](docker-shell.sh) | Container image and a convenience script for starting an interactive development shell. |
| `gs://<GCS_BUCKET_NAME>/artifacts/` | Runtime output location for incident responses, memory snapshots, experiments, and model artifacts. |

## Investigation flow

```mermaid
flowchart TD
    A["Run agentic_monitoring.main"] --> B["Read SUPABASE_URL and SUPABASE_KEY"]
    B --> C["MonitoringAgent.investigate"]
    C --> D["Fetch sales_records from Supabase"]
    D --> E["Expand selected sales and price lags"]
    E --> F["Create MonitoringContext"]
    F --> G["SDK agent: prompt + skills + registered tools"]
    G --> H["Profile data"]
    G --> I["Check feature drift"]
    G --> J["Check model degradation when actuals and predictions exist"]
    G --> K["Run EDA or request an experiment when justified"]
    H --> L["Structured AgentResponse"]
    I --> L
    J --> L
    K --> L
    L --> M["gs://<GCS_BUCKET_NAME>/artifacts/<incident_id>/decisions/agent_decision.json"]
```

The entry point creates an incident ID with minute-level timestamp precision and supplies the production model metadata. `get_supabase_data` reads up to 1,000 rows from the `public.sales_records` table and expands up to 56 sales/price lag fields by default. The loaded DataFrame and an initially empty `IncidentMemory` are shared with tools through `MonitoringContext`.

The registered diagnostics include a data profile, feature-distribution drift tests, model-performance comparison, and feature EDA. Feature drift sorts the data by `created_at` and compares the most recent 30 rows with earlier rows: numerical columns use a Kolmogorov–Smirnov test and Wasserstein distance, while categorical columns use a chi-square test. Statistical significance is evidence of distribution change, not by itself a reason to retrain. Model degradation expects actual values and corresponding predictions, and reports MAE, WAPE, bias, and residual-distribution test results.

The agent response uses the `AgentResponse` schema: an executive summary, findings, experiment summaries, optional plot specifications, a recommendation, and evidence references. Tool availability is determined by [`tool_registry.py`](agentic_monitoring/agent/tools/tool_registry.py); instructions in prompts and skills do not make unregistered operations executable.

## Experiment and evaluation flow

```mermaid
flowchart LR
    A["Monitoring evidence"] --> B["get_experiment_policy"]
    B --> C["ExperimentSpec"]
    C --> D["run_experiment"]
    D --> E["train_regression"]
    E --> F["TimeSeriesSplit validation"]
    F --> G["Best candidate pipeline + metrics"]
    G --> H["Save under gs://<GCS_BUCKET_NAME>/artifacts/<incident>/<experiment_id>/"]
    G --> I["evaluate_experiment"]
    I --> J["Compare with production_latest baseline"]
    J --> K["Measured comparison for agent recommendation"]
    K --> L["Human approval required before deployment"]
```

`ExperimentSpec` constrains the experiment type, features, approved transformations, training window, validation strategy, and tuning budget. Training sorts rows by `created_at`, prepares numerical and categorical columns in a scikit-learn pipeline, and uses rolling time-series splits to measure MAE, WAPE, and bias. The selected model is fit on the latest training window and retained as a `TrainingResult`.

`run_experiment` stores the candidate pipeline at `gs://<GCS_BUCKET_NAME>/artifacts/<incident_id>/<experiment_id>/training_result.joblib` and records experiment progress in incident memory in GCS. `evaluate_experiment` loads the `production_latest` baseline and candidate, predicts on the current context data, and returns their metric comparison. The configured policy requires a human approval step for deployment; training completion alone is not evidence that a candidate is better.

## Code reference

### Agent and schemas

| Module | Responsibility |
|---|---|
| [`monitoring_agent.py`](agentic_monitoring/agent/monitoring_agent.py) | Assembles agent instructions from the system prompt and sorted skill files, binds registered tools, creates runtime context, and returns a validated agent response. |
| [`schemas/agent_response_spec.py`](agentic_monitoring/agent/schemas/agent_response_spec.py) | Defines findings, plot references, recommendations, experiment summaries, and the final `AgentResponse`. |
| [`schemas/experiment_spec.py`](agentic_monitoring/agent/schemas/experiment_spec.py) | Defines policy-shaped experiment requests, transformations, hyperparameter candidates, and experiment comparison summaries. |
| [`schemas/memory_spec.py`](agentic_monitoring/agent/schemas/memory_spec.py) | Defines incident workflow stages, statuses, events, and run state. |
| [`schemas/monitoring_context_spec.py`](agentic_monitoring/agent/schemas/monitoring_context_spec.py) | Carries the loaded DataFrame, incident ID, memory, and in-process training results to tools. |
| [`schemas/training_result_spec.py`](agentic_monitoring/agent/schemas/training_result_spec.py) | Holds a fitted sklearn pipeline, validation metrics and folds, chosen alpha, feature order, and transformations. |

### Tools

| Module | Responsibility |
|---|---|
| [`tools/tool_registry.py`](agentic_monitoring/agent/tools/tool_registry.py) | Lists the functions exposed to the SDK agent. |
| [`tools/raw_data.py`](agentic_monitoring/agent/tools/raw_data.py) | Queries Supabase `sales_records`, parses lag-feature JSON, and appends selected sales/price lags to the returned DataFrame. |
| [`tools/data_profile.py`](agentic_monitoring/agent/tools/data_profile.py) | Summarizes row/column counts, types, and missing values. |
| [`tools/drift_detect.py`](agentic_monitoring/agent/tools/drift_detect.py) | Splits data by time and tests feature distribution changes; also compares reference and recent model errors when actual/prediction columns are present. |
| [`tools/EDA.py`](agentic_monitoring/agent/tools/EDA.py) | Computes descriptive statistics, missingness, numeric correlations, target associations, and variance-inflation diagnostics. Reports evidence rather than automatically changing features. |
| [`tools/configs.py`](agentic_monitoring/agent/tools/configs.py) | Returns approved experiment families, feature constraints, training/validation settings, trial limits, and acceptance policy. |
| [`tools/run_experiment.py`](agentic_monitoring/agent/tools/run_experiment.py) | Tracks experiment stages, calls the trainer, retains the result in runtime context, and persists the candidate artifact. |
| [`tools/trainer.py`](agentic_monitoring/agent/tools/trainer.py) | Applies requested feature transformations, builds preprocessing/model pipelines, performs time-series validation, selects hyperparameters, and fits the final model. |
| [`tools/evaluate_experiment.py`](agentic_monitoring/agent/tools/evaluate_experiment.py) | Loads baseline and candidate results, predicts with each model on the supplied data, and computes MAE, WAPE, bias, and relative MAE/WAPE improvements. |
| [`tools/inference.py`](agentic_monitoring/agent/tools/inference.py) | Applies the stored transformations and feature order before generating predictions from a `TrainingResult`. |
| [`tools/training_data.py`](agentic_monitoring/agent/tools/training_data.py) | Provides a separate helper to build a dummy-encoded/scaled training set and return its scaler. |
| [`tools/model_registry.py`](agentic_monitoring/agent/tools/model_registry.py) | Looks up metadata for a specified Weights & Biases model artifact. |
| [`tools/read_memory.py`](agentic_monitoring/agent/tools/read_memory.py) | Exposes the current in-memory incident state as JSON-compatible data to the agent. |
| [`tools/read_training_result.py`](agentic_monitoring/agent/tools/read_training_result.py) | Downloads and loads experiment results from Google Cloud Storage. |
| [`tools/save_memory.py`](agentic_monitoring/agent/tools/save_memory.py) | Reads and writes incident memory JSON under the incident artifact directory; writes use a temporary file followed by replacement. |
| [`tools/save_training_result.py`](agentic_monitoring/agent/tools/save_training_result.py) | Serializes and uploads trained experiment results to Google Cloud Storage. |
| [`tools/session_memory.py`](agentic_monitoring/agent/tools/session_memory.py) | Updates run status and event history, enforcing valid stage transitions. |

### Prompt and skill documents

| Document | Guidance |
|---|---|
| [`prompts/system_prompt.md`](agentic_monitoring/agent/prompts/system_prompt.md) | Role, required investigation discipline, evidence standards, experiment sequence, and decision constraints. |
| [`skills/decision_policy.md`](agentic_monitoring/agent/skills/decision_policy.md) | When to recommend no action, continued monitoring, data repair, experimentation, human review, or escalation. |
| [`skills/drift_investigation.md`](agentic_monitoring/agent/skills/drift_investigation.md) | Evidence-first ordering for profiling and investigating feature drift. |
| [`skills/experiment_planning.md`](agentic_monitoring/agent/skills/experiment_planning.md) | Experiment policy and A → B → C planning/evaluation guidance. |
| [`skills/experiment_evaluation.md`](agentic_monitoring/agent/skills/experiment_evaluation.md) | Comparability, metrics, acceptance, and reporting expectations. |
| [`skills/incident_retrieval.md`](agentic_monitoring/agent/skills/incident_retrieval.md) | Guidance for treating prior incident information as context rather than proof of current conditions. |

## Build and run in a container

From this directory, build and start the container with:

```bash
bash docker-shell.sh
python -m agentic_monitoring.main
```

The script builds the image and starts an interactive container. The command uploads the decision JSON to `gs://<GCS_BUCKET_NAME>/artifacts/<incident_id>/decisions/agent_decision.json`. The script expects the configured secrets and GCS key file under the repository's `secrets/` directory.

## Google Cloud Run Deployment Steps

- Project: `apcpmp215`
- Region: `us-central1`
- Service: `agentic-monitoring`

### 1. Create Cloud Run Service

- Google Cloud Console → Cloud Run → Deploy Container → Service
- Service name: `agentic-monitoring`
- Region: `us-central1`
- Authentication: Require authentication
- Scaling: Automatic, minimum 0, maximum 1

### 2. Create Artifact Registry

- Google Cloud Console → Artifact Registry → Create Repository
- Repository name: `agentic-monitoring`
- Format: Docker
- Region: `us-central1`
- Purpose: Store versioned Docker images for Cloud Run.

### 3. Configure Dockerfile

- Install Python dependencies using `uv`.
- Start FastAPI using Uvicorn.
- Listen on `0.0.0.0` and Cloud Run's `PORT` variable.
- Do not load local `secrets/dev_env.txt` in Cloud Run.

Dockerfile startup:

```dockerfile
ENTRYPOINT ["/bin/bash"]
EXPOSE 8080
CMD ["-c", "exec /app/.venv/bin/uvicorn agentic_monitoring.app:app --host 0.0.0.0 --port ${PORT:-8080}"]
```

### 4. Configure Cloud Run Container

Cloud Run → `agentic-monitoring` → Containers

- Container port: 8080
- Memory: 2 GiB
- CPU: 2
- Concurrency: 1
- Request timeout: 900 seconds
- Container command/arguments: Leave blank to use Dockerfile defaults.

### 5. Configure Environment Variables and IAM

Cloud Run → Containers → Variables & Secrets

Environment variables:

- `GOOGLE_CLOUD_PROJECT=apcpmp215`
- `GCS_BUCKET_NAME=ac215-final-project`
- `SUPABASE_URL=<your-supabase-url>`
- `SUPABASE_KEY=<your-secret>`
- `OPENAI_API_KEY=<your-secret>`

Store sensitive values in Google Secret Manager.

Attach a runtime service account with appropriate permissions:

- Storage Object User: GCS bucket access
- Cloud Run Jobs Executor: Execute training jobs
- Secret Manager Secret Accessor: Read configured secrets

Use Application Default Credentials (ADC):

```python
from google.cloud import storage
client = storage.Client()
```

Do not require a local service account JSON key.

### 6. Build and Deploy Docker Image Remotely

From the directory containing the Dockerfile:

```bash
gcloud builds submit \
  --project=apcpmp215 \
  --region=us-central1 \
  --tag=us-central1-docker.pkg.dev/apcpmp215/agentic-monitoring/drift_detector:v3 \
  .
```

Cloud Build:

1. Uploads project source code to GCS.
2. Builds the Docker image remotely.
3. Pushes the image to Artifact Registry.

Deploy:

- Cloud Run → `agentic-monitoring` → Containers
- Update container image URL to the newly built version.
- Click Redeploy.
- Wait until the revision is Ready.

For future updates, increment the image tag (`v4`, `v5`, etc.).

### 7. Test Cloud Run Using cURL

Set service URL:

```bash
SERVICE_URL="https://agentic-monitoring-692272230803.us-central1.run.app"
```

Health check:

```bash
curl -i "$SERVICE_URL/health" \
  -H "Authorization: Bearer $(gcloud auth print-identity-token)"
```

Expected:

```text
HTTP/2 200
{"status":"healthy"}
```

Execute monitoring agent:

```bash
curl -i -X POST "$SERVICE_URL/run" \
  -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H "Content-Type: application/json"
```

The `/run` endpoint invokes the monitoring agent's `main()` function.

Example successful cURL health check and API call:

![Example cURL calls to the Cloud Run API](cloud-run-curl-example.png)

Cloud Run request logs showing a successful `POST /run`:

![Cloud Run request logs](cloud-run-request-logs.png)

Cloud Run service status:

![Cloud Run service status](cloud-run-service-status.png)

### Deployment Architecture

```text
Local Python Source + Dockerfile
             |
             v
Google Cloud Build
             |
             v
Artifact Registry (Docker Image)
             |
             v
Cloud Run Service (FastAPI, Port 8080)
             |
             v
Monitoring Agent
             |
             +--> OpenAI API
             +--> Supabase
             +--> Google Cloud Storage
             +--> Cloud Run Training Jobs
```

### Deployment Status

- Cloud Build: SUCCESS
- Docker image pushed: SUCCESS
- Cloud Run startup: SUCCESS
- GET `/health`: HTTP 200
- POST `/run`: End-to-end verification pending

## Current implementation boundaries

- The Supabase query is limited to 1,000 rows; the lag expansion uses the first row with parsed lag data to determine available keys.
- Drift findings are statistical signals and do not directly establish business impact or concept drift.
- Experiment evaluation uses the current context data and requires a readable `production_latest` baseline artifact.
- Incident memory starts as a new in-memory object for each invocation. The save/load helpers persist JSON, but the entry point does not restore prior memory automatically.
- Several prompt/skill documents describe desired or future workflow operations. Only functions explicitly included in `MONITORING_TOOLS` are callable by the agent.
- Candidate models are persisted for evaluation; deployment and promotion are outside this package's automated workflow.