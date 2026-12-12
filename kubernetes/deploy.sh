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

echo "=== Configuring environment and secrets ==="

python3 "$SCRIPT_DIR/configure-env.py"

echo "=== Preparing Kubernetes manifests ==="

TEMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TEMP_DIR"' EXIT

# Copy only the non-secret Kubernetes manifests.
cp "$SCRIPT_DIR"/{namespace,service-account,backend-deployment,backend-service,frontend-deployment,frontend-service,kustomization}.yaml \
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
