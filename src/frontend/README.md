# Container A — Frontend UI (Nginx)

## Overview

The frontend component serves as the web interface for **Signalflow**.

It provides a lightweight dashboard for model monitoring and model-maintenance workflows.

The frontend container:

1. Uses `nginx:alpine`.
2. Serves `Signalflow.html` as the main web interface.
3. Exposes the application on port 80 inside the container.
4. Packages the static frontend files for reproducible local deployment.
5. Can be started independently or through Docker Compose.

## Project Structure

| File | Purpose |
|---|---|
| `Signalflow.html` | Main Signalflow dashboard interface |
| `nginx.conf` | Nginx web server configuration |
| `Dockerfile` | Builds the frontend container |
| `docker-compose.yml` | Starts the frontend container and maps ports |

## Build the Container

From the repository root:

```bash
docker build \
  -t signalflow-frontend \
  -f src/frontend/Dockerfile \
  src/frontend