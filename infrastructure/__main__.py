"""A Python Pulumi program"""

import pulumi
import pulumi_gcp as gcp

# ----------------------------------------
# 1. Configuration
# ----------------------------------------

gcp_config = pulumi.Config("gcp")
app_config = pulumi.Config()

deployment_project = gcp_config.require("project")
region = gcp_config.require("region")
training_project = app_config.require("trainingProject")

cluster_name = app_config.require("clusterName")
zone = app_config.require("zone")
machine_type = app_config.require("machineType")
node_count = app_config.require_int("nodeCount")
# EverFit.ai: the node pool autoscales between nodeCount and maxNodeCount nodes.
max_node_count = app_config.get_int("maxNodeCount") or 3
disk_size_gb = app_config.require_int("diskSizeGb")

training_bucket = app_config.require("trainingBucket")
artifacts_bucket = app_config.require("artifactsBucket")
training_job = app_config.require("trainingJob")
training_region = app_config.require("trainingRegion")
admin_cidr = app_config.require("adminCidr")
reference_model_path = app_config.require("referenceModelPath")

# Development capacity guardrails
if node_count != 1:
    raise ValueError("Development deployment starts with exactly one node.")

if not 1 <= max_node_count <= 3:
    raise ValueError("maxNodeCount must be between 1 and 3 (cost guardrail).")

if machine_type not in ["e2-medium", "e2-standard-2"]:
    raise ValueError("Machine type exceeds approved development options.")

if disk_size_gb < 10 or disk_size_gb > 30:
    raise ValueError("Disk size must be between 10 and 30 GB.")


# ----------------------------------------
# 2. Enable required Google Cloud APIs
# ----------------------------------------

required_apis = [
    "compute.googleapis.com",
    "container.googleapis.com",
    "artifactregistry.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "run.googleapis.com",            # EverFit.ai agent runs (Cloud Run Job)
    "secretmanager.googleapis.com",  # agent job secrets
]

enabled_apis = {}

for api in required_apis:
    enabled_apis[api] = gcp.projects.Service(
        api.split(".")[0],
        project=deployment_project,
        service=api,
        disable_on_destroy=False,
    )

# ----------------------------------------
# 3. Create Docker image repository
# ----------------------------------------

registry = gcp.artifactregistry.Repository(
    "turbo-registry",
    project=deployment_project,
    location=region,
    repository_id="turbo-images",
    description="Docker images for Turbo",
    format="DOCKER",
    cleanup_policy_dry_run=True,

    cleanup_policies=[
        {
            "id": "delete-old-versions",
            "action": "DELETE",
            "condition": {
                "tag_state": "ANY",
                "older_than": "604800s",
            },
        },
        {
            "id": "keep-recent-versions",
            "action": "KEEP",
            "most_recent_versions": {
                "keep_count": 3,
            },
        },
    ],
    # Kept across showcase shutdowns: images are reused by the next deployment.
    # protect: `pulumi destroy --exclude-protected` (kubernetes/shutdown.sh) skips it;
    # retain_on_delete: even a full stack destroy leaves the repository in Google Cloud.
    opts=pulumi.ResourceOptions(
        protect=True,
        retain_on_delete=True,
        depends_on=[
            enabled_apis["artifactregistry.googleapis.com"]
        ]
    ),
)

# ----------------------------------------
# 4. GKE node service account
# ----------------------------------------

node_service_account = gcp.serviceaccount.Account(
    "turbo-node-sa",
    project=deployment_project,
    account_id="turbo-gke-node",
    display_name="Turbo GKE Node Service Account",
    opts=pulumi.ResourceOptions(
        depends_on=[enabled_apis["iam.googleapis.com"]]
    ),
)

node_permissions = gcp.projects.IAMMember(
    "turbo-node-permissions",
    project=deployment_project,
    role="roles/container.defaultNodeServiceAccount",
    member=pulumi.Output.concat(
        "serviceAccount:",
        node_service_account.email,
    ),
    opts=pulumi.ResourceOptions(
        depends_on=[enabled_apis["container.googleapis.com"]]
    ),
)

