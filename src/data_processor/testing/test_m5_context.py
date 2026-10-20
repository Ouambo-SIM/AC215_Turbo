"""
Tests for Section 3 M5 preprocessing.

Uses small example datasets to test calendar joins,
price joins, feature engineering, and the full pipeline.
"""

import unittest
import pandas as pd

from data_processor.m5_context import attach_m5_context
from data_processor.features import build_sales_features, build_model_features
from data_processor.pipeline import run_preprocessing


class TestM5Context(unittest.TestCase):

    def setUp(self):
        """Create example data shared by all six tests."""

        dates = pd.date_range("2016-05-01", periods=9)

        # Nine days of example sales for one product/store.
        self.sales = pd.DataFrame({
            "date": dates,
            "store_id": ["TX_2"] * 9,
            "item_id": ["FOODS_3_825"] * 9,
            "Sales_Quantity": [5, 8, 3, 7, 4, 6, 2, 9, 1],
        })

        # Simplified calendar data.
        self.calendar = pd.DataFrame({
            "date": dates,
            "wm_yr_wk": [101] * 9,
            "wday": [((d.dayofweek + 2) % 7) + 1 for d in dates],
            "month": [5] * 9,
            "year": [2016] * 9,
            "event_name_1": [None] * 9,
            "event_type_1": [None] * 9,
            "event_name_2": [None] * 9,
            "event_type_2": [None] * 9,
            "snap_CA": [0] * 9,
            "snap_TX": [1] * 9,
            "snap_WI": [0] * 9,
        })

        # Example weekly selling price.
        self.prices = pd.DataFrame({
            "store_id": ["TX_2"],
            "item_id": ["FOODS_3_825"],
            "wm_yr_wk": [101],
            "sell_price": [3.98],
        })

    def test_calendar_and_price_join(self):
        """Verify calendar and prices attach to sales correctly."""

        result = attach_m5_context(
            self.sales, self.calendar, self.prices
        )

        self.assertEqual(len(result), 9)
        self.assertTrue((result["sell_price"] == 3.98).all())
        self.assertEqual(result.loc[0, "event_name_1"], "No_event")

    def test_missing_price(self):
        """Reject sales records with no matching weekly price."""

        bad_prices = self.prices.copy()
        bad_prices["wm_yr_wk"] = 999

        with self.assertRaises(ValueError):
            attach_m5_context(
                self.sales, self.calendar, bad_prices
            )

    def test_missing_calendar_date(self):
        """Reject sales records without matching calendar dates."""

        incomplete = self.calendar.iloc[:-1]

        with self.assertRaises(ValueError):
            attach_m5_context(
                self.sales, incomplete, self.prices
            )

    def test_context_to_features(self):
        """Verify basic feature engineering preserves joined data."""

        context = attach_m5_context(
            self.sales, self.calendar, self.prices
        )

        features = build_sales_features(context)

        # May 8's lag7 should equal May 1's sales.
        self.assertEqual(
            features.loc[7, "Sales_Quantity_lag7"], 5
        )

        # Price information must still be present.
        self.assertEqual(
            features.loc[7, "sell_price"], 3.98
        )

    def test_model_ready_features(self):
        """Verify the model feature columns and historical lags."""

        context = attach_m5_context(
            self.sales, self.calendar, self.prices
        )

        # Two lags for our nine-day example.
        result = build_model_features(context, lags=2)

        # 8 current features + (13 historical features x 2 lags).
        self.assertEqual(result.shape, (7, 34))

        self.assertEqual(
            result.iloc[0]["Sales_Quantity_lag1"], 8
        )
        self.assertEqual(
            result.iloc[0]["Sales_Quantity_lag2"], 5
        )
        self.assertEqual(
            result.iloc[0]["sell_price_lag1"], 3.98
        )

    def test_complete_preprocessing_pipeline(self):
        """Verify the full Section 3 pipeline works together."""

        result = run_preprocessing(
            self.sales,
            self.calendar,
            self.prices,
            lags=2
        )

        self.assertEqual(result.shape, (7, 34))
        self.assertEqual(
            result.iloc[0]["Sales_Quantity_lag1"], 8
        )
        self.assertEqual(
            result.iloc[0]["sell_price"], 3.98
        )


if __name__ == "__main__":
    unittest.main()
