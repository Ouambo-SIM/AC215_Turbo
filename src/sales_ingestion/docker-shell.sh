#!/bin/bash

# exit immediately if a command exits with a non-zero status
set -e

# Define some environment variables
export IMAGE_NAME="data_creation"
export BASE_DIR=$(pwd)


docker build -t "$IMAGE_NAME" -f "$BASE_DIR/Dockerfile" "$BASE_DIR"

# Run Container
docker run --rm --name $IMAGE_NAME -ti \
-v "$BASE_DIR":/data_app \
-v "$BASE_DIR/../../../secrets":/secrets:ro \
-v "$BASE_DIR/../../../AC215 project prediction data":/datasets:ro \
"$IMAGE_NAME"
