# Turbo — Cloud Infrastructure

## Overview

This directory contains the Infrastructure as Code (IaC) implementation for deploying Turbo on Google Cloud Platform using Pulumi and Python.

The infrastructure is configurable through Pulumi stacks, allowing developers to provision independent deployment environments without modifying the infrastructure source code.

## Architecture

Pulumi provisions and manages:

- Google Cloud API enablement.
- Artifact Registry for frontend and backend Docker images.
- Virtual Private Cloud (VPC) and subnet.
- Google Kubernetes Engine (GKE) cluster.
- Dedicated Kubernetes worker node pool.
- Google service accounts and IAM permissions.
- Workload Identity integration.
- Cross-project access to existing training and monitoring resources.
- Conditional permissions for replacing the active reference model.

The existing Cloud Run training job and storage buckets are external dependencies and are not recreated by this infrastructure.

## Prerequisites

Install the following tools:

- Google Cloud CLI
- GKE authentication plugin
- Pulumi CLI
- Python 3.13
- uv
- Docker
- kubectl

You must have a Google Cloud project with billing enabled and sufficient permissions to provision infrastructure and manage the required IAM bindings.

Authenticate with Google Cloud:

```bash
gcloud auth login
gcloud auth application-default login
```

Install the GKE authentication plugin if necessary:

```bash
gcloud components install gke-gcloud-auth-plugin
```

## Pulumi Setup

From the repository root:

```bash
cd infrastructure
uv sync
pulumi login --local
pulumi stack init <your-stack-name>
```

Each developer should use a separate stack and preferably a separate deployment project.

Retain your Pulumi state and encryption passphrase securely.

## Stack Configuration

Configure the following variables using your own Google Cloud resources.

```bash
pulumi config set gcp:project <deployment-project-id>
pulumi config set gcp:region us-central1

pulumi config set trainingProject <training-project-id>

pulumi config set clusterName turbo-dev
pulumi config set zone us-central1-a

pulumi config set machineType e2-medium
pulumi config set nodeCount 1
pulumi config set maxNodeCount 3        # EverFit.ai node autoscaling (1-3)
pulumi config set diskSizeGb 30

pulumi config set trainingBucket <existing-training-bucket>
pulumi config set artifactsBucket <existing-artifacts-bucket>

pulumi config set trainingJob <existing-training-job>
pulumi config set trainingRegion us-central1

pulumi config set adminCidr <your-public-ip>/32

pulumi config set referenceModelPath reference_model/model.pkl
```

The training bucket must have uniform bucket-level access enabled to support conditional IAM permissions.

Do not modify the access configuration of a shared bucket without coordinating with its owner.

The artifacts bucket and training job must already exist.

## Infrastructure Provisioning

Preview the infrastructure before applying changes:

```bash
pulumi preview --diff
```

Review all proposed creations, updates, replacements and deletions.

Provision the infrastructure:

```bash
pulumi up --diff
```

After successful provisioning, verify idempotency:

```bash
pulumi preview --diff
```

A subsequent preview without configuration changes should report unchanged resources.

Never approve unexpected cluster or node pool replacements.

## EverFit.ai additions (Phase 5)

- The node pool autoscales from 1 to `maxNodeCount` (default 3, guardrail 1–3) e2 nodes.
- `run.googleapis.com` and `secretmanager.googleapis.com` are enabled for the Cloud Run
  agent job, which `kubernetes/deploy.sh` creates with `gcloud` (it uses the image tag of
  each deployment).
- The Artifact Registry repository is `protect`ed and `retain_on_delete`: the showcase
  shutdown (`bash kubernetes/shutdown.sh`, which runs `pulumi destroy --exclude-protected`)
  keeps it and its images. See [docs/EVERFIT_DEPLOYMENT.md](../docs/EVERFIT_DEPLOYMENT.md).
- Offline tests of this program: `uv run --with pytest pytest -q tests`.

## Infrastructure Outputs

Retrieve the provisioned resource information using:

```bash
pulumi stack output
```

These outputs are consumed by the Kubernetes deployment scripts, including:

- Deployment project and training project.
- Cluster name and location.
- Artifact Registry URL.
- Application service account.
- Kubernetes namespace and service account.
- Training and monitoring buckets.
- Reference model URI.
- Training job and region.

## Security

The Kubernetes backend authenticates with Google Cloud through Workload Identity rather than downloaded service account keys.

The frontend does not require Google Cloud credentials.

The backend receives permissions to read and create training objects, manage monitoring artifacts, and access the configured Cloud Run training job.

Additional object-level IAM conditions allow the backend to replace the active reference model without granting deletion permissions across the entire training bucket.

The cluster and worker node pool are protected against accidental Pulumi deletion or replacement.

## Cost Management

The development configuration uses:

- One zonal GKE cluster.
- One e2-medium worker.
- A 30 GB standard persistent disk.
- Internal ClusterIP application services.

No public application load balancer is provisioned.

Configure a Google Cloud billing budget before provisioning infrastructure. Budget alerts are notifications, not hard spending limits.

Additional charges may arise from cluster management, compute, disks, external IP addresses, logging, monitoring, image storage and external APIs.

## Infrastructure Cleanup

Coordinate with teammates before destroying any shared deployment environment.

Ensure important application artifacts and model files have been preserved.

From the infrastructure directory:

```bash
pulumi stack
pulumi stack --show-urns
```

Confirm that the selected stack belongs to the intended development environment.

The cluster and node pool are protected. Remove protection from those specific resources using their actual URNs:

```bash
pulumi state unprotect '<cluster-urn>'
pulumi state unprotect '<node-pool-urn>'
```

Then run:

```bash
pulumi destroy
```

Review the proposed deletions before confirming.

Destroying the stack removes the managed cluster, worker pool, networking, Artifact Registry and managed IAM permissions. Images stored in the managed registry may also be deleted.

Existing external training buckets, monitoring buckets and Cloud Run training jobs are not managed as resources by this stack.

Verify that billable resources have been removed:

```bash
gcloud container clusters list --project=<deployment-project-id>
gcloud compute instances list --project=<deployment-project-id>
gcloud compute disks list --project=<deployment-project-id>
gcloud artifacts repositories list --project=<deployment-project-id>
```

## Validation

The infrastructure has been tested for:

- Successful GKE provisioning.
- Workload Identity authentication.
- Cross-project storage access.
- Reference model replacement.
- Infrastructure idempotency.
- Kubernetes application recovery following cluster recreation.

See `../kubernetes/README.md` for application deployment instructions.
