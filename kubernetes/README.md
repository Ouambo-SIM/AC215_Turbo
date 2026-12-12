# Turbo — Kubernetes Deployment

## Overview

This directory contains the Kubernetes application deployment configuration for Turbo.

The deployment preserves the existing integrated two-container application architecture:

- Frontend: Nginx web application and reverse proxy.
- Backend: FastAPI and integrated agentic monitoring system.

The existing Cloud Run training backend remains an external service.

## Directory Structure

| File | Purpose |
|---|---|
| namespace.yaml | Application namespace |
| service-account.yaml | Backend Kubernetes service account |
| backend-deployment.yaml | Backend container deployment |
| backend-service.yaml | Internal backend networking |
| frontend-deployment.yaml | Frontend container deployment |
| frontend-service.yaml | Internal frontend networking |
| configure-env.py | Dynamic ConfigMap and Secret generation |
| kustomization.yaml | Kubernetes manifest composition |
| deploy.sh | Automated application deployment |

## Prerequisites

Before deploying:

1. Provision the cloud infrastructure using the Pulumi instructions in `../infrastructure/README.md`.
2. Configure the application environment file.
3. Build and publish the frontend and backend Docker images.
4. Ensure the intended Pulumi stack is selected.

## Application Configuration

The deployment reuses the existing Docker Compose application environment configuration.

The expected environment file is:

```text
AC215_Turbo/secrets/turbo.env
```

This file must remain outside version control.

It can also be a symbolic link to a securely maintained environment file outside the repository.

The environment file should contain the credentials and configuration required by the existing application, including:

- OpenAI API key.
- Supabase URL and credentials.
- Weights & Biases API key and configuration.
- Monitoring model configuration.
- Training service account configuration.

The deployment configuration script separates sensitive credentials from ordinary application configuration.

Sensitive values are stored in a Kubernetes Secret. Non-sensitive settings are stored in a ConfigMap.

Infrastructure-dependent values, including the reference model URI and storage bucket names, are retrieved from Pulumi outputs.

Google Cloud authentication inside the backend uses Workload Identity. Personal Application Default Credentials files are not mounted into the Kubernetes containers.

## Build Docker Images

From the repository root:

```bash
docker build \
  --platform linux/amd64 \
  -t turbo-backend:v1 \
  -f src/app/api/Dockerfile.integrated \
  src
```

Build the frontend:

```bash
docker build \
  --platform linux/amd64 \
  -t turbo-frontend:v1 \
  src/app/frontend
```

The backend build context includes the integrated FastAPI application and agentic monitoring system.

## Publish Docker Images

Retrieve the Artifact Registry URL:

```bash
REGISTRY=$(cd infrastructure && pulumi stack output registry_url)
REGISTRY_HOST="${REGISTRY%%/*}"
```

Authenticate Docker:

```bash
gcloud auth print-access-token | \
  docker login -u oauth2accesstoken \
  --password-stdin "https://${REGISTRY_HOST}"
```

Tag and push the backend:

```bash
docker tag turbo-backend:v1 "${REGISTRY}/backend:v1"
docker push "${REGISTRY}/backend:v1"
```

Tag and push the frontend:

```bash
docker tag turbo-frontend:v1 "${REGISTRY}/frontend:v1"
docker push "${REGISTRY}/frontend:v1"
```

Optionally remove the temporary Docker login:

```bash
docker logout "https://${REGISTRY_HOST}"
```

## Deploy the Application

From the repository root:

```bash
cd kubernetes
bash deploy.sh
```

The deployment script automatically:

1. Retrieves Pulumi infrastructure outputs.
2. Connects to the appropriate GKE cluster.
3. Validates the Kubernetes context.
4. Creates the namespace and Kubernetes service account.
5. Configures Workload Identity.
6. Generates the ConfigMap and Secret.
7. Resolves the frontend and backend Docker image URLs.
8. Renders the Kubernetes manifests using Kustomize.
9. Applies the manifests.
10. Waits for both application deployments to become ready.

The deployment script does not create infrastructure or build Docker images.

## Access the Application

Start port forwarding:

```bash
kubectl port-forward -n turbo svc/turbo-frontend 8081:80
```

Open:

```text
http://localhost:8081
```

The application is running on Google Cloud despite being accessed through localhost.

No public load balancer is required for this development deployment.

## Verify Deployment

```bash
kubectl get pods -n turbo
kubectl get services -n turbo
kubectl get deployments -n turbo
```

