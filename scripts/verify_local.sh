#!/usr/bin/env bash
# Run offline Python and browser test suites from the repository root.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
command -v uv >/dev/null || { echo "uv is required" >&2; exit 2; }
command -v just >/dev/null || { echo "just is required" >&2; exit 2; }
command -v npm >/dev/null || { echo "npm is required" >&2; exit 2; }
uv sync --locked --python 3.13
uv run --locked just ci
(
  cd src/app/frontend
  npm ci
  npx playwright install chromium
  npm test
)
echo "Python and frontend checks passed."
