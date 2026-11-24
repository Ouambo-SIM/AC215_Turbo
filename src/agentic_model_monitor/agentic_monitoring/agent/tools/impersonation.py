import google.auth
from google.auth import impersonated_credentials
import os
from google.cloud import storage

SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]# access to multiple services

# Local ADC
source, _ = google.auth.default(scopes=SCOPES)

def impersonate(sa_email, project_id):
   
    def is_google_cloud_run():
                return bool(
                    os.getenv("K_SERVICE") or
                    os.getenv("CLOUD_RUN_JOB")
                )
    
            
    if not is_google_cloud_run():
        cred = impersonated_credentials.Credentials(
                source_credentials=source,
                target_principal=sa_email,
                target_scopes=SCOPES,
                lifetime=3600,
            )
        client = storage.Client(
                    project=project_id,
                    credentials=cred,
                )
        
        
    else:
        # Cloud Run uses its attached service account.
        client = storage.Client()

    return client,cred