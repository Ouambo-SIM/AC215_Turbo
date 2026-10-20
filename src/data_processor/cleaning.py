"""
Section 3: Data Cleaning

Standardize incoming sales records before validation.
"""

import pandas as pd
from data_processor.validation import REQUIRED_COLUMNS, validate_sales_data


def clean_sales_data(df):
    """
    Clean sales data without changing the original DataFrame.

    Input: Raw daily sales data.
    Output: Cleaned and validated daily sales data.
    """

    # STEP 1: Check that required columns exist.
    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]

    if missing:
        raise ValueError(f"Missing columns: {missing}")

    # Work on a copy so the original data stays unchanged.
    cleaned = df.copy()

    # STEP 2: Remove extra spaces from product/store IDs.
    for col in ["store_id", "item_id"]:
        cleaned[col] = cleaned[col].astype("string").str.strip()

        # Treat blank identifiers as missing values.
        cleaned.loc[cleaned[col] == "", col] = pd.NA

    # STEP 3: Convert date strings to proper dates.
    cleaned["date"] = pd.to_datetime(
        cleaned["date"].astype("string").str.strip(),
        format="%Y-%m-%d",
        errors="coerce"
    )

    # STEP 4: Convert sales quantities to numeric values.
    cleaned["Sales_Quantity"] = pd.to_numeric(
        cleaned["Sales_Quantity"],
        errors="coerce"
    )

    # STEP 5: Remove rows that are completely identical.
    cleaned = cleaned.drop_duplicates()

    # STEP 6: Check whether any invalid records remain.
    # Our existing validation function handles this.
    validate_sales_data(cleaned)

    # STEP 7: Store sales as whole numbers.
    cleaned["Sales_Quantity"] = cleaned["Sales_Quantity"].astype(int)

    # STEP 8: Sort by date so records have a consistent order.
    cleaned = cleaned.sort_values(
        ["date", "store_id", "item_id"]
    ).reset_index(drop=True)

    return cleaned
