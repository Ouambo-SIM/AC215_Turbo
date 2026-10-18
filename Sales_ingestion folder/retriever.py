from pathlib import Path
from dotenv import dotenv_values
from supabase import create_client

# 1. Load credentials
SECRETS_PATH = Path(
    r"C:\Users\Ivano\Large datasets\secrets\supabase"
)

credentials = dotenv_values(SECRETS_PATH)

supabase = create_client(
    credentials["SUPABASE_URL"],
    credentials["SUPABASE_SECRET_KEY"]
)

# 2. Retrieve the latest row
def get_latest_row() -> dict | None:

    response = (
        supabase.table("sales_records")
        .select("*")
        .order("id", desc=True)
        .limit(1)
        .execute()
    )

    if not response.data:
        return None

    return response.data[0]


if __name__ == "__main__":
    latest_row = get_latest_row()
    print(latest_row)