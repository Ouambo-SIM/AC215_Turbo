"""
Section 3: Data Validation

Check incoming sales data before cleaning or feature engineering.
"""

import pandas as pd


# Columns that our initial daily-sales input must contain.
REQUIRED_COLUMNS = [
    "date",
    "store_id",
    "item_id",
    "Sales_Quantity",
]


def validate_sales_data(df):
    """
    Check whether incoming sales data is valid.

    Parameters:
        df: A pandas DataFrame containing daily sales records.

    Returns:
        A copy of the validated DataFrame.

    Raises:
        ValueError: If the input contains invalid data.
    """

    # 1. Make sure all required columns exist.
    missing_columns = [
        col for col in REQUIRED_COLUMNS if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(f"Missing columns: {missing_columns}")

    # 2. Reject empty datasets and missing required values.
    if df.empty:
        raise ValueError("Dataset is empty")

    if df[REQUIRED_COLUMNS].isna().any().any():
        raise ValueError("Dataset contains missing values")

    # 3. Validate dates before using them in time-series operations.
    dates = pd.to_datetime(df["date"], errors="coerce")

    if dates.isna().any():
        raise ValueError("Dataset contains invalid dates")

    # 4. Sales must be numeric, nonnegative whole units.
    sales = pd.to_numeric(df["Sales_Quantity"], errors="coerce")

    if sales.isna().any() or (sales < 0).any() or (sales % 1 != 0).any():
        raise ValueError("Sales_Quantity must contain nonnegative integers")

    # 5. A product in one store should have one record per day.
    duplicate_keys = pd.DataFrame({
        "date": dates,
        "store_id": df["store_id"],
        "item_id": df["item_id"],
    })

    if duplicate_keys.duplicated().any():
        raise ValueError("Dataset contains duplicate sales records")

    # Validation should not modify the original input.
    return df.copy()
