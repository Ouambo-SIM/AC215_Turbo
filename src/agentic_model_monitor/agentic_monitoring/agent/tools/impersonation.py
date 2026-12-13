"""Google Storage client with optional service-account impersonation.

Avoid requesting credentials during module import so local unit tests can collect.
The caller decides which service account/project to use.
"""
import os

import google.auth
from google.auth import impersonated_credentials
from google.cloud import storage

SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def impersonate(sa_email: str, project_id: str):
    source, _ = google.auth.default(scopes=SCOPES)
    on_cloud_run = bool(os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB"))
    direct = os.getenv("TURBO_USE_ADC_DIRECT", "0") == "1"

    if on_cloud_run or direct:
        credentials = source
    else:
        if not sa_email:
            raise ValueError("Service account required for impersonation")
        credentials = impersonated_credentials.Credentials(
            source_credentials=source,
            target_principal=sa_email,
            target_scopes=SCOPES,
            lifetime=3600,
        )

    client = storage.Client(project=project_id, credentials=credentials)
    return client, credentials
