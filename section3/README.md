# Section 3 — Data Validation & Preprocessing

## Overview

This component prepares incoming Walmart sales data for the
forecasting model used in Section 4.

The preprocessing pipeline:
1. Validates incoming sales records.
2. Cleans and standardizes the data.
3. Joins sales with M5 calendar and pricing information.
4. Generates historical lag and calendar features.
5. Returns a DataFrame containing forecasting model inputs.

## Project Structure

| File | Purpose |
|------|---------|
| validation.py | Checks missing values, duplicates, data types, and invalid records |
| cleaning.py | Standardizes sales data and removes exact duplicates |
| m5_context.py | Joins sales data with calendar and weekly prices |
| features.py | Creates calendar and historical lag features |
| pipeline.py | Connects the preprocessing functions |
| test_*.py | Unit and integration tests |

## Input Data

The pipeline accepts three pandas DataFrames.

### 1. Daily Sales Data

Expected columns:
- date
- store_id
- item_id
- Sales_Quantity

Each row represents one product's sales at one store on one day.

### 2. M5 Calendar Data

Required columns:
- date, wm_yr_wk, wday, month, year
- event_name_1, event_type_1
- event_name_2, event_type_2
- snap_CA, snap_TX, snap_WI

### 3. M5 Pricing Data

Required columns:
- store_id
- item_id
- wm_yr_wk
- sell_price

## Running the Pipeline

Import the preprocessing function:

    from section3.pipeline import run_preprocessing

Run preprocessing using the three input DataFrames:

    features = run_preprocessing(
        sales,
        calendar,
        prices,
        lags=128
    )

The function returns a pandas DataFrame.

With 128 historical lags, the output contains 1,672 columns:
- 8 current-day features
- 13 historical features for each of 128 previous days

At least 129 consecutive days of sales history are required
to generate one complete feature row per store/product.

## Testing

Dependency: pandas

From the repository root, run:

    python -m unittest discover -s section3 -p 'test_*.py' -v

The current implementation has 22 passing tests covering
validation, cleaning, calendar and price joins, feature
engineering, and the complete preprocessing pipeline.

## Real M5 Data Verification

The preprocessing functions were tested using actual Walmart
M5 historical data for:

- Store: TX_2
- Product: FOODS_3_825
- Input: 140 consecutive days
- Output: 12 rows with 1,672 feature columns

This verifies the preprocessing workflow on real historical
records, but does not yet confirm exact compatibility with
the saved forecasting model.

## Current Limitations

- Section 2 ingestion is not connected yet.
- The expected daily sales input format must be confirmed
  with the Section 2 teammate.
- The final feature schema must be verified with Section 4.
- Missing or invalid sales quantities and prices are rejected.
- Records must have consecutive calendar dates for each
  store/product.
- This component does not train or run forecasting models.

## Next Steps

1. Confirm the incoming data format with Section 2.
2. Verify feature compatibility with Section 4's model.
3. Connect and test the preprocessing pipeline with the
   team's ingestion workflow.
