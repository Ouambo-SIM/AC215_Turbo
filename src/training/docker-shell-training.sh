#!/bin/bash

set -e

export IMAGE_NAME=forecasting-trainer



# Build the image based on the Dockerfile
# Build the image for this machine's architecture (Apple silicon, Intel or AMD)
docker build -t $IMAGE_NAME -f Dockerfile .

# Run Container

docker run --rm \
  -e TRAINING_CONFIG_URI="gs://training_request_bucket/training-configs/test-run.json" \
  -e WANDB_API_KEY="$WANDB_API_KEY" \
  -e GOOGLE_CLOUD_PROJECT="ac215-507918" \
  -e GOOGLE_APPLICATION_CREDENTIALS="/app/adc.json" \
  -v "$HOME/.config/gcloud/application_default_credentials.json:/app/adc.json:ro" \
  -v "$(pwd)/sample_preprocessor.py:/app/sample_preprocessor.py:ro" \
  $IMAGE_NAME

