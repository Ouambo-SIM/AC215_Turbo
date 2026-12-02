# Turbo Milestone 4 — local product integration

This patch uses the latest `integration/ms4-combined` snapshot. It preserves the team's existing seven-screen frontend, FastAPI routes, monitoring agent, Supabase Data Processor and external Franck training job. For a simpler local integration run, it packages FastAPI and the monitoring agent into **one API Docker image**, plus the nginx frontend as a second service. It does **not** deploy a new Cloud Run training job.

## A. Install the patch on your integration branch

Download and unpack `Turbo_MS4_Product_Integration.zip` into `~/Downloads`, then from your repository root run:

```bash
cd ~/Agentic-Model-Maintenance
python3 ~/Downloads/Turbo_MS4_Product_Integration/install_integration.py
```

The installer checks branch identity and each changed file's original SHA-256 from the uploaded snapshot. It refuses conflicting edits. Backups go to `.ms4-product-backups/`. Nothing is committed or pushed automatically.

## B. Configure the real credentials (local only; never commit)

```bash
cd ~/Agentic-Model-Maintenance
mkdir -p secrets
cp -n secrets/turbo.env.example secrets/turbo.env
chmod 600 secrets/turbo.env
open -a TextEdit secrets/turbo.env
```

Fill `SUPABASE_URL`, `SUPABASE_KEY`, `OPENAI_API_KEY`, `WANDB_API_KEY`. The default `REFERENCE_MODEL_URI=gs://training_request_bucket/reference_model/model.pkl` must be the **same location** the API writes and the agent reads. `GOOGLE_CLOUD_PROJECT=ac215-507918` and `TRAINING_SERVICE_ACCOUNT=training-runner@ac215-507918.iam.gserviceaccount.com` come from the team's snapshot and must be confirmed. `GS_BUCKET` and `GCS_BUCKET_NAME` can stay empty for a local first run; the **reference model and training job still require GCS**.

Run Google Application Default Credentials login on the **same Mac** that runs Docker, and confirm the JSON file is present:

```bash
gcloud auth application-default login
test -f "$HOME/.config/gcloud/application_default_credentials.json" && echo 'ADC file present'
```

The local code normally impersonates `TRAINING_SERVICE_ACCOUNT`. The authenticated account needs Service Account Token Creator on that principal, plus the impersonated principal needs relevant GCS/Cloud Run permissions. If enabling an artifacts decision bucket, also confirm `ARTIFACTS_PROJECT` and `ARTIFACTS_SERVICE_ACCOUNT` with the team (the ZIP includes an older `apcpmp215` artifacts account). Setting `TURBO_USE_ADC_DIRECT=1` is only correct if the authenticated ADC account itself has direct permissions. No key file needs to be committed.

Optional read-only doctor:

```bash
python3 scripts/ms4_product_doctor.py
```

## C. Build the product

**Use the new Compose file, NOT the existing `docker-compose.yml`.**

```bash
cd ~/Agentic-Model-Maintenance
docker compose -f src/frontend.M4/src/docker-compose.integration.yml config --quiet
docker compose -f src/frontend.M4/src/docker-compose.integration.yml up --build -d
docker compose -f src/frontend.M4/src/docker-compose.integration.yml ps
```

The first image installs the agent's pinned uv dependencies, `python-multipart`, IPython, and Linux OpenMP runtime (`libgomp1`), then copies `data_processor/monitoring_data.py` into its Python import path. nginx serves the existing dashboard and forwards `/api/` to FastAPI. It exposes only `127.0.0.1:8080` by default.

Open: `http://127.0.0.1:8080`

## D. Confirm the API is reachable without changing production

```bash
curl -fsS http://127.0.0.1:8080/api/health
curl -fsS http://127.0.0.1:8080/api/ready
python3 scripts/ms4_smoke_test.py
```

Expected health: `status=ok`. The ready endpoint lists whether local environment variables and the mounted ADC file exist; it **does not** verify permissions on remote GCS, the Cloud Run training job, Supabase, OpenAI, or W&B. Doctor and default smoke test never upload a model or call paid APIs.

## E. Run a real monitoring evaluation

**Coordinate with teammates first. Uploading replaces the reference model in GCS. Only upload a trusted, compatible `.joblib` or `.pkl` model produced by your team. Never unpickle user-provided files from an untrusted source.** The model must have the preprocessing/feature schema expected by the monitoring DataFrame.

Use the dashboard's **Upload model → Upload and evaluate** flow, or run the guarded CLI with a trusted model:

