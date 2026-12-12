#!/bin/bash

# exit immediately if a command exits with a non-zero status
set -e

# Define environment variables
export IMAGE_NAME="drift_detector"
export BASE_DIR=$(pwd)
export GS_BUCKET="ac215-final-project"
export KEY_FILE_NAME="apcpmp215-136a9c30ca9d.json"
#source "$BASE_DIR/../../../secrets/dev_env.txt"     #commented out since i dont need to run the agent for testing

# Use an isolated Docker configuration for local testing on windows wsl ##########
export DOCKER_CONFIG="/tmp/docker-test-config"

mkdir -p "$DOCKER_CONFIG"

if [ ! -f "$DOCKER_CONFIG/config.json" ]; then
    printf '{}\n' > "$DOCKER_CONFIG/config.json"
fi


#Build Image
docker build -t "$IMAGE_NAME" -f "$BASE_DIR/Dockerfile" "$BASE_DIR"

# -v "$HOME/.config/gcloud/application_default_credentials.json:/app/adc.json" \
# Run Container
docker run --rm --name "$IMAGE_NAME" -ti \
  -v "$BASE_DIR/../../../secrets:/app/secrets" \
  -v "$BASE_DIR/agentic_monitoring:/app/agentic_monitoring" \
  -v "$HOME/.config/gcloud:/home/app/.config/gcloud:ro" \
  -e CLOUDSDK_CONFIG="/home/app/.config/gcloud" \
  -e HOME="/home/app" \
  -e GOOGLE_CLOUD_PROJECT="ac215-507918" \
  -e GCS_BUCKET_NAME="$GS_BUCKET" \
  -e KEY_FILE_NAME="$KEY_FILE_NAME" \
  -e SUPABASE_URL="$SUPABASE_URL" \
  -e SUPABASE_KEY="$SUPABASE_SERVICE_ROLE_KEY" \
  -e OPENAI_API_KEY="$OPENAI_API_KEY" \
  -p 8080:8080 \
  "$IMAGE_NAME" -c 'mkdir -p /tmp/gcloud-config && \
    cp -a /home/app/.config/gcloud/. /tmp/gcloud-config/ && \
    chmod -R u+rwX /tmp/gcloud-config && \
    export CLOUDSDK_CONFIG=/tmp/gcloud-config && \
    source /app/.venv/bin/activate && \
    exec bash'



########### this is a copy of the docker-shell.sh  and it includes mounting of adc file which should not happen in deployment