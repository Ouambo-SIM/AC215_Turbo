"""
Section 3: Preprocessing Pipeline

Entry point for converting daily sales data into
the features required by the M5 forecasting model.

This pipeline does not train or run the model.
"""

from data_processor.m5_context import attach_m5_context
from data_processor.features import build_model_features


def run_preprocessing(sales, calendar, prices, lags=128):
    """
    Run the complete Section 3 preprocessing pipeline.

    Inputs:
        sales: Daily sales records from Section 2.
        calendar: M5 calendar information.
        prices: Weekly selling prices.
        lags: Number of historical days required by the model.

    Returns:
        A DataFrame containing model input features.
    """

    # STEP 1: Clean sales and attach calendar/price data.
    # attach_m5_context() already calls clean_sales_data(),
    # which also validates the sales records.
    context = attach_m5_context(sales, calendar, prices)

    # STEP 2: Generate the historical features.
    # The saved reference model uses 128 previous days.
    features = build_model_features(context, lags=lags)

    # STEP 3: Return the model input to the caller.
    # Section 4 will be responsible for model inference.
    return features
