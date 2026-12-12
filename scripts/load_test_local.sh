#!/usr/bin/env bash
# Local multi-replica check: several API processes ("replicas") share one DISPOSABLE
# PostgreSQL; temporary @example.edu accounts generate concurrent traffic and start
# simulated agent runs (no LLM, no cloud). Job polls alternate between replicas.
#
#   EVERFIT_LOAD_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/everfit_test \
#       bash scripts/load_test_local.sh [replicas=3] [users=30] [seconds=60] [accounts=4]
#
# Writes validation-results/local-<timestamp>/ (summary.md, load.json, cpu.csv).
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPLICAS="${1:-3}"; USERS="${2:-30}"; SECONDS_="${3:-60}"; ACCOUNTS="${4:-4}"
DB="${EVERFIT_LOAD_DATABASE_URL:?Set EVERFIT_LOAD_DATABASE_URL to a disposable Postgres (or sqlite:///file)}"
case "$DB" in *supabase*) echo "Refusing: use a disposable database, not Supabase."; exit 2 ;; esac
PY="${PYTHON:-python3}"
OUT="$ROOT/validation-results/local-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$OUT"
WORK="$(mktemp -d)"; PIDS=()
cleanup() { for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; rm -rf "$WORK"; }
trap cleanup EXIT

export EVERFIT_DATABASE_URL="$DB"
export EVERFIT_SESSION_SECRET="$("$PY" -c 'import secrets;print(secrets.token_urlsafe(48))')"
export EVERFIT_ENCRYPTION_KEY="$("$PY" -c 'from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())')"
printf 'EVERFIT_DATABASE_URL=%s\nEVERFIT_SESSION_SECRET=%s\n' "$DB" "$EVERFIT_SESSION_SECRET" > "$WORK/env"
export PYTHONPATH="$ROOT/src:$ROOT/src/agentic_model_monitor:$ROOT/src/app/api"

echo "=== Seeding $ACCOUNTS temporary accounts with connected workspaces ==="
"$PY" - "$ACCOUNTS" "$WORK" <<'PYSEED'
import sys
from pathlib import Path
from everfit.store import Store
from everfit.security import encrypt_secret, hash_password
import os
n, work = int(sys.argv[1]), Path(sys.argv[2])
store = Store(os.environ["EVERFIT_DATABASE_URL"])
if store.is_sqlite:
    store.create_all()
model = work / "model.pkl"; model.write_bytes(b"placeholder")
for i in range(1, n + 1):
    user = store.upsert_user(f"loadtest{i}@example.edu", hash_password("load test password " + os.urandom(8).hex()), True)
    store.set_connection(user["id"], url="https://abcdefghijklmnopqrst.supabase.co", table="Drift_Dataset",
                         key_ciphertext=encrypt_secret("not-a-real-key-000000", os.environ["EVERFIT_ENCRYPTION_KEY"]),
                         key_fingerprint="loadtest", key_kind="anon", rows_checked=1000)
    m = store.add_model_version(user["id"], role="original_production", source="demo", uri=str(model))
    store.set_production_model(user["id"], m["id"])
store.dispose()
PYSEED

echo "=== Starting $REPLICAS API replicas (simulated agent runner) ==="
BASES=()
for i in $(seq 1 "$REPLICAS"); do
    port=$((8100 + i))
    ( cd "$ROOT/src/app/api" && AGENT_RUNNER=simulated EVERFIT_ALLOW_SIMULATED_RUNNER=1 \
        EVERFIT_SIMULATED_SECONDS=8 MAX_CONCURRENT_AGENT_RUNS=3 EVERFIT_COOKIE_SECURE=0 \
        ARTIFACTS_DIR="$WORK/artifacts$i" EVERFIT_MODEL_STORE_URI="$WORK/models" \
        exec "$PY" -m uvicorn turbo_api:app --host 127.0.0.1 --port "$port" \
            --limit-concurrency 64 --no-access-log --log-level warning ) &
    PIDS+=($!); BASES+=(--base-url "http://127.0.0.1:$port")
done
for i in $(seq 1 "$REPLICAS"); do
    for _ in $(seq 1 60); do curl -fs "http://127.0.0.1:$((8100 + i))/health" >/dev/null && break; sleep 0.5; done
done

# Instantaneous CPU (% of one core) and memory per replica, from /proc deltas every 2 s.
"$PY" - "$OUT/cpu.csv" "${PIDS[@]}" <<'PYCPU' &
import os, sys, time
out, pids = sys.argv[1], [int(p) for p in sys.argv[2:]]
tick, page = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE")
def ticks(pid):
    with open(f"/proc/{pid}/stat") as f:
        fields = f.read().rsplit(")", 1)[1].split()
    return int(fields[11]) + int(fields[12])
prev = {p: ticks(p) for p in pids}
with open(out, "w") as f:
    f.write("time,replica,cpu_pct,rss_mb\n")
    while True:
        time.sleep(2)
        try:
            for i, p in enumerate(pids, 1):
                now = ticks(p)
                rss = int(open(f"/proc/{p}/statm").read().split()[1]) * page / 2**20
                f.write(f"{time.strftime('%H:%M:%S')},{i},{(now - prev[p]) / tick / 2 * 100:.0f},{rss:.0f}\n")
                prev[p] = now
            f.flush()
        except (FileNotFoundError, ProcessLookupError):
            break
PYCPU
PIDS+=($!)

emails=(); for i in $(seq 1 "$ACCOUNTS"); do emails+=(--email "loadtest$i@example.edu"); done
"$PY" "$ROOT/scripts/load_test.py" "${BASES[@]}" "${emails[@]}" --env-file "$WORK/env" \
    --users "$USERS" --duration "$SECONDS_" --start-jobs --simulated-server --job-timeout 300 \
    --json-out "$OUT/load.json" | tee "$OUT/summary.md"
echo "Per-replica CPU/memory samples: $OUT/cpu.csv"
