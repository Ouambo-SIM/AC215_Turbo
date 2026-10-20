from google.cloud import storage

class gs_bucket_sync():
    """Provide synchronous uploads and downloads for a Google Cloud Storage bucket.
    The wrapper initializes a bucket client from a service-account JSON file.
    Input:
        `bucket_name`: Name of the Google Cloud Storage bucket.
        `secret_path`: Directory containing the service-account key file.
        `key_file_name`: Service-account JSON filename.
    Output: An initialized storage client and bucket wrapper.
    """
    def __init__(self,
            bucket_name,
            secret_path,
            key_file_name


    ):
        self.bucket_name = bucket_name
        self.secret_path = secret_path
        self.key_file_name =key_file_name

        self.client = storage.Client.from_service_account_json(
            f"{self.secret_path}/{self.key_file_name}"
        )

        self.bucket = self.client.bucket(f"{self.bucket_name}")
        
    def write_text_to_bucket(self,local_file_path, bucket_path):
        """Upload a local file to the configured bucket.
        The file is stored at the requested object path.
        Input:
            `local_file_path`: Path to the local file to upload.
            `bucket_path`: Destination object path in the bucket.
        Output: None; the local file is uploaded to the bucket.
        """
        print("writing to bucke {bucket_path} from local file {local_file_path}")
        # WRITE: Upload local file to GCS
        blob = self.bucket.blob(f"{bucket_path}")
        blob.upload_from_filename(f"{local_file_path}")
        print("Writing to bucket is completed")
    def read_from_bucket(self,bucket_path,local_file_path):
        """Download a bucket object to a local file.
        The object contents are written to the requested local destination.
        Input:
            `bucket_path`: Object path of the file to download.
            `local_file_path`: Local path where the object will be saved.
        Output: None; the bucket object is downloaded to the local file.
        """
        # Download file from GCS
        print("Download file from GCS {bucket_path} to local {local_file_path}")
        blob = self.bucket.blob(f"{bucket_path}")
        blob.download_to_filename(f"{local_file_path}")
    def write_pdf_to_bucket(self,pdf,bucket_path):
        """Serialize tabular metrics as CSV and upload them to the bucket.
        The DataFrame index is omitted from the stored CSV content.
        Input:
            `pdf`: DataFrame containing the metrics to upload.
            `bucket_path`: Destination object path in the bucket.
        Output: None; CSV content is uploaded with a text/csv content type.
        """
        print("=== Started writing metrics ====")
        blob =self.bucket.blob(bucket_path)
        # Convert the DataFrame to CSV text before uploading the bucket object.
        blob.upload_from_string(pdf.to_csv(index=False),content_type="text/csv")
        print("====Done writing metrics =====")
