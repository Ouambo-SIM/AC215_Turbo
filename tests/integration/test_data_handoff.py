"""Integration tests between Data Processor and monitoring loader."""

import sys
import types

from unittest.mock import MagicMock, patch

import pytest

from data_processor.monitoring_data import (
    get_supabase_data as processor_loader,
)
from agentic_monitoring.agent.tools.raw_data import (
    get_supabase_data as agent_loader,
)


@pytest.mark.integration
def test_yoseph_imports_our_processor():
    assert agent_loader is processor_loader


@pytest.mark.integration
def test_supabase_records_reach_monitoring_dataframe():
    records = []

    for i in range(40):
        records.append(
            {
                "id": i + 1,
                "created_at": f"2026-11-{(i // 2) + 1:02d}T12:00:00Z",
                "sell_price": 4.99,
                "lag_features": {
                    "Sales_Quantity_lag1": i + 5,
                    "Sales_Quantity_lag56": i + 10,
                    "sell_price_lag1": 4.50,
                    "sell_price_lag56": 4.00,
                },
            }
        )

    client = MagicMock()

    client.schema.return_value.table.return_value.select.return_value.order.return_value.limit.return_value.execute.return_value.data = records

    fake_supabase = types.ModuleType("supabase")
    fake_supabase.create_client = lambda *_: client

    with patch.dict(sys.modules, {"supabase": fake_supabase}):
        df = agent_loader(
            "https://example.supabase.co",
            "test-key",
        )

    assert len(df) == 40
    assert "Sales_Quantity_lag56" in df.columns
    assert "sell_price_lag56" in df.columns
    assert len(df.iloc[-30:]) == 30
    assert df["created_at"].is_monotonic_increasing