```bash
python3 scripts/ms4_smoke_test.py --model /ABSOLUTE/PATH/TO/TRUSTED_MODEL.joblib --ack-replace-reference
```

To trigger a real experiment after evaluation (may incur Cloud Run, OpenAI and W&B charges):

```bash
python3 scripts/ms4_smoke_test.py --model /ABSOLUTE/PATH/TO/TRUSTED_MODEL.joblib --ack-replace-reference --experiment
```

Neither command approves a trained candidate automatically. Use the dashboard to inspect metrics and approve/reject. A valid candidate must contain a real GCS `artifact_ref`; the frontend now reads `metric_comparison[]` in the agent's response. Promotion uploads the approved candidate to `REFERENCE_MODEL_URI` (which the next agent run reads) and updates the local registry. The production service has no user authentication; **do not expose port 8080 publicly or treat this as internet-ready**.

## F. Tests

```bash
cd ~/Agentic-Model-Maintenance
source .venv/bin/activate
export PYTHONPATH="$PWD/src:$PWD/src/agentic_model_monitor:$PWD/src/frontend.M4/src/api"
python -m pytest -q
python -m pytest -q tests/integration/test_turbo_product_contract.py
```

Frontend browser tests use the bundled fake API and therefore test UI behavior rather than live cloud processing:

```bash
cd ~/Agentic-Model-Maintenance/src/frontend.M4/src/frontend
npm ci
npx playwright install chromium
npm test
```

## G. Troubleshooting

```bash
cd ~/Agentic-Model-Maintenance
docker compose -f src/frontend.M4/src/docker-compose.integration.yml logs -f turbo-api
docker compose -f src/frontend.M4/src/docker-compose.integration.yml logs -f frontend
docker compose -f src/frontend.M4/src/docker-compose.integration.yml down
```

- `ModuleNotFoundError: data_processor`: wrong Dockerfile/Compose used, or stale image. Use **docker-compose.integration.yml** and rebuild.
- `DefaultCredentialsError`: run ADC login on Mac, confirm the mounted credential file exists; `gcloud auth login` alone isn't enough.
- `403` from service-account impersonation or GCS: verify the precise IAM roles and bucket. Don't disable IAM to make a demo work.
- `reference model could not be loaded`: check `REFERENCE_MODEL_URI`, bucket/object existence, IAM, and compatibility with your own model serialization.
- `Cloud Run` training exception: ask Franck to check `forecasting-training-job` in `us-central1`, the training runner permissions, the GCS training config prefix, and W&B credentials/results.
- `Approve` disabled: a training candidate must have numeric `metric_comparison[]` and `artifact_ref` pointing to an actual GCS model; a recommendation alone is not a trained candidate.
- `404 /api/health`: check nginx `API_UPSTREAM` and container health. Use `docker compose ... ps` and `logs`.
- Port busy: export `TURBO_PORT=8081` before Compose; then use `http://127.0.0.1:8081`.

## H. What's still not guaranteed by this patch

The uploaded branch doesn't include a verified end-to-end execution against your team's current GCS, Supabase, OpenAI, W&B, and Cloud Run setup. In addition, cloud training status extraction in `training_request.py` depends on the precise Cloud Run operation metadata; Franck must confirm a real execution yields `execution_name` and the expected artifact/metrics. The agent uses LLM tool decisions: the experiment stage explicitly requests training, but can still fail or decide no valid experiment is possible. The current in-memory API job tracker is sufficient for a local single-instance demo, not durable/multi-replica production. User auth, rate limits, secure multi-user model storage, and isolated/untrusted model handling are required before public deployment.

The included screenshots cover seven screens from the team's supplied `src/frontend.M4/src/frontend/screenshots/`; **no separate editable Figma wireframe file was supplied**, so visual parity with a different wireframe cannot be certified.

## I. Suggested teammate handoffs

- **Carlita:** confirm API payloads, nginx flow, Playwright e2e including real `metric_comparison`, and UI when an experiment has no artifact.
- **Yoseph:** confirm `MonitoringAgent.investigate(run_mode=...)`, reference-model loading, 128-lag feature selection, and real run in Docker.
- **Franck:** confirm Cloud Run job name/region, training config contract, execution name extraction, W&B retrieval, artifact URI and successful model promotion.
- **You:** verify Data Processor import, shared feature schema, Supabase record availability, CI test suite, and final PR review.

**Commit only after reviewing the diff and testing. Push only to `integration/ms4-combined`.**
