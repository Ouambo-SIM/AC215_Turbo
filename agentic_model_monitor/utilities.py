from google.cloud import storage

class gs_bucket_sync():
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

        print("writing to bucke {bucket_path} from local file {local_file_path}")
        # WRITE: Upload local file to GCS
        blob = self.bucket.blob(f"{bucket_path}")
        blob.upload_from_filename(f"{local_file_path}")
        print("Writing to bucket is completed")
    def read_from_bucket(self,bucket_path,local_file_path):
        # Download file from GCS
        print("Download file from GCS {bucket_path} to local {local_file_path}")
        blob = self.bucket.blob(f"{bucket_path}")
        blob.download_to_filename(f"{local_file_path}")
    def write_pdf_to_bucket(self,pdf,bucket_path):
        print("=== Started writing metrics ====")
        blob =self.bucket.blob(bucket_path)
        blob.upload_from_string(pdf.to_csv(index=False),content_type="text/csv")
        print("====Done writing metrics =====")