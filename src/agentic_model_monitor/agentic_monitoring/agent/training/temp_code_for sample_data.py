from dotenv import dotenv_values
from pathlib import Path
import pandas as pd  # Added for DataFrame support
from supabase import create_client

# 1. Load credentials
SECRETS_PATH = Path("C:/API keys/supabase")

credentials = dotenv_values(SECRETS_PATH)

supabase = create_client(
    credentials["SUPABASE_URL"],
    credentials["SUPABASE_SECRET_KEY"]
)

# 2. Retrieve the latest row
def download_data() -> dict | None:

    response = (
        supabase.table("sales_records")
        .select("*")
        .order("id", desc=False)
        .execute()
    )

    if not response.data:
        return None

    return response.data[:70]


if __name__ == "__main__":

    rows = download_data()

    if rows:
        print(f"Retrieved {len(rows)} rows. Converting to DataFrame...")

        # Convert rows to DataFrame
        df = pd.DataFrame(rows)

    # Identify columns containing JSON objects or arrays
    json_columns = [
            col for col in df.columns
            if df[col].apply(lambda x: isinstance(x, (dict, list))).any()
            ]

    print("JSON columns identified:", json_columns)

    # Remove JSON columns
    df = df.drop(columns=["id"] + json_columns)

    # Export remaining columns
    output_csv = Path("sales_records_for_test.csv")
    df.to_csv(output_csv, index=False)