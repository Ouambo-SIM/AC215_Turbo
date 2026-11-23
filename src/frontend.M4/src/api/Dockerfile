# Turbo API container: the FastAPI bridge (turbo_api.py) + the monitoring agent it runs.
# Separate service from the frontend (src/frontend/). Built from src/ so it can copy
# the agent's code (src/agentic_model_monitor/) without changing that folder:
#   cd src && docker build -f api/Dockerfile -t turbo-api .
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

WORKDIR /app

# 1. The agent's dependencies, exactly as locked in its uv.lock
COPY agentic_model_monitor/pyproject.toml agentic_model_monitor/uv.lock ./
RUN uv sync --locked --no-install-project --no-dev

# 2. The API's own dependencies
RUN uv pip install fastapi==0.115.6 uvicorn==0.34.0 python-multipart==0.0.20 google-cloud-storage==2.19.0

# 3. The code: the agent and the API, side by side in /app
COPY agentic_model_monitor/agentic_monitoring ./agentic_monitoring
COPY agentic_model_monitor/utilities.py ./
COPY api/turbo_api.py ./

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    GOOGLE_CLOUD_PROJECT=ac215-507918 \
    GS_BUCKET=ac215-final-project \
    GCS_PREFIX=agentic_model_monitor/artifacts
EXPOSE 8080

# Keys (SUPABASE_URL, SUPABASE_KEY, OPENAI_API_KEY) come from the environment, never from this file.
CMD ["sh", "-c", "uvicorn turbo_api:app --host 0.0.0.0 --port ${PORT}"]
