# EverFit.ai: from local Docker to a real public GKE website

**Cloud operations require permission in the team's GCP deployment project** and
can incur charges. This guide does not perform provisioning automatically.
The code is ready for a deployment attempt, **not evidence that a website is live**.

## 0. Verify the latest main has passed CI

```bash
git switch main
git pull --ff-only origin main
bash scripts/verify_local.sh
python3 scripts/check_gke_readiness.py
```

In GitHub **Actions → Turbo CI**, confirm the four verification jobs are green.
If the `Deploy tested main to existing GKE cluster` job is **skipped**, configure
the seven repository Actions variables listed in
[`MS5_DEPLOYMENT_FINISH.md`](MS5_DEPLOYMENT_FINISH.md), using GitHub Workload
Identity Federation rather than service-account JSON keys. A skipped job does
not mean EverFit was deployed.

## 1. Confirm the existing cluster before changing infrastructure

```bash
cd infrastructure
pulumi stack
pulumi stack output
cd ..
gcloud auth list
gcloud config list project
gcloud container clusters list --project YOUR_DEPLOYMENT_PROJECT
```

Use the **deployment project**, which may differ from the training project.
If the cluster does not exist, follow `infrastructure/README.md` with the
project owner. `pulumi up` creates billable resources and must be reviewed;
never run it in the wrong Pulumi stack. Check a budget alert first.

If the team already deployed via `kubernetes/deploy.sh`, check:

```bash
gcloud container clusters get-credentials YOUR_CLUSTER --location YOUR_LOCATION --project YOUR_DEPLOYMENT_PROJECT
kubectl -n turbo get deployments,services,hpa,pods
bash kubernetes/validate.sh
```

If the cluster exists but Kubernetes resources or Cloud Run job are absent,
coordinate image tags/registry with the project owner and run the existing
[`kubernetes/deploy.sh`](../kubernetes/deploy.sh) **after reviewing it**.
This deploy script also touches Cloud Run job settings and secrets; do not
run it without the approved environment and configuration.

## 2. Establish a real HTTPS website

You need a DNS hostname controlled by the team, such as `app.example.com`.
A free DNS subdomain can suffice **if it allows an A record to point at the
load balancer IP**; it does not make the GKE infrastructure free.

Choose a static IP *name*, e.g. `turbo-public-ip`. In the verified deployment
project, reserve an external global IPv4 address **once** (billable if reserved
and left unused):

```bash
gcloud compute addresses create turbo-public-ip \
  --global --ip-version IPV4 --project YOUR_DEPLOYMENT_PROJECT

gcloud compute addresses describe turbo-public-ip \
  --global --project YOUR_DEPLOYMENT_PROJECT \
  --format='value(address)'
```

Point the chosen hostname's **DNS A record** to that displayed address.
Do not publish real credential values or reuse development upload settings.
GKE `ManagedCertificate` requires DNS to point to the public load balancer;
certificate provisioning is not immediate.

Prepare manifests safely (renders only, does **not** publish anything):

```bash
python3 scripts/render_public_access.py \
  --hostname app.example.com \
  --static-ip-name turbo-public-ip \
  --output /tmp/everfit-public-https.yaml
cat /tmp/everfit-public-https.yaml
```

When the backend has HTTPS cookie/security settings, the intended cluster
context is confirmed and the team approves public exposure:

```bash
kubectl -n turbo annotate service turbo-frontend \
  'cloud.google.com/neg={"ingress":true}' --overwrite
kubectl apply -f /tmp/everfit-public-https.yaml
kubectl -n turbo get ingress turbo-public
kubectl -n turbo describe managedcertificate turbo-public-cert
```

Do not publish a service that allows untrusted pickle uploads. In GKE,
`kubernetes/configure-env.py` deliberately disables local-development uploads
and requires secure cookies; verify that production configuration is active.

The certificate must become **Active** before sharing the HTTPS link. Test:

```bash
curl -fSs https://app.example.com/api/health
python3 scripts/check_gke_readiness.py --url https://app.example.com
```

Open the full URL on a different device, sign in, connect Supabase, run Evaluate,
inspect measured prediction degradation, run a saved experiment, verify
candidate-vs-baseline metrics, and download its PDF. Use a disposable workspace
for promotion tests—never overwrite the show's known-good production workspace.

## 3. Prove autoscaling and automatic deployment

In a reviewed cloud window, on the *confirmed cluster*:

```bash
kubectl -n turbo get hpa turbo-api
kubectl -n turbo get deployment turbo-api
bash kubernetes/validate.sh
```

Only with cost/resource approval, run the optional load-test command in
`docs/EVERFIT_DEPLOYMENT.md`. Save HPA replica counts before/during/after,
pod readiness, latency/error rates and screenshots.

After a verified successful `main` push with all seven Actions variables set,
check that the deploy job actually ran, the commit-pinned images rolled out,
and the public site's `/api/health` works. The deploy job does **not**
create the initial cluster, DNS, or load balancer.

## 4. Submit evidence, not just manifests

Capture public HTTPS URL/QR code, a clean model-monitoring screenshot,
comparison and human approval, the full passing CI jobs, actual GKE deployment
rollouts, autoscaling evidence, the six-minute demo video, blog PR/cover image,
and peer/self evaluations per course instructions.

## 5. Avoid unexpected cloud charges

GKE charges for nodes, disks, traffic and load balancing even with cluster-fee
credits. Confirm budget and resource ownership before creation or teardown.
`kubernetes/shutdown.sh` destroys a cluster and related networking; **never
run it on a shared cluster without explicit agreement**.
