"""Run a sample data-drift check and persist its metrics.
The example uses synthetic reference and current datasets for local demonstration.
Input:
    `GS_BUCKET`: Name of the Google Cloud Storage bucket.
    `credentials`: Service-account JSON file configured at the expected path.
Output: Drift metrics printed to the console and uploaded as CSV to the bucket.
"""

from utilities import gs_bucket_sync
import os
import numpy as np
import pandas as pd
from tools import detect_data_drift

# read the bucket name from the environment variable
bucket_name = os.environ['GS_BUCKET']
key_file_name = os.environ['KEY_FILE_NAME']
read_write = gs_bucket_sync(bucket_name,'secrets',key_file_name)
'''
Features data would be loaded from the bucket and used to detect data drift.
 Below is a sample code to generate synthetic data for testing the data drift
detection functionality. In practice, we would replace this synthetic 
data generation with actual data loading from your Google Cloud Storage bucket
as output of data_processor.
'''
rng = np.random.default_rng(42)

# Generate sample datasets with intentional distribution shifts.
reference = pd.DataFrame({
    "sales_lag_1": rng.normal(100, 15, 1000),
    "price": rng.normal(20, 3, 1000),
    "temperature": rng.normal(75, 8, 1000),
    "store_type": rng.choice(["A", "B"], 1000),
    "promotion": rng.choice(["Yes", "No"], 1000),
})

current = pd.DataFrame({
    "sales_lag_1": rng.normal(125, 15, 300),
    "price": rng.normal(20, 3, 300),
    "temperature": rng.normal(85, 8, 300),
    "store_type": rng.choice(["A", "B"], 300),
    "promotion": rng.choice(
        ["Yes", "No"], 300, p=[0.8, 0.2]
    ),
})

if __name__ == "__main__":
    results = detect_data_drift(reference, current)

    print(results.head(5).to_string(index=False))

    # write result to bucket
    read_write.write_pdf_to_bucket(results,'data/metrics.csv')
