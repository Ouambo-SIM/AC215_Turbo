# Milestone 5: what is prepared vs. what still needs cloud access

This patch is **not a live deployment**. It adds an automated, post-test image release to an **existing** GKE application and opt-in templates for public HTTPS. Nothing creates or destroys a GKE cluster.

## Continuous deployment after a merge to `main`

`.github/workflows/ci.yml` now includes `deploy-gke`, dependent on backend, infrastructure, browser, and image-build checks. It runs on successful `push` to `main` **only after all required GitHub repository variables are set**. The job skips otherwise; a skipped deployment does **not** satisfy the course's live deployment requirement.

Configure these repository-level **Actions variables** (Settings → Secrets and variables → Actions → Variables), using the **existing deployment project and cluster**:

| Variable | Expected content |
| --- | --- |
| `DEPLOY_GCP_PROJECT` | GKE deployment project (not necessarily `ac215-507918`, which is the training project) |
| `DEPLOY_GKE_CLUSTER` | Name of already-provisioned cluster |
| `DEPLOY_GKE_LOCATION` | Cluster zone or region |
| `DEPLOY_ARTIFACT_REGISTRY` | Full existing repository prefix such as `us-central1-docker.pkg.dev/PROJECT/REPOSITORY` (no trailing slash) |
| `DEPLOY_WIF_PROVIDER` | Full GitHub OIDC Workload Identity Provider resource path |
| `DEPLOY_SERVICE_ACCOUNT` | Authorized GitHub deployer service account email |
| `DEPLOY_CLOUD_RUN_REGION` | Region for existing `everfit-agent` Cloud Run job |

The GCP deployer identity must have explicit and limited permission to push images, update the existing `everfit-agent` job, and update Kubernetes deployments. GitHub OIDC federation must trust this repository's `main` branch. Coordinate IAM with the owner: do not store service-account JSON keys in GitHub or the repo.

This workflow **only rolls out images**, updates the existing Cloud Run agent image, and waits for deployments. Initial infrastructure, Kubernetes Secrets and ConfigMaps, Workload Identity and Cloud Run job configuration still require the team's existing deployment procedure `kubernetes/deploy.sh`. Keep the agent/backend image tags aligned. A future full reconciliation pipeline would need secured Pulumi state and a more careful secrets-management design.

To verify cloud delivery: merge a reviewed PR into `main`, see all four CI checks pass, verify `Deploy tested main to existing GKE cluster` actually **ran** (not skipped), confirm both rollout statuses, and test the public app. Observe that current `main` may be force-updated by teammates, so coordinate before merging.

## Public HTTPS using GKE Ingress

The current frontend Service is internal `ClusterIP`. **Do not apply the public templates until the team approves a hostname and the existing cluster/project are known.**

Requirements:

1. Agree on a DNS hostname you control, e.g. `app.example.com`.
2. An authorized admin reserves an **external global static IPv4 address** in the deployment GCP project, then points the hostname's DNS A record to that address.
3. Confirm the cluster's GKE Ingress controller and NEG prerequisites; annotate the **existing frontend Service** for NEGs when needed:
   `kubectl -n turbo annotate service turbo-frontend 'cloud.google.com/neg={"ingress":true}' --overwrite`
4. Render *without applying* the manifests (the script refuses to overwrite an existing output):

   ```bash
   python3 scripts/render_public_access.py --hostname app.example.com \
     --static-ip-name turbo-public-ip --output /tmp/turbo-public.yaml
   ```

5. Review the rendered YAML; once the team agrees, an authorized admin can run `kubectl apply -f /tmp/turbo-public.yaml` against the **verified expected GKE context**.
6. Wait for the certificate to become Active (provisioning may take time), confirm `https://app.example.com` loads and the frontend proxy routes `/api/` correctly, and test login, upload, experiments and approval **after the shared secrets are correct**.
7. Rotate the database password exposed in chat, preserve the existing `EVERFIT_ENCRYPTION_KEY` if the shared DB contains encrypted workspace settings, and test the API's authorization rules before exposing it publicly. The managed certificate avoids storing a TLS private key in the repository.

These templates are not included in the base `kubernetes/kustomization.yaml`; production access is explicitly opt-in.

## Remaining course submission checks

- Capture proof of a successful public Kubernetes deployment and access via HTTPS / QR code.
- Demonstrate scaling up/down (backend HPA 2–4) using `kubernetes/validate.sh` **after checking cost and load-test implications**, save HPA metrics/screenshots.
- Verify a real end-to-end run with Supabase drift data, predicted-vs-observed degradation, model thresholds, and approved model persistence.
- Verify deployment on `main` actually executes in GitHub Actions and inspect the associated rollout.
- Finish the 6-minute video, the AC215 Projects blog PR and cover image, and the self/peer evaluations.

**Do not** run `pulumi up`, `kubernetes/deploy.sh`, any shutdown script, or rotate shared keys without coordinating with the infrastructure/database owner.
