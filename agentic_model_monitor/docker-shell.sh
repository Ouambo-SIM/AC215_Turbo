#!/bin/bash

# exit immediately if a command exits with a non-zero status
set -e

# Define environment variables
export IMAGE_NAME="drift_detector"
export BASE_DIR=$(pwd)
export GS_BUCKET="ac215-final-project"

#Build Image
docker build -t "$IMAGE_NAME" -f "$BASE_DIR/Dockerfile" "$BASE_DIR"

# Run Container
docker run --rm --name $IMAGE_NAME -ti \
-v "$BASE_DIR/../../secrets:/app/secrets" \
-e GS_BUCKET="$GS_BUCKET" \
"$IMAGE_NAME"