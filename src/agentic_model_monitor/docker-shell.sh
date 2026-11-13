#!/bin/bash

# exit immediately if a command exits with a non-zero status
set -e

# Define environment variables
export IMAGE_NAME="drift_detector"
export BASE_DIR=$(pwd)
export GS_BUCKET="ac215-final-project"
export KEY_FILE_NAME="apcpmp215-136a9c30ca9d.json"
source "$BASE_DIR/../../../secrets/dev_env.txt"
#Build Image
docker build -t "$IMAGE_NAME" -f "$BASE_DIR/Dockerfile" "$BASE_DIR"


# Run Container
docker run --rm --name "$IMAGE_NAME" -ti \
  -v "$BASE_DIR/../../../secrets:/app/secrets" \
  -v "$BASE_DIR/agentic_monitoring:/app/agentic_monitoring" \
  -v "/Users/yosephasfaw/.config/gcloud:/home/app/.config/gcloud" \
  -v "/Users/yosephasfaw/.config/gcloud/application_default_credentials.json:/app/adc.json" \
  -e CLOUDSDK_CONFIG="/home/app/.config/gcloud" \
  -e GOOGLE_APPLICATION_CREDENTIALS="/app/adc.json" \
  -e GOOGLE_CLOUD_PROJECT="ac215-507918" \
  -e GCS_BUCKET_NAME="$GS_BUCKET" \
  -e KEY_FILE_NAME="$KEY_FILE_NAME" \
  -e SUPABASE_URL="$SUPABASE_URL" \
  -e SUPABASE_KEY="$SUPABASE_SERVICE_ROLE_KEY" \
  -e OPENAI_API_KEY="$OPENAI_API_KEY" \
  "$IMAGE_NAME"
