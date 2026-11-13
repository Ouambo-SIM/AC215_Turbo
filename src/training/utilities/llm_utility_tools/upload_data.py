import io
import json
import pandas as pd

from google.cloud import storage
from agents import function_tool


BUCKET_NAME = "training_request_bucket"


@function_tool
def upload_training_data(
    experiment_id: str,
    data_json: str
) -> str:
    """
    Convert JSON training data to a DataFrame, upload it
    to GCS as a CSV file, and return its GCS URI.

    Args:
        experiment_id: Unique training experiment identifier.
        data_json: JSON array of records representing the dataset.

    Returns:
        GCS URI of the uploaded CSV.
    """

    # 1. Convert JSON records to DataFrame
    records = json.loads(data_json)

    if not isinstance(records, list) or not all(isinstance(record, dict) for record in records):
            raise ValueError("Training data must be a JSON array of objects.")

    dataframe = pd.DataFrame.from_records(records)

    if dataframe.empty:
        raise ValueError("Training DataFrame cannot be empty.")

    # 2. Convert DataFrame to CSV in memory
    csv_buffer = io.StringIO()
    dataframe.to_csv(csv_buffer, index=False)

    # 3. Define GCS destination
    blob_name = f"data/{experiment_id}.csv"

    # 4. Initialize GCS client
    client = storage.Client()
    bucket = client.bucket(BUCKET_NAME)
    blob = bucket.blob(blob_name)

    # 5. Upload CSV directly to GCS
    blob.upload_from_string(
        csv_buffer.getvalue(),
        content_type="text/csv"
    )

    # 6. Return GCS URI
    return f"gs://{BUCKET_NAME}/{blob_name}"