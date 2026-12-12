
from pathlib import Path
import time

import pandas as pd
from dotenv import dotenv_values
from supabase import create_client
from pathlib import Path


# 1. File locations
SECRETS_PATH = Path("/secrets/supabase")
DATA_PATH = Path("/datasets/Good_dataset.csv")


# 2. Read Supabase credentials
credentials = dotenv_values(SECRETS_PATH)

supabase_url = credentials["SUPABASE_URL"]
supabase_key = credentials["SUPABASE_SECRET_KEY"]

if not supabase_url or not supabase_key:
    raise ValueError("Missing Supabase credentials")

supabase = create_client(supabase_url, supabase_key)


# 3. Load CSV data
df = pd.read_csv(DATA_PATH)

# Identify lagged columns
lag_columns = [
    col for col in df.columns
    if "_lag" in col
]

# Original columns
base_columns = [
    "wday",
    "month",
    "event_name_1",
    "event_type_1",
    "event_name_2",
    "event_type_2",
    "sell_price",
    "day_of_month"
]


# 4. Convert each row to Supabase format
def prepare_record(row: pd.Series) -> dict:

    # Convert NaN to Python None and NumPy scalars
    # to native Python values for JSON serialization
    def clean_value(value):
        if pd.isna(value):
            return None
        if hasattr(value, "item"):
            return value.item()
        return value

    record = {
        col: clean_value(row[col])
        for col in base_columns
    }

    record["lag_features"] = {
        col: clean_value(row[col])
        for col in lag_columns
    }

    return record

def clear_table():
    supabase.table("sales_records").delete().gte("id", 0).execute()
    print("Database table cleared.")


# 5. Insert one row every five seconds
def insert_data():

    # Empty the table before starting
    clear_table()

    

    for index, row in df.iterrows():

            record = prepare_record(row)

            try:
                response = (
                    supabase.table("sales_records")
                    .insert(record)
                    .execute()
                )

                print(f"Inserted row {index + 1}/{len(df)}")

            except Exception as error:
                print(f"Error inserting row {index + 1}: {error}")
                raise

            time.sleep(5)


if __name__ == "__main__":
    insert_data()
