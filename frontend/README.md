# Container A — Frontend UI (Nginx)

## Overview
The frontend component serves as the web interface for **Signalflow**, providing a visual dashboard for interactive monitoring and model maintenance tracking.

The web service:
1. Runs a lightweight Nginx web server (`nginx:alpine`).
2. Serves `Signalflow.html` as the main user interface on port 80.
3. Cleans up default Nginx landing pages upon container build.
4. Containerizes static assets for local deployment and service orchestration.

## Project Structure

| File | Purpose |
| :--- | :--- |
| `Signalflow.html` | Interactive web dashboard user interface |
| `nginx.conf` | Nginx web server configuration |
| `Dockerfile` | Image configuration based on `nginx:alpine` |
| `docker-compose.yml` | Container orchestration and port 80 mapping |

## Running the Container
From the `frontend` folder, start the container:
```bash
docker compose up -d
