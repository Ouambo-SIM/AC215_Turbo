#!/bin/bash

# exit immediately if a command exits with a non-zero status
set -e

# Define environment variables
export IMAGE_NAME="drift_detector"
export BASE_DIR=$(pwd)
export GS_BUCKET="ac215-final-project"
export KEY_FILE_NAME="apcpmp215-136a9c30ca9d.json"
export SUPABASE_URL=https://zezfoedrdnqgvlrilvpk.supabase.co
export SUPABASE_KEY=sb_publishable_gEP58bveGhpUpILCG9H-Lw_nr-7S8mz
#Build Image
docker build -t "$IMAGE_NAME" -f "$BASE_DIR/Dockerfile" "$BASE_DIR"

# Run Container
docker run --rm --name $IMAGE_NAME -ti \
-v "$BASE_DIR/../../../secrets:/app/secrets" \
-e GS_BUCKET="$GS_BUCKET" \
-e KEY_FILE_NAME="$KEY_FILE_NAME" \
"$IMAGE_NAME"