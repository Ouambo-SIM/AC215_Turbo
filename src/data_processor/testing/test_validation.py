"""
Basic tests for Section 3 data validation.
"""

import unittest
import pandas as pd

from data_processor.validation import validate_sales_data


class TestSalesValidation(unittest.TestCase):

    def setUp(self):
        # Small example of valid daily sales data.
        self.data = pd.DataFrame({
            "date": ["2016-05-01", "2016-05-02"],
            "store_id": ["TX_2", "TX_2"],
            "item_id": ["FOODS_3_825", "FOODS_3_825"],
            "Sales_Quantity": [5, 3],
        })

    def test_valid_data(self):
        # Valid records should pass validation.
        result = validate_sales_data(self.data)
        self.assertEqual(len(result), 2)

    def test_missing_column(self):
        # Removing a required column should cause an error.
        bad_data = self.data.drop(columns=["date"])

        with self.assertRaises(ValueError):
            validate_sales_data(bad_data)

    def test_negative_sales(self):
        # Negative sales should be rejected.
        bad_data = self.data.copy()
        bad_data.loc[0, "Sales_Quantity"] = -10

        with self.assertRaises(ValueError):
            validate_sales_data(bad_data)

    def test_duplicate_records(self):
        # Duplicate product/store/date combinations are invalid.
        bad_data = pd.concat(
            [self.data, self.data.iloc[[0]]],
            ignore_index=True
        )

        with self.assertRaises(ValueError):
            validate_sales_data(bad_data)


if __name__ == "__main__":
    unittest.main()