#!/usr/bin/env bash
# Validate an EverFit.ai deployment (Phase 5: Cloud Run agent job, HPA, node autoscaling).
#
#   bash kubernetes/validate.sh                       # read-only checks (no cost beyond seconds of Cloud Run)
#   bash kubernetes/validate.sh --load 40 240         # + load test: 40 users for 240 s, HPA/CPU/node CSV
#   bash kubernetes/validate.sh --load 40 240 --pod-restart   # + delete one backend pod mid-test
#   bash kubernetes/validate.sh --load 40 240 --wait-scale-down
#
# Results go to validation-results/<timestamp>/ (git-ignored): summary.md, load.json, hpa.csv.
# The load test is read-only (no agent runs, no OpenAI calls).
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
LOAD_USERS=""; LOAD_SECONDS=""; POD_RESTART=0; WAIT_SCALE_DOWN=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --load) LOAD_USERS="$2"; LOAD_SECONDS="$3"; shift 3 ;;
        --pod-restart) POD_RESTART=1; shift ;;
        --wait-scale-down) WAIT_SCALE_DOWN=1; shift ;;
        *) echo "Unknown option $1"; exit 2 ;;
    esac
done

INFRA_JSON="$(cd "$ROOT/infrastructure" && pulumi stack output --json)"
get_output() { python3 -c 'import json,sys; print(json.load(sys.stdin).get(sys.argv[1], ""))' "$1" <<< "$INFRA_JSON"; }
PROJECT="$(get_output deployment_project)"; REGION="$(get_output region)"
CLUSTER="$(get_output cluster_name)"; LOCATION="$(get_output cluster_location)"
NS="$(get_output kubernetes_namespace)"; NS="${NS:-turbo}"
K=(kubectl --context="gke_${PROJECT}_${LOCATION}_${CLUSTER}" -n "$NS")
OUT="$ROOT/validation-results/$(date +%Y%m%d-%H%M%S)"; mkdir -p "$OUT"
PASS=0; FAIL=0
check() { if eval "$2" >/dev/null 2>&1; then echo "PASS  $1"; PASS=$((PASS+1)); else echo "FAIL  $1"; FAIL=$((FAIL+1)); fi; }

echo "=== Kubernetes objects ==="
check "backend deployment available"      "${K[*]} rollout status deployment/turbo-api --timeout=120s"
check "frontend deployment available"     "${K[*]} rollout status deployment/turbo-frontend --timeout=120s"
check "HPA turbo-api exists (2-4)"        "[[ \$(${K[*]} get hpa turbo-api -o jsonpath='{.spec.minReplicas}-{.spec.maxReplicas}') == 2-4 ]]"
check "HPA reads CPU metrics"             "${K[*]} get hpa turbo-api -o jsonpath='{.status.currentMetrics[0].resource.current.averageUtilization}' | grep -Eq '^[0-9]+$'"
check "at least 2 backend replicas ready" "[[ \$(${K[*]} get deployment turbo-api -o jsonpath='{.status.readyReplicas}') -ge 2 ]]"
check "PodDisruptionBudget exists"        "${K[*]} get pdb turbo-api"
check "backend has no external IP"        "[[ \$(${K[*]} get svc turbo-api -o jsonpath='{.spec.type}') == ClusterIP ]]"
check "node pool autoscaling enabled"     "gcloud container node-pools describe turbo-workers --cluster=$CLUSTER --location=$LOCATION --project=$PROJECT --format='value(autoscaling.enabled)' | grep -qi true"

echo "=== Cloud Run agent job ==="
check "agent job deployed"                "gcloud run jobs describe everfit-agent --project=$PROJECT --region=$REGION"
check "agent probe execution succeeds"    "gcloud run jobs execute everfit-agent --project=$PROJECT --region=$REGION --update-env-vars=EVERFIT_JOB_ID=__probe__ --wait --quiet"
check "backend pods hold no OpenAI key"   "! ${K[*]} get secret turbo-secrets -o jsonpath='{.data}' | grep -q OPENAI_API_KEY"

