
"""
Tests for the Section 3 cleaning pipeline.
"""

import unittest
import pandas as pd

from data_processor.cleaning import clean_sales_data


class TestSalesCleaning(unittest.TestCase):

    def setUp(self):
        # Small example of incoming sales records.
        self.data = pd.DataFrame({
            "date": ["2016-05-01", "2016-05-02"],
            "store_id": [" TX_2 ", "TX_2"],
            "item_id": ["FOODS_3_825", "FOODS_3_825"],
            "Sales_Quantity": ["5", "3"],
        })

    def test_remove_spaces(self):
        # Store IDs should have no surrounding spaces.
        result = clean_sales_data(self.data)

        self.assertEqual(result.loc[0, "store_id"], "TX_2")

    def test_convert_sales_to_integer(self):
        # Sales stored as text should become integers.
        result = clean_sales_data(self.data)

        self.assertEqual(result["Sales_Quantity"].dtype.kind, "i")
        self.assertEqual(result.loc[0, "Sales_Quantity"], 5)

    def test_remove_exact_duplicates(self):
        # Two completely identical rows should become one.
        duplicated = pd.concat(
            [self.data, self.data.iloc[[0]]],
            ignore_index=True
        )

        result = clean_sales_data(duplicated)

        self.assertEqual(len(result), 2)

    def test_reject_conflicting_duplicates(self):
        # Different sales for the same item/date is ambiguous.
        bad_data = self.data.copy()
        bad_data.loc[1, "date"] = "2016-05-01"

        with self.assertRaises(ValueError):
            clean_sales_data(bad_data)

    def test_reject_missing_sales(self):
        # Don't invent missing sales quantities.
        bad_data = self.data.copy()
        bad_data.loc[0, "Sales_Quantity"] = None

        with self.assertRaises(ValueError):
            clean_sales_data(bad_data)


if __name__ == "__main__":
    unittest.main()
