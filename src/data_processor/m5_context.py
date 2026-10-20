"""
Section 3: M5 Calendar and Price Integration

Combine cleaned daily sales with the calendar and price
information required by the reference forecasting model.

The input tables are provided by the caller.
This module does not download data or run predictions.
"""

import pandas as pd
from data_processor.cleaning import clean_sales_data


# Calendar fields used by the M5 reference model.
CALENDAR_COLUMNS = [
    "date", "wm_yr_wk", "wday", "month", "year",
    "event_name_1", "event_type_1",
    "event_name_2", "event_type_2",
    "snap_CA", "snap_TX", "snap_WI",
]


def attach_m5_context(sales, calendar, prices):
    """
    Attach calendar and price information to daily sales.

    Input:
        sales: Cleanable daily sales records.
        calendar: M5 calendar table.
        prices: M5 weekly selling prices.

    Output:
        Sales records with calendar and price features.
    """

    # STEP 1: Clean and validate the sales records.
    data = clean_sales_data(sales)

    price_columns = [
        "store_id", "item_id", "wm_yr_wk", "sell_price"
    ]

    # STEP 2: Check that the lookup tables have the
    # columns needed to join them.
    for table, required in [
        (calendar, CALENDAR_COLUMNS),
        (prices, price_columns),
    ]:
        missing = [c for c in required if c not in table.columns]

        if missing:
            raise ValueError(f"Missing lookup columns: {missing}")

    # Work on copies, not the original lookup tables.
    calendar = calendar[CALENDAR_COLUMNS].copy()
    prices = prices[price_columns].copy()

    calendar["date"] = pd.to_datetime(
        calendar["date"], errors="coerce"
    )

    # STEP 3: Reject ambiguous lookup keys.
    # Each calendar date must appear only once.
    if calendar["date"].isna().any() or calendar["date"].duplicated().any():
        raise ValueError("Invalid or duplicate calendar dates")

    price_keys = ["store_id", "item_id", "wm_yr_wk"]

    if prices.duplicated(subset=price_keys).any():
        raise ValueError("Duplicate weekly price records")

    # STEP 4: Attach calendar information using the date.
    result = data.merge(
        calendar,
        on="date",
        how="left",
        validate="many_to_one",
    )

    if result["wm_yr_wk"].isna().any():
        raise ValueError("Some sales dates have no calendar match")

    # STEP 5: Attach prices using store, item, and week.
    result = result.merge(
        prices,
        on=price_keys,
        how="left",
        validate="many_to_one",
    )

    result["sell_price"] = pd.to_numeric(
        result["sell_price"], errors="coerce"
    )

    # Don't invent missing or invalid prices.
    if result["sell_price"].isna().any() or (result["sell_price"] <= 0).any():
        raise ValueError("Missing or invalid selling prices")

    # STEP 6: No event is a normal calendar condition.
    # The reference notebook represents it as "No_event".
    event_columns = [
        "event_name_1", "event_type_1",
        "event_name_2", "event_type_2",
    ]

    result[event_columns] = result[event_columns].fillna("No_event")

    return result
