#!/usr/bin/env bash
# Read-only local integration demo. Never uploads or approves a model.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
COMPOSE=src/frontend.M4/src/docker-compose.integration.yml
PORT="${TURBO_PORT:-8080}"

command -v docker >/dev/null || { echo "Docker CLI not installed" >&2; exit 2; }
command -v python3 >/dev/null || { echo "Python 3 not installed" >&2; exit 2; }
python3 scripts/ms4_product_doctor.py

echo "=== Start and health-check integrated Docker Compose ==="
docker compose -f "$COMPOSE" up --build -d --wait
docker compose -f "$COMPOSE" ps

echo "=== Verify nginx-to-FastAPI connectivity ==="
python3 scripts/ms4_smoke_test.py --base "http://127.0.0.1:${PORT}/api"
echo "=== Open http://127.0.0.1:${PORT} in a browser ==="
echo "=== Shutdown when done: docker compose -f $COMPOSE down ==="
