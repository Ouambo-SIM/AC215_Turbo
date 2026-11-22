
import json
import logging
from pathlib import Path
from typing import Optional

import pandas as pd
from google.cloud import storage

logger = logging.getLogger(__name__)
import os
from .impersonation import impersonate 

def is_cloud_run():
    return bool(os.getenv("K_SERVICE"))

if is_cloud_run():
    print("Running on Google Cloud Run")
else:
    print("Running locally")

class GSBucketSync:
    """Synchronous Google Cloud Storage operations.

    Authentication:
        - Cloud Run: Application Default Credentials (ADC).
        - Local: ADC or optional service-account JSON file.

    Args:
        bucket_name: GCS bucket name.
        secret_path: Optional directory containing a service-account key.
        key_file_name: Optional service-account JSON filename.
    """

    def __init__(
        self,
        bucket_name: str,
        project_ID : str

    ):
        def is_google_cloud_run():
            return bool(
                os.getenv("K_SERVICE") or
                os.getenv("CLOUD_RUN_JOB")
            )
        
        self.bucket_name = bucket_name

        if not is_google_cloud_run():
            print(f"Using impersonation to access project {project_ID} bucket {bucket_name}")
            self.client = storage.Client(
                        project=project_ID,
                        credentials=impersonate(
                            "ac215-final-project@apcpmp215.iam.gserviceaccount.com"
                        ),
                    )
            
            
        else:
            # Cloud Run uses its attached service account.
            self.client = storage.Client()

        self.bucket = self.client.bucket(bucket_name)

    def write_text_to_bucket(
        self,
        local_file_path: str,
        bucket_path: str,
        overwrite: bool = False,
    ) -> str:
        """Upload any local file to GCS.

        Returns:
            GCS URI of the uploaded object.
        """
        local_path = Path(local_file_path)

        if not local_path.is_file():
            raise FileNotFoundError(local_path)

        blob = self.bucket.blob(bucket_path)

        logger.info(
            "Uploading %s to gs://%s/%s",
            local_path,
            self.bucket_name,
            bucket_path,
        )

        blob.upload_from_filename(
            str(local_path),
            if_generation_match=None if overwrite else 0,
        )

        uri = f"gs://{self.bucket_name}/{bucket_path}"

        logger.info("Upload completed: %s", uri)

        return uri

    def read_from_bucket(
        self,
        bucket_path: str,
        local_file_path: str,
    ) -> str:
        """Download a GCS object to a local file.

        Returns:
            Local file path.
        """
        local_path = Path(local_file_path)

        local_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        blob = self.bucket.blob(bucket_path)

        logger.info(
            "Downloading gs://%s/%s to %s",
            self.bucket_name,
            bucket_path,
            local_path,
        )

        blob.download_to_filename(str(local_path))

        logger.info("Download completed")

        return str(local_path)

    def write_pdf_to_bucket(
        self,
        pdf: pd.DataFrame,
        bucket_path: str,
        overwrite: bool = False,
    ) -> str:
        """Upload a pandas DataFrame as CSV.

        Args:
            pdf: Pandas DataFrame.
            bucket_path: Destination GCS object path.

        Returns:
            GCS URI.
        """
        blob = self.bucket.blob(bucket_path)

        blob.upload_from_string(
            pdf.to_csv(index=False),
            content_type="text/csv",
            if_generation_match=None if overwrite else 0,
        )

        uri = f"gs://{self.bucket_name}/{bucket_path}"

        logger.info("DataFrame uploaded: %s", uri)

        return uri

    def write_json_to_bucket(
        self,
        data: dict,
        bucket_path: str,
        overwrite: bool = False,
    ) -> str:
        """Upload a dictionary as JSON."""
        blob = self.bucket.blob(bucket_path)

        blob.upload_from_string(
            json.dumps(data, indent=2),
            content_type="application/json",
            if_generation_match=None if overwrite else 0,
        )

        uri = f"gs://{self.bucket_name}/{bucket_path}"

        logger.info("JSON uploaded: %s", uri)

        return uri
    
    def read_json_from_bucket(self, bucket_path: str) -> dict:
        """Read JSON directly from GCS."""
        blob = self.bucket.blob(bucket_path)

        return json.loads(
            blob.download_as_text(encoding="utf-8")
        )
