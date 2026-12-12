#!/usr/bin/env bash
# Shut down the EverFit.ai showcase infrastructure that costs money while it exists.
#
#   bash kubernetes/shutdown.sh            # asks for confirmation
#   bash kubernetes/shutdown.sh --yes      # no prompt
#
# REMOVES (billed while they exist): the Kubernetes namespace and everything in it
# (Services, and the load balancer once an Ingress is added), the GKE cluster and its
# node pool, the VPC/subnet, and the stack's service accounts and IAM bindings.
#
# KEEPS (no compute cost): the Artifact Registry repository and its images (protected in
# Pulumi), the Cloud Run agent job definition (idle jobs cost nothing), its Secret Manager
# secrets (~$0.06 per secret per month), the Supabase project and its tables (accounts,
# workspaces, jobs), the training and artifact buckets, the Cloud Run training job and the
# original reference model. See docs/EVERFIT_DEPLOYMENT.md for the optional full cleanup.
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INFRA_DIR="${SCRIPT_DIR}/../infrastructure"
ASSUME_YES="${1:-}"

INFRA_JSON="$(cd "$INFRA_DIR" && pulumi stack output --json)"
get_output() {
    python3 -c 'import json,sys; print(json.load(sys.stdin).get(sys.argv[1], ""))' "$1" <<< "$INFRA_JSON"
}
PROJECT="$(get_output deployment_project)"
CLUSTER="$(get_output cluster_name)"
LOCATION="$(get_output cluster_location)"
REGION="$(get_output region)"
NAMESPACE="$(get_output kubernetes_namespace)"
NAMESPACE="${NAMESPACE:-turbo}"

if [[ -z "$PROJECT" || -z "$CLUSTER" ]]; then
    echo "No deployed stack outputs found; nothing to shut down."
    exit 0
fi

echo "This removes cluster '$CLUSTER' ($LOCATION) in project '$PROJECT' and its networking."
echo "Artifact Registry, Secret Manager secrets, Supabase data, buckets and training resources are kept."
if [[ "$ASSUME_YES" != "--yes" ]]; then
    read -r -p "Type the project id ($PROJECT) to continue: " answer
    [[ "$answer" == "$PROJECT" ]] || { echo "Cancelled."; exit 1; }
fi

echo "=== Agent runs still in progress (they finish on their own in Cloud Run) ==="
gcloud run jobs executions list --job=everfit-agent --project="$PROJECT" --region="$REGION" \
    --filter="status.completionTime:None" --format="value(name)" 2>/dev/null || true

echo "=== Deleting Kubernetes resources (releases Service/Ingress load balancers) ==="
if gcloud container clusters describe "$CLUSTER" --location="$LOCATION" --project="$PROJECT" >/dev/null 2>&1; then
    gcloud container clusters get-credentials "$CLUSTER" --location="$LOCATION" --project="$PROJECT"
    CONTEXT="gke_${PROJECT}_${LOCATION}_${CLUSTER}"
    kubectl --context="$CONTEXT" delete namespace "$NAMESPACE" --ignore-not-found --wait=true --timeout=300s \
        || echo "WARNING: namespace deletion did not finish; continuing."
else
    echo "Cluster not found; skipping Kubernetes cleanup."
fi

echo "=== Destroying temporary infrastructure (Artifact Registry is kept) ==="
cd "$INFRA_DIR"
# The cluster and node pool are protected against accidental replacement during `pulumi up`;
# remove that protection for them only. The registry stays protected and is skipped.
while read -r urn; do
    [[ -n "$urn" ]] && pulumi state unprotect "$urn" --yes >/dev/null
done < <(pulumi stack export | python3 -c '
import json, sys
for r in json.load(sys.stdin).get("deployment", {}).get("resources", []) or []:
    if r.get("type") in ("gcp:container/cluster:Cluster", "gcp:container/nodePool:NodePool") and r.get("protect"):
        print(r["urn"])
')
pulumi destroy --exclude-protected --yes

echo "=== Shutdown complete ==="
echo "Kept: Artifact Registry images, Cloud Run agent job (idle), Secret Manager secrets,"
echo "Supabase accounts/workspaces/jobs, buckets, training job, original reference model."
echo "Redeploy with: (cd infrastructure && pulumi up) then bash kubernetes/deploy.sh"
