from utilities import gs_bucket_sync
import os
import numpy as np
import pandas as pd
from tools import detect_data_drift
bucket_name = os.environ['GS_BUCKET']
read_write = gs_bucket_sync(bucket_name,'secrets','apcpmp215-136a9c30ca9d.json')
read_write.write_text_to_bucket('secrets/test.csv','data/test.csv')# this is just to test the utility



rng = np.random.default_rng(42)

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

    print(results.to_string(index=False))

    # write result to bucket
    read_write.write_pdf_to_bucket(results,'data/metrics.csv')