Both application pods should report `1/1 Running`.

Verify frontend-to-backend connectivity:

```bash
curl http://localhost:8081/api/health
```

Monitor backend logs:

```bash
kubectl logs -f deployment/turbo-api -n turbo
```

Monitor application and node resource consumption:

```bash
watch -n 3 'kubectl top pods -n turbo; echo; kubectl top nodes'
```

## Resource Configuration

| Container | CPU Request | CPU Limit | Memory Request | Memory Limit |
|---|---:|---:|---:|---:|
| Backend | 150m | 1000m | 512Mi | 1024Mi |
| Frontend | 25m | 100m | 32Mi | 64Mi |

Both deployments initially use one replica and the Recreate deployment strategy.

The current development node is an e2-medium instance.

During functional testing, the highest observed backend resource consumption was approximately 324m CPU and 465Mi memory.

These are sampled measurements from a single-user workload, not production capacity guarantees.

## Model Upload and Evaluation

The existing application uses a single active reference model.

Uploading a trusted model through the dashboard replaces the model at the configured reference model URI.

When using shared training infrastructure, coordinate model replacement with teammates.

Back up the existing reference model before testing uploads.

The deployment defaults to evaluation mode with actual experiment training disabled.

Model upload, evaluation, experiment workflow completion and decision submission have been successfully tested on Kubernetes.

Actual Cloud Run retraining from this Kubernetes deployment has not yet been validated.

## Configuration Updates

Running `deploy.sh` reapplies the application configuration.

However, updating a ConfigMap or Secret does not automatically refresh environment variables inside an existing container.

If application environment values have changed, ensure no jobs are running and explicitly restart the backend:

```bash
kubectl rollout restart deployment/turbo-api -n turbo

kubectl rollout status deployment/turbo-api \
  -n turbo --timeout=300s
```

## CI/CD Integration

The deployment script accepts configurable image tags:

```bash
BACKEND_TAG=v2 FRONTEND_TAG=v2 bash deploy.sh
```

A CI/CD pipeline can build and publish new images, then invoke the deployment script using the corresponding version tags.

Use unique image tags for new builds.

The pipeline must provide access to the intended Pulumi stack outputs, Google Cloud authentication and application credentials.

The existing local Pulumi state backend will require an appropriate state access strategy before deployment from a remote CI/CD runner.

## Autoscaling Integration

The current configuration supports a single backend replica for development.

Before introducing horizontal scaling, consider:

- CPU and memory scheduling capacity.
- Horizontal Pod Autoscaler configuration.
- Cluster autoscaling or additional worker capacity.
- The backend's in-memory job registry.
- Concurrent reference model replacement.
- Persistent and shared application state.

The current worker has limited remaining CPU scheduling capacity despite relatively low actual utilization.

Increasing backend replicas without addressing the shared-state limitations may cause inconsistent job polling and application behavior.

## Known Limitations

- The application currently uses one shared reference model.
- Model uploads must come from trusted sources because pickle and joblib deserialization can execute code.
- The application's `/ready` endpoint checks for a physical credentials file and does not recognize Workload Identity.
- Kubernetes health probes therefore use `/health`.
- Local application artifacts and in-memory jobs are not guaranteed to survive pod replacement.
- Actual Cloud Run retraining requires separate validation.
- The deployment is a private development environment, not a hardened public production service.

## Troubleshooting

Inspect a pod that fails to start:

```bash
kubectl describe pods -n turbo
kubectl get events -n turbo --sort-by=.lastTimestamp
```

Inspect backend logs:

```bash
kubectl logs deployment/turbo-api -n turbo --tail=100
```

Verify the active Kubernetes context:

```bash
kubectl config current-context
```

If an image cannot be pulled, verify its registry URL, version tag and node service account permissions.

If scheduling fails, inspect node resource requests:

```bash
kubectl describe nodes
```

## Security

Never commit:

- Application environment files.
- API credentials.
- Google Cloud credentials.
- Generated Kubernetes Secrets.
- Personal Pulumi stack configurations.
- Pulumi state files.
- Local Python virtual environments.

Infrastructure and application configuration should remain portable across developers.

## Shutdown

Stopping port forwarding does not stop the cloud infrastructure.

To remove only the Kubernetes application:

```bash
kubectl delete namespace turbo
```

This deletes the application resources and temporary local pod state, but does not stop infrastructure billing.

To remove the cloud infrastructure, follow the cleanup instructions in `../infrastructure/README.md`.
