
import json
import unittest
from unittest.mock import MagicMock, patch
import sys
import types

from data_processor.monitoring_data import (
    flatten_monitoring_records,
    validate_monitoring_data,
    get_supabase_data,
)


def make_records(count=65):
    records = []

    for i in range(count):
        records.append({
            "id": i + 1,
            "created_at": (
                f"2026-11-{(i // 3) + 1:02d}T12:00:00Z"
            ),
            "sell_price": 4.99,
            "sales_quantity": 10,
            "lag_features": {
                "Sales_Quantity_lag1": i + 5,
                "Sales_Quantity_lag56": i + 10,
                "Sales_Quantity_lag57": 999,
                "sell_price_lag1": 4.50,
                "sell_price_lag56": 4.00,
            },
        })

    return records


class MonitoringIntegrationTests(unittest.TestCase):

    def test_flatten_56_lags(self):
        df = flatten_monitoring_records(make_records())

        self.assertEqual(len(df), 65)
        self.assertIn("Sales_Quantity_lag1", df.columns)
        self.assertIn("Sales_Quantity_lag56", df.columns)
        self.assertIn("sell_price_lag56", df.columns)
        self.assertNotIn("Sales_Quantity_lag57", df.columns)
        self.assertIn("created_at", df.columns)

    def test_preserves_original_data(self):
        df = flatten_monitoring_records(make_records())

        self.assertIn("id", df.columns)
        self.assertIn("sell_price", df.columns)
        self.assertIn("sales_quantity", df.columns)

    def test_json_string_lags(self):
        records = make_records()

        records[0]["lag_features"] = json.dumps(
            records[0]["lag_features"]
        )

        df = flatten_monitoring_records(records)

        self.assertEqual(len(df), 65)

    def test_invalid_timestamp(self):
        records = make_records()
        records[0]["created_at"] = None

        with self.assertRaises(ValueError):
            flatten_monitoring_records(records)

    def test_insufficient_records(self):
        with self.assertRaises(ValueError):
            flatten_monitoring_records(make_records(20))

    def test_duplicate_columns(self):
        records = make_records()
        records[0]["Sales_Quantity_lag1"] = 123

        with self.assertRaises(ValueError):
            flatten_monitoring_records(records)

    def test_quality_report(self):
        df = flatten_monitoring_records(make_records())
        report = validate_monitoring_data(df)

        self.assertTrue(report["ready_for_drift"])
        self.assertEqual(report["rows"], 65)

    def test_yoseph_import(self):
        from agentic_monitoring.agent.tools.raw_data import (
            get_supabase_data as agent_loader,
        )

        self.assertIs(agent_loader, get_supabase_data)

    def test_supabase_fetch_mock(self):
        fake_supabase = types.ModuleType("supabase")
        query = MagicMock()

        query.schema.return_value.table.return_value \
            .select.return_value.order.return_value \
            .limit.return_value.execute.return_value.data = (
                make_records()
            )

        fake_supabase.create_client = lambda url, key: query

        with patch.dict(
            sys.modules, {"supabase": fake_supabase}
        ):
            df = get_supabase_data(
                "https://example.supabase.co",
                "fake-key",
                p=56,
            )

        self.assertEqual(len(df), 65)
        self.assertIn("Sales_Quantity_lag56", df.columns)


if __name__ == "__main__":
    unittest.main()
