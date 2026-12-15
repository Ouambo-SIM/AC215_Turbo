# EverFit.ai — cluster deployment, autoscaling, load testing and shutdown (Phase 5)

Prerequisite: the one-time setup in [EVERFIT_SETUP.md](EVERFIT_SETUP.md) (accounts, app
tables, secrets) and the Pulumi stack configuration in [infrastructure/README.md](../infrastructure/README.md).
Public HTTPS (everfit.ai) is added in Phase 7; until then the dashboard is reached with
`kubectl port-forward`.

## Architecture

```
browser ─► nginx frontend (2 replicas) ─► turbo-api Service (ClusterIP)
                                             └─► backend pods (HPA 2–4, stateless)
                                                    │ sessions: signed cookies
                                                    │ jobs/workspaces: Supabase Postgres (everfit_app)
                                                    └─► Cloud Run Job "everfit-agent": one execution per run
                                                           (EVERFIT_JOB_ID only; reports progress and the
                                                            result to the database; calls the existing
                                                            Cloud Run training job when an experiment trains)
```

- **Backend pods hold no job state.** Killing or scaling down a pod never stops an agent run;
  any replica answers `GET /jobs/{id}`. A run whose execution dies is marked failed after
  `EVERFIT_JOB_STALE_SECONDS` (300 s) instead of appearing to run forever.
- **Limits:** one active run per workspace; `MAX_CONCURRENT_AGENT_RUNS` (default 3) runs across
  all users; each backend pod answers 503 beyond 64 concurrent requests.
- **Secrets:** backend pods receive only `EVERFIT_DATABASE_URL`, `EVERFIT_SESSION_SECRET`,
  `EVERFIT_ENCRYPTION_KEY` and `EVERFIT_AUTHORIZED_EMAILS` (Kubernetes Secret). The OpenAI,
  W&B, database and encryption secrets of the agent job are in Secret Manager. Everything is
  generated from `secrets/turbo.env` by `kubernetes/deploy.sh`; values are never printed.

## Before deploying

1. **Use Supabase's transaction pooler in `secrets/turbo.env`.** Up to 4 backend pods and 3
   agent executions keep up to ~26 database connections; the session pooler of a small
   Supabase project allows about 15. In Supabase: **Connect → Transaction pooler** — same
   host, port **6543**:
   ```
   EVERFIT_DATABASE_URL=postgresql://postgres.<project-ref>:<db-password>@aws-0-<region>.pooler.supabase.com:6543/postgres
   ```
   (Local Docker Compose works with either.)
2. **Re-run [`db/everfit_app_schema.sql`](../db/everfit_app_schema.sql)** in the Supabase SQL
   Editor once. Phase 5 adds two columns to `everfit_app.jobs`; the script adds them only if missing.
3. To let experiments train in the cluster, set `TURBO_EXPERIMENT_ALLOW_TRAINING=1` in
   `secrets/turbo.env` (default `0`: experiments replay `TURBO_EXPERIMENT_REPLAY_RUN_ID`).
4. Optional: `pulumi config set maxNodeCount 2` (default 3, allowed 1–3).

## Deploy

```bash
(cd infrastructure && pulumi up --diff)
```

Build and push the images with a new tag (the agent job uses the backend image), then:

```bash
BACKEND_TAG=v5 FRONTEND_TAG=v5 bash kubernetes/deploy.sh
```

`deploy.sh` now also: syncs the agent secrets to Secret Manager (a version is added only when a
value changed; older versions are destroyed), deploys the `everfit-agent` Cloud Run job, lets
the app service account start it, and runs a **probe execution** (database, encryption key and
agent imports; no agent run, no OpenAI call).

## Validate (read-only)

```bash
bash kubernetes/validate.sh
```

Checks deployments, the HPA (2–4) and its CPU metrics, the PodDisruptionBudget, node-pool
autoscaling, that the backend Service is internal, the agent job and its probe, that backend
pods hold no OpenAI key, and health/readiness/authentication through the frontend.

## Load test and autoscaling demonstration

```bash
bash kubernetes/validate.sh --load 40 300 --pod-restart --wait-scale-down
```

- 40 virtual users for 300 s spread over all active accounts (session tokens are signed locally
  from `secrets/turbo.env`; no passwords typed or printed). Read-only: no agent runs, no OpenAI.
- `--pod-restart` deletes one backend pod halfway through; `--wait-scale-down` waits (up to 8
  minutes) for the HPA to return to 2 replicas.
- Results in `validation-results/<timestamp>/`: `summary.md` (requests, throughput, error rate,
  p50/p95/p99 per endpoint), `load.json`, `hpa.csv` (replicas, CPU %, nodes every 15 s).

`kubectl port-forward` limits throughput; if the HPA does not exceed 2 replicas, raise the users
(e.g. `--load 80 300`) or, after Phase 7, target `https://everfit.ai/api` directly:

```bash
uv run python scripts/load_test.py --base-url https://everfit.ai/api --users 80 --duration 300
```

To demonstrate concurrent **agent runs** (real OpenAI cost, at most `MAX_CONCURRENT_AGENT_RUNS`
at a time), add `--start-jobs --i-understand-this-costs-money` to `scripts/load_test.py`.

Local, cost-free variant (several API processes on a disposable Postgres, simulated agent):

```bash
EVERFIT_LOAD_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/everfit_test bash scripts/load_test_local.sh 3 30 60 4
```

## Shut down after the showcase

```bash
bash kubernetes/shutdown.sh
```

Removes the namespace (and with it any load balancer), the GKE cluster and node pool, the
VPC/subnet and the stack's service accounts and IAM bindings (`pulumi destroy --exclude-protected`).

**Kept:** the Artifact Registry repository and images (protected, `retain_on_delete`), the
`everfit-agent` Cloud Run job definition (no cost when idle), its Secret Manager secrets, the
Supabase project with accounts/workspaces/jobs, all buckets, the Cloud Run training job and the
original reference model. Redeploy later with `pulumi up` and `deploy.sh`; images are reused.

### Optional full cleanup (only if EverFit.ai will not be deployed again)

```bash
gcloud run jobs delete everfit-agent --region=<region> --project=<deployment-project>
```

```bash
for s in everfit-database-url everfit-encryption-key everfit-openai-api-key everfit-wandb-api-key; do gcloud secrets delete "$s" --project=<deployment-project> --quiet; done
```

```bash
cd infrastructure && pulumi state unprotect --all --yes && pulumi destroy --yes
```

The last command removes the Pulumi stack's resources; because the registry is
`retain_on_delete`, delete the repository itself afterwards if wanted:
`gcloud artifacts repositories delete turbo-images --location=<region> --project=<deployment-project>`.
The application tables can be dropped in the Supabase SQL Editor with
`drop schema everfit_app cascade;` (this deletes all accounts and workspaces).

## Approximate costs (us-central1 list prices; verify for your account)

| Item | When | Approximate cost |
|---|---|---|
| GKE cluster management | while the cluster exists | free tier covers one zonal cluster; otherwise ~$0.10/h |
| e2-medium node | 1 always, up to 3 under load | ~$0.034/h each |
| Cloud Run agent run (1 vCPU, 2 GiB) | per evaluation/experiment | ~$0.01–0.03 per 10 min (free tier often covers) |
| Secret Manager | always (4 secrets, 1 version each) | ~$0.24/month |
| Artifact Registry storage | always | ~$0.10/GB-month |
| OpenAI / W&B | per agent run | unchanged from before |

### Shared W&B credential

The monitoring agent and forecasting training job use the same
Google Secret Manager credential: `wandb-api-key:latest`.

The application service account requires Secret Manager Secret
Accessor permission on this specific secret.

When rotating W&B credentials, update this canonical secret.
New Cloud Run executions retrieve the latest version without
requiring an application rebuild.

The legacy `everfit-wandb-api-key` secret should not be removed
until all deployed consumers have been checked.
