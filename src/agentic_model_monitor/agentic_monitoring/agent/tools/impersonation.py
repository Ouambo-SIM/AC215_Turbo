import google.auth
from google.auth import impersonated_credentials


SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]# access to multiple services

# Local ADC
source, _ = google.auth.default(scopes=SCOPES)

def impersonate(sa_email):
    return impersonated_credentials.Credentials(
        source_credentials=source,
        target_principal=sa_email,
        target_scopes=SCOPES,
        lifetime=3600,
    )