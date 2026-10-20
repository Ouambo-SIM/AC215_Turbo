
"""
Section 3: Feature Engineering

Convert cleaned daily sales into useful forecasting features.

This is the first stage of feature engineering.
More features will be required for the original M5 model.
"""

from data_processor.cleaning import clean_sales_data
import pandas as pd

def build_sales_features(df):
    """
    Input: Raw daily sales records.
    Output: Cleaned records with additional forecasting features.
    """

    # STEP 1: Reuse our cleaning and validation pipeline.
    data = clean_sales_data(df)

    # STEP 2: Group records by store and product.
    # This prevents sales from different products or stores mixing.
    group_cols = ["store_id", "item_id"]

    # STEP 3: Check that dates are consecutive for each product.
    # Otherwise, shifting by 7 rows might not mean 7 days.
    gaps = data.groupby(group_cols)["date"].diff().dt.days

    if gaps.dropna().ne(1).any():
        raise ValueError("Missing calendar days in sales history")

    # STEP 4: Create previous-sales features.
    # shift(1) = previous day's sales.
    # shift(7) = sales from seven days ago.
    grouped_sales = data.groupby(group_cols)["Sales_Quantity"]

    data["Sales_Quantity_lag1"] = grouped_sales.shift(1)
    data["Sales_Quantity_lag7"] = grouped_sales.shift(7)

    # STEP 5: Extract calendar features from the date.
    data["month"] = data["date"].dt.month
    data["day_of_month"] = data["date"].dt.day

    # Extract the year from the date.
    # The original M5 model uses year information in its lagged features.
    data["year"] = data["date"].dt.year

    # Match the Walmart M5 calendar's weekday numbering:
    # Saturday = 1, Sunday = 2, Monday = 3, ... Friday = 7.
    # Pandas normally starts with Monday = 0, so we convert it.
    data["wday"] = ((data["date"].dt.dayofweek + 2) % 7) + 1

    # Initial lag values remain missing because there is
    # not enough historical data to calculate them.


    return data

# Features available for the day we want to predict.
CURRENT_FEATURES = [
    "wday", "month",
    "event_name_1", "event_type_1",
    "event_name_2", "event_type_2",
    "sell_price", "day_of_month",
]

# Features the reference model expects from previous days.
HISTORY_FEATURES = [
    "Sales_Quantity", "wday", "month", "year",
    "event_name_1", "event_type_1",
    "event_name_2", "event_type_2",
    "snap_CA", "snap_TX", "snap_WI",
    "sell_price", "day_of_month",
]


def build_model_features(context_data, lags=128):
    """
    Build the input columns expected by the M5 reference model.

    context_data: Sales data already joined with calendar and prices.
    lags: Number of previous days to include (128 for the saved model).
    """

    # Reuse our earlier code to validate dates and prepare sales.
    data = build_sales_features(context_data)

    if not isinstance(lags, int) or lags < 1:
        raise ValueError("lags must be a positive integer")

    # Start with the eight current-day features.
    frames = [data[CURRENT_FEATURES].copy()]

    # Keep each store/product's history separate.
    groups = data.groupby(["store_id", "item_id"])

    # Generate historical features for each previous day.
    for lag in range(1, lags + 1):
        previous = groups[HISTORY_FEATURES].shift(lag)

        # Example: sell_price becomes sell_price_lag1.
        previous = previous.add_suffix(f"_lag{lag}")
        frames.append(previous)

    # Combine current-day and historical features.
    features = pd.concat(frames, axis=1)

    # Initial rows lack enough history to form full inputs.
    features = features.dropna()

    if features.empty:
        raise ValueError(
            f"Not enough history to generate {lags} lagged days"
        )

    return features