registry_reader = gcp.artifactregistry.RepositoryIamMember(
    "turbo-registry-reader",
    project=deployment_project,
    location=region,
    repository=registry.repository_id,
    role="roles/artifactregistry.reader",
    member=pulumi.Output.concat(
        "serviceAccount:",
        node_service_account.email,
    ),
)

# ----------------------------------------
# 4. Export infrastructure information
# ----------------------------------------

pulumi.export("deployment_project", deployment_project)
pulumi.export("training_project", training_project)
pulumi.export("region", region)

pulumi.export(
    "registry_url",
    pulumi.Output.concat(
        region,
        "-docker.pkg.dev/",
        deployment_project,
        "/",
        registry.repository_id,
    ),
)

# ----------------------------------------
# Dedicated deployment network
# ----------------------------------------

network = gcp.compute.Network(
    "turbo-network",
    name="turbo-vpc",
    project=deployment_project,
    auto_create_subnetworks=False,
    routing_mode="REGIONAL",
    opts=pulumi.ResourceOptions(
        depends_on=[
            enabled_apis["compute.googleapis.com"]
        ]
    ),
)

subnet = gcp.compute.Subnetwork(
    "turbo-subnet",
    name="turbo-subnet",
    project=deployment_project,
    region=region,
    network=network.id,

    ip_cidr_range="10.10.0.0/24",
    private_ip_google_access=True,

    secondary_ip_ranges=[
        {
            "range_name": "turbo-pods",
            "ip_cidr_range": "10.20.0.0/20",
        },
        {
            "range_name": "turbo-services",
            "ip_cidr_range": "10.30.0.0/24",
        },
    ],
)

# ----------------------------------------
# 5. GKE cluster
# ----------------------------------------

cluster = gcp.container.Cluster(
    "turbo-cluster",
    name=cluster_name,
    project=deployment_project,
    location=zone,
    network=network.id,
    subnetwork=subnet.id,

    # Avoid a second, unused default node pool in addition to turbo-workers.
    remove_default_node_pool=True,
    initial_node_count=1,

    ip_allocation_policy={
        "cluster_secondary_range_name": "turbo-pods",
        "services_secondary_range_name": "turbo-services",
    },

    master_authorized_networks_config={
    "cidr_blocks": [
        {
            "cidr_block": admin_cidr,
            "display_name": "Development administrator",
        },
    ],
    "gcp_public_cidrs_access_enabled": False,
    },

    deletion_protection=False,

    release_channel={
        "channel": "REGULAR",
    },

    workload_identity_config={
        "workload_pool": (
            f"{deployment_project}.svc.id.goog"
        ),
    },

    opts=pulumi.ResourceOptions(
        protect=True,
        depends_on=[
            enabled_apis["compute.googleapis.com"],
            enabled_apis["container.googleapis.com"],
            enabled_apis["iamcredentials.googleapis.com"],
            node_permissions,
        ]
    ),

)


# ----------------------------------------
# 6. GKE worker node pool
# ----------------------------------------

node_pool = gcp.container.NodePool(
    "turbo-worker-pool",
    name="turbo-workers",
    project=deployment_project,
    location=zone,
    cluster=cluster.name,

    node_count=node_count,

    # Add nodes only when pending pods (e.g. HPA-created backend replicas) do not fit.
    autoscaling={
        "min_node_count": 1,
        "max_node_count": max_node_count,
    },

    node_config={
        "machine_type": machine_type,
        "disk_size_gb": disk_size_gb,
        "disk_type": "pd-standard",

        "service_account": node_service_account.email,

        "oauth_scopes": [
            "https://www.googleapis.com/auth/cloud-platform"
        ],

        "workload_metadata_config": {
            "mode": "GKE_METADATA",
        },
    },

    management={
        "auto_repair": True,
        "auto_upgrade": True,
    },

    upgrade_settings={
        "max_surge": 0,
        "max_unavailable": 1,
    },

    opts=pulumi.ResourceOptions(
        protect=True,
        # The autoscaler owns the current size; do not fight it on later `pulumi up`s.
        ignore_changes=["node_count"],
        depends_on=[
            node_permissions,
            registry_reader,
        ]
    ),

)

