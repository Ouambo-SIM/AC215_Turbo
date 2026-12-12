#Build stage: Defining base image
FROM python:3.12-slim-bookworm
#ARG variable available during docker build. can be overwritten using --build-arg
ARG DEBIAN_PACKAGES="build-essential"
#Vars available even after container is running. can be overwritten when running image by -e
ENV DEBIAN_FRONTEND=noninteractive
ENV LANG=C.UTF-8
ENV PYTHONUNBUFFERED=1
# ENV UV_LINK_MODE=copy
# ENV UV_PROJECT_ENVIRONMENT=/home/app/.venv
# ENV GOOGLE_APPLICATION_CREDENTIALS=/app/secrets/mega-pipeline.json
#create a single layer : to keep image small
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' \
        /etc/apt/sources.list.d/debian.sources && \
    rm -rf /var/lib/apt/lists/* && \
    apt-get clean && \
    apt-get update -o Acquire::BrokenProxy=true && \
    apt-get install -y --no-install-recommends \
        $DEBIAN_PACKAGES \
        curl \
        gnupg \
        ca-certificates && \
    mkdir -p /usr/share/keyrings && \
    curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg \
        | gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg && \
    echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" \
        > /etc/apt/sources.list.d/google-cloud-sdk.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends google-cloud-cli && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir uv && \
    useradd -ms /bin/bash app -d /home/app -u 1000 && \
    mkdir -p /app && \
    chown app:app /app
    
USER app
RUN mkdir /app/secrets
WORKDIR /app
# Make the training preprocessor importable when loading joblib models ########################################
ENV PYTHONPATH="/app/agentic_monitoring/agent/training"
COPY pyproject.toml uv.lock ./
RUN uv sync
COPY . ./
#enteract with the container

# Start FastAPI on Cloud Run
ENTRYPOINT ["/bin/bash"]

EXPOSE 8080
#local run
CMD ["-c", "source /app/.venv/bin/activate && source /app/secrets/dev_env.txt && exec bash"]
# cloud run
#CMD ["-c", "exec /app/.venv/bin/uvicorn agentic_monitoring.app:app --host 0.0.0.0 --port ${PORT:-8080}"]
