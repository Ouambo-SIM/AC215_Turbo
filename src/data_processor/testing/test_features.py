
"""
Tests for Section 3 feature engineering.
"""

import unittest
import pandas as pd

from data_processor.features import build_sales_features


class TestFeatureEngineering(unittest.TestCase):

    def setUp(self):
        # Nine consecutive days of sales.
        dates = pd.date_range("2016-05-01", periods=9)

        self.data = pd.DataFrame({
            "date": dates,
            "store_id": ["TX_2"] * 9,
            "item_id": ["FOODS_3_825"] * 9,
            "Sales_Quantity": [5, 8, 3, 7, 4, 6, 2, 9, 1],
        })

    def test_lag1(self):
        # On day 2, lag1 should equal day 1 sales.
        result = build_sales_features(self.data)

        self.assertEqual(result.loc[1, "Sales_Quantity_lag1"], 5)

    def test_lag7(self):
        # On day 8, lag7 should equal day 1 sales.
        result = build_sales_features(self.data)

        self.assertEqual(result.loc[7, "Sales_Quantity_lag7"], 5)

    def test_missing_initial_history(self):
        # The first day has no previous day's sales.
        result = build_sales_features(self.data)

        self.assertTrue(
            pd.isna(result.loc[0, "Sales_Quantity_lag1"])
        )

    def test_calendar_features(self):
        # May 1 should have month=5 and day_of_month=1.
        result = build_sales_features(self.data)

        self.assertEqual(result.loc[0, "month"], 5)
        self.assertEqual(result.loc[0, "day_of_month"], 1)

    def test_separate_stores(self):
        # Lag features must not mix sales between stores.
        other_store = self.data.copy()
        other_store["store_id"] = "CA_1"
        other_store["Sales_Quantity"] = [100] * 9

        combined = pd.concat(
            [self.data, other_store],
            ignore_index=True
        )

        result = build_sales_features(combined)

        tx = result[result["store_id"] == "TX_2"].reset_index(drop=True)
        ca = result[result["store_id"] == "CA_1"].reset_index(drop=True)

        self.assertEqual(tx.loc[1, "Sales_Quantity_lag1"], 5)
        self.assertEqual(ca.loc[1, "Sales_Quantity_lag1"], 100)

    def test_missing_calendar_day(self):
        # Missing dates would make row-based lags misleading.
        incomplete = self.data.drop(index=3)

        with self.assertRaises(ValueError):
            build_sales_features(incomplete)

    def test_m5_calendar_features(self):
        # Confirm our weekday numbering matches the M5 calendar.
        result = build_sales_features(self.data)

        # May 1, 2016 was Sunday.
        self.assertEqual(result.loc[0, "year"], 2016)
        self.assertEqual(result.loc[0, "wday"], 2)

        # May 7, 2016 was Saturday.
        self.assertEqual(result.loc[6, "wday"], 1)

if __name__ == "__main__":
    unittest.main()
