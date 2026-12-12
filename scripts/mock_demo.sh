#!/usr/bin/env bash
# Credential-free simulated dashboard demo: does not run real FastAPI or agent.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
COMPOSE=src/app/docker-compose.demo.yml
PORT="${TURBO_MOCK_PORT:-8081}"
command -v docker >/dev/null || { echo "Docker is required" >&2; exit 2; }
command -v python3 >/dev/null || { echo "Python 3 is required" >&2; exit 2; }

echo "=== Start simulated UI/API in Docker (no cloud credentials) ==="
docker compose -f "$COMPOSE" up --build -d --wait
docker compose -f "$COMPOSE" ps
python3 - "$PORT" <<'PYDEMO'
import json,sys,urllib.request
url=f'http://127.0.0.1:{sys.argv[1]}/api/health'
with urllib.request.urlopen(url, timeout=10) as response:
    print('Mock API health:',json.load(response))
PYDEMO
echo "Open http://127.0.0.1:${PORT}"
echo "WARNING: SIMULATED API; no real model inference, cloud calls or training."
echo "Stop with: docker compose -f $COMPOSE down"
