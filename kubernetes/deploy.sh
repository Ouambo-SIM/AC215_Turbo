#!/usr/bin/env bash

set -euo pipefail

# Locate project directories.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INFRA_DIR="${SCRIPT_DIR}/../infrastructure"

# Docker image tags can be overridden by CI/CD.
BACKEND_TAG="${BACKEND_TAG:-v1}"
FRONTEND_TAG="${FRONTEND_TAG:-v1}"

echo "=== Retrieving Pulumi infrastructure outputs ==="

INFRA_JSON="$(cd "$INFRA_DIR" && pulumi stack output --json)"

get_output() {
    python3 -c \
        'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' \
        "$1" <<< "$INFRA_JSON"
}

PROJECT="$(get_output deployment_project)"
CLUSTER="$(get_output cluster_name)"
LOCATION="$(get_output cluster_location)"
REGISTRY="$(get_output registry_url)"
APP_SA="$(get_output app_service_account)"
REGION="$(get_output region)"
AGENT_JOB="everfit-agent"
# Cloud Run task timeout must exceed AGENT_TIMEOUT_SECONDS (default 2400 s in turbo.env).
AGENT_TASK_TIMEOUT="${AGENT_TASK_TIMEOUT:-2700s}"
NAMESPACE="$(get_output kubernetes_namespace)"

EXPECTED_CONTEXT="gke_${PROJECT}_${LOCATION}_${CLUSTER}"

echo "=== Connecting to GKE ==="

gcloud container clusters get-credentials "$CLUSTER" \
    --location="$LOCATION" \
    --project="$PROJECT"

CURRENT_CONTEXT="$(kubectl config current-context)"

if [[ "$CURRENT_CONTEXT" != "$EXPECTED_CONTEXT" ]]; then
    echo "ERROR: Incorrect Kubernetes context."
    exit 1
fi

# Explicitly target the verified cluster.
KUBECTL=(kubectl --context="$EXPECTED_CONTEXT")

echo "=== Creating namespace and service account ==="

"${KUBECTL[@]}" apply -f "$SCRIPT_DIR/namespace.yaml"
"${KUBECTL[@]}" apply -f "$SCRIPT_DIR/service-account.yaml"

"${KUBECTL[@]}" annotate serviceaccount turbo-backend \
    -n "$NAMESPACE" \
    "iam.gke.io/gcp-service-account=${APP_SA}" \
    --overwrite

TEMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TEMP_DIR"' EXIT

echo "=== Configuring environment and secrets (from secrets/turbo.env; values not shown) ==="

python3 "$SCRIPT_DIR/configure-env.py" \
    --cloud-run-env-file "$TEMP_DIR/agent-env.yaml" \
    --cloud-run-secrets-file "$TEMP_DIR/agent-secrets.txt" \
    --sync-secret-manager

echo "=== Deploying the Cloud Run agent job ($AGENT_JOB) ==="

# One execution per agent run; the backend passes only EVERFIT_JOB_ID.
gcloud run jobs deploy "$AGENT_JOB" \
    --project="$PROJECT" \
    --region="$REGION" \
    --image="${REGISTRY}/backend:${BACKEND_TAG}" \
    --service-account="$APP_SA" \
    --env-vars-file="$TEMP_DIR/agent-env.yaml" \
    --set-secrets="$(cat "$TEMP_DIR/agent-secrets.txt")" \
    --command=/app/.venv/bin/python \
    --args=-m,agentic_monitoring.job_runner \
    --tasks=1 \
    --max-retries=0 \
    --task-timeout="$AGENT_TASK_TIMEOUT" \
    --cpu=1 \
    --memory=2Gi \
    --quiet

# The backend (as the app service account) may start executions with overrides.
gcloud run jobs add-iam-policy-binding "$AGENT_JOB" \
    --project="$PROJECT" \
    --region="$REGION" \
    --member="serviceAccount:${APP_SA}" \
    --role=roles/run.jobsExecutorWithOverrides \
    --quiet >/dev/null

echo "=== Checking the agent job (database, secrets, imports; no agent run) ==="

gcloud run jobs execute "$AGENT_JOB" \
    --project="$PROJECT" \
    --region="$REGION" \
    --update-env-vars=EVERFIT_JOB_ID=__probe__ \
    --wait \
    --quiet

echo "=== Preparing Kubernetes manifests ==="

# Copy only the non-secret Kubernetes manifests.
cp "$SCRIPT_DIR"/{namespace,service-account,backend-deployment,backend-service,backend-hpa,backend-pdb,frontend-deployment,frontend-service,kustomization}.yaml \
    "$TEMP_DIR/"

# Dynamically configure Docker images.
cat >> "$TEMP_DIR/kustomization.yaml" <<EOF

images:
  - name: turbo-backend
    newName: ${REGISTRY}/backend
    newTag: "${BACKEND_TAG}"
  - name: turbo-frontend
    newName: ${REGISTRY}/frontend
    newTag: "${FRONTEND_TAG}"
EOF

echo "=== Rendering Kubernetes manifests ==="

kubectl kustomize "$TEMP_DIR" > "$TEMP_DIR/rendered.yaml"

if grep -q ':placeholder' "$TEMP_DIR/rendered.yaml"; then
    echo "ERROR: Unresolved image placeholders."
    exit 1
fi

grep 'image:' "$TEMP_DIR/rendered.yaml"

echo "=== Deploying application ==="

"${KUBECTL[@]}" apply -f "$TEMP_DIR/rendered.yaml"

echo "=== Waiting for backend ==="

"${KUBECTL[@]}" rollout status deployment/turbo-api \
    -n "$NAMESPACE" --timeout=300s

echo "=== Waiting for frontend ==="

"${KUBECTL[@]}" rollout status deployment/turbo-frontend \
    -n "$NAMESPACE" --timeout=300s

echo "=== Deployment status ==="

"${KUBECTL[@]}" get pods -n "$NAMESPACE"
"${KUBECTL[@]}" get services -n "$NAMESPACE"

echo "=== Deployment successful ==="

echo "To access the dashboard, run:"
echo "kubectl port-forward -n $NAMESPACE svc/turbo-frontend 8081:80"