echo "=== Through the frontend (port-forward) ==="
"${K[@]}" port-forward svc/turbo-frontend 18081:80 >/dev/null 2>&1 &
PF=$!; trap 'kill $PF 2>/dev/null || true; [[ -n "${WATCH:-}" ]] && kill $WATCH 2>/dev/null || true' EXIT
sleep 4
check "GET /api/health"                   "curl -fsS http://127.0.0.1:18081/api/health"
check "GET /api/ready reports configured" "curl -fsS http://127.0.0.1:18081/api/ready | grep -q '\"configured\":true'"
check "unauthenticated /api/auth/me is 401" "[[ \$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18081/api/auth/me) == 401 ]]"

watch_hpa() {   # timestamp, current/desired replicas, CPU %, nodes, ready pods
    echo "time,current_replicas,desired_replicas,cpu_utilization_pct,nodes,ready_backend_pods" > "$OUT/hpa.csv"
    while true; do
        read -r cur des cpu < <("${K[@]}" get hpa turbo-api -o jsonpath='{.status.currentReplicas} {.status.desiredReplicas} {.status.currentMetrics[0].resource.current.averageUtilization}' 2>/dev/null || echo "- - -")
        nodes=$(kubectl --context="gke_${PROJECT}_${LOCATION}_${CLUSTER}" get nodes --no-headers 2>/dev/null | wc -l)
        ready=$("${K[@]}" get deployment turbo-api -o jsonpath='{.status.readyReplicas}' 2>/dev/null)
        echo "$(date +%H:%M:%S),${cur},${des},${cpu:-},${nodes},${ready:-0}" >> "$OUT/hpa.csv"
        sleep 15
    done
}

if [[ -n "$LOAD_USERS" ]]; then
    echo "=== Load test: $LOAD_USERS users for $LOAD_SECONDS s (read-only) ==="
    watch_hpa & WATCH=$!
    if [[ "$POD_RESTART" == 1 ]]; then
        ( sleep $((LOAD_SECONDS / 2)); pod=$("${K[@]}" get pods -l app=turbo-api -o jsonpath='{.items[0].metadata.name}');
          echo "Deleting backend pod $pod mid-test"; "${K[@]}" delete pod "$pod" --wait=false ) &
    fi
    (cd "$ROOT" && uv run --locked python scripts/load_test.py --base-url http://127.0.0.1:18081/api \
        --users "$LOAD_USERS" --duration "$LOAD_SECONDS" --json-out "$OUT/load.json") | tee "$OUT/summary.md" || true
    if [[ "$WAIT_SCALE_DOWN" == 1 ]]; then
        echo "Waiting up to 8 minutes for scale-down to 2 replicas..."
        for _ in $(seq 1 32); do
            [[ $("${K[@]}" get hpa turbo-api -o jsonpath='{.status.currentReplicas}') -le 2 ]] && break
            sleep 15
        done
    fi
    kill $WATCH 2>/dev/null || true; WATCH=""
    max=$(tail -n +2 "$OUT/hpa.csv" | cut -d, -f2 | grep -E '^[0-9]+$' | sort -n | tail -1)
    nodes=$(tail -n +2 "$OUT/hpa.csv" | cut -d, -f5 | sort -n | tail -1)
    echo "Observed: max backend replicas ${max:-?}, max nodes ${nodes:-?} (details: $OUT/hpa.csv)" | tee -a "$OUT/summary.md"
    check "HPA scaled above 2 replicas under load" "[[ \"${max:-0}\" -gt 2 ]]"
    check "backend healthy after the test"   "curl -fsS http://127.0.0.1:18081/api/health"
fi

echo "=== $PASS passed, $FAIL failed. Results: $OUT ==="
[[ "$FAIL" == 0 ]]
