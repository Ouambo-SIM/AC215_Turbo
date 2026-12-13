import os

import io
import re

import pandas as pd
from google.cloud import storage
from ....tools.impersonation import impersonate





def upload_training_data(
    experiment_id: str,
    dataframe: pd.DataFrame
) -> str:
    """Upload a DataFrame as CSV and return its GCS URI."""


    if dataframe.empty:
        raise ValueError("Training DataFrame cannot be empty.")

    BUCKET_NAME = os.environ["TRAINING_BUCKET"]

    # 2. Convert DataFrame to CSV in memory
    csv_buffer = io.StringIO()
    dataframe.to_csv(csv_buffer, index=False)

    # 3. Define GCS destination
    blob_name = f"data/{experiment_id}.csv"

    # 4. Initialize GCS client
    # client = storage.Client()
    client, _ = impersonate(os.getenv("TRAINING_SERVICE_ACCOUNT", ""),os.environ["TRAINING_PROJECT"])
    bucket = client.bucket(BUCKET_NAME)
    blob = bucket.blob(blob_name)

    # 5. Upload CSV directly to GCS
    blob.upload_from_string(
        csv_buffer.getvalue(),
        content_type="text/csv",
        if_generation_match=0
    )

    # 6. Return GCS URI
    return f"gs://{BUCKET_NAME}/{blob_name}"