# ----------------------------------------
# 7. Application workload identity
# ----------------------------------------

app_service_account = gcp.serviceaccount.Account(
    "turbo-app-sa",
    project=deployment_project,
    account_id="turbo-app",
    display_name="Turbo Application Service Account",
    opts=pulumi.ResourceOptions(
        depends_on=[
            enabled_apis["iam.googleapis.com"]
        ]
    ),
)

kubernetes_namespace = "turbo"
kubernetes_service_account = "turbo-backend"

workload_identity_binding = gcp.serviceaccount.IAMMember(
    "turbo-workload-identity",
    service_account_id=app_service_account.name,
    role="roles/iam.workloadIdentityUser",
    member=(
        f"serviceAccount:{deployment_project}.svc.id.goog"
        f"[{kubernetes_namespace}/{kubernetes_service_account}]"
    ),
    opts=pulumi.ResourceOptions(
        depends_on=[cluster]
    ),
)

# ----------------------------------------
# 8. Cross-project application permissions
# ----------------------------------------

app_member = pulumi.Output.concat(
    "serviceAccount:",
    app_service_account.email,
)

# Read existing training data and models
training_bucket_reader = gcp.storage.BucketIAMMember(
    "turbo-training-bucket-reader",
    bucket=training_bucket,
    role="roles/storage.objectViewer",
    member=app_member,
)

# Create new training requests and data objects
training_bucket_writer = gcp.storage.BucketIAMMember(
    "turbo-training-bucket-writer",
    bucket=training_bucket,
    role="roles/storage.objectCreator",
    member=app_member,
)

# Allow replacement of only the active reference model.
reference_model_access = gcp.storage.BucketIAMMember(
    "turbo-reference-model-access",
    bucket=training_bucket,
    role="roles/storage.objectUser",
    member=app_member,
    condition={
        "title": "reference-model-only",
        "description": "Allow replacement of the active reference model",
        "expression": (
            'resource.name == '
            f'"projects/_/buckets/{training_bucket}'
            f'/objects/{reference_model_path}"'
        ),
    },
)

# Read and update monitoring artifacts and memory
artifacts_bucket_access = gcp.storage.BucketIAMMember(
    "turbo-artifacts-bucket-access",
    bucket=artifacts_bucket,
    role="roles/storage.objectUser",
    member=app_member,
)

# Execute training jobs with configuration overrides
training_job_executor = gcp.cloudrunv2.JobIamMember(
    "turbo-training-job-executor",
    project=training_project,
    location=training_region,
    name=training_job,
    role="roles/run.jobsExecutorWithOverrides",
    member=app_member,
)

# Read job and execution status
training_job_viewer = gcp.cloudrunv2.JobIamMember(
    "turbo-training-job-viewer",
    project=training_project,
    location=training_region,
    name=training_job,
    role="roles/run.viewer",
    member=app_member,
)

pulumi.export("cluster_name", cluster.name)
pulumi.export("cluster_location", cluster.location)
pulumi.export("node_pool_name", node_pool.name)
pulumi.export("machine_type", machine_type)
pulumi.export("node_count", node_count)
pulumi.export("max_node_count", max_node_count)
pulumi.export("agent_job_name", "everfit-agent")
pulumi.export(
    "node_service_account",
    node_service_account.email,
)

pulumi.export(
    "app_service_account",
    app_service_account.email,
)

pulumi.export(
    "kubernetes_namespace",
    kubernetes_namespace,
)

pulumi.export(
    "kubernetes_service_account",
    kubernetes_service_account,
)

pulumi.export("training_bucket", training_bucket)
pulumi.export("artifacts_bucket", artifacts_bucket)
pulumi.export("training_job", training_job)
pulumi.export("training_region", training_region)

pulumi.export("network_name", network.name)
pulumi.export("subnet_name", subnet.name)

pulumi.export(
    "reference_model_uri",
    f"gs://{training_bucket}/{reference_model_path}",
)