"""Unit tests for inserter.py.

Run from the repository root with:
    uv run pytest -v test_inserter.py

All database calls, credentials, file reads, and delays are mocked.
These tests never connect to Supabase or alter a real database.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def app(monkeypatch):
    """Import inserter.py safely despite its import-time I/O.

    The current script loads secrets, connects to Supabase, and reads a CSV at
    module import time. Patch those dependencies BEFORE executing its code.
    """
    sample_data = pd.DataFrame(
        [
            {
                "wday": 3,
                "month": 1,
                "event_name_1": "Holiday",
                "event_type_1": "National",
                "event_name_2": None,
                "event_type_2": None,
                "sell_price": 10.5,
                "day_of_month": 4,
                "sales_lag_1": 12,
                "sales_lag_2": np.nan,
            },
            {
                "wday": 4,
                "month": 1,
                "event_name_1": None,
                "event_type_1": None,
                "event_name_2": "Event B",
                "event_type_2": "Sporting",
                "sell_price": 12.0,
                "day_of_month": 5,
                "sales_lag_1": 9,
                "sales_lag_2": 11,
            },
        ]
    )

    # Provide a fake 'supabase' module so importing inserter.py cannot make
    # a real client, even when the Supabase package is installed locally.
    client = MagicMock(name="fake_supabase_client")
    create_client = Mock(return_value=client)
    fake_supabase = ModuleType("supabase")
    fake_supabase.create_client = create_client
    monkeypatch.setitem(sys.modules, "supabase", fake_supabase)

    import dotenv

    read_secrets = Mock(
        return_value={
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_SECRET_KEY": "fake-key-for-tests-only",
        }
    )
    read_csv = Mock(return_value=sample_data.copy())
    monkeypatch.setattr(dotenv, "dotenv_values", read_secrets)
    monkeypatch.setattr(pd, "read_csv", read_csv)

    script_path = Path(__file__).resolve().with_name("inserter.py")
    spec = importlib.util.spec_from_file_location("inserter_under_test", script_path)
    assert spec is not None and spec.loader is not None
    inserter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inserter)

    # Replace only this module's time reference, not Python's global time.sleep.
    sleep = Mock(name="fake_sleep")
    inserter.time = SimpleNamespace(sleep=sleep)

    return SimpleNamespace(
        module=inserter,
        source=sample_data,
        client=client,
        table=client.table.return_value,
        create_client=create_client,
        read_secrets=read_secrets,
        read_csv=read_csv,
        sleep=sleep,
    )


def test_import_uses_expected_paths_and_credentials(app):
    """The current script expects secrets and data at container paths."""
    app.read_secrets.assert_called_once_with(Path("/secrets/supabase"))
    app.read_csv.assert_called_once_with(Path("/datasets/Good_dataset.csv"))
    app.create_client.assert_called_once_with(
        "https://example.supabase.co", "fake-key-for-tests-only"
    )


def test_prepare_record_keeps_base_fields_and_groups_lags(app):
    record = app.module.prepare_record(app.source.iloc[0])

    assert set(record) == set(app.module.base_columns) | {"lag_features"}
    assert record["wday"] == 3
    assert record["sell_price"] == 10.5
    assert record["lag_features"] == {"sales_lag_1": 12, "sales_lag_2": None}
    assert "sales_lag_1" not in record  # Lag values belong inside the JSON object.


def test_prepare_record_converts_nulls_and_numpy_values_to_json(app):
    row = app.source.iloc[0].copy()
    row["wday"] = np.int64(3)
    row["sell_price"] = np.float64(10.5)
    row["sales_lag_1"] = np.int64(12)

    record = app.module.prepare_record(row)

    assert record["event_name_2"] is None
    assert record["event_type_2"] is None
    assert record["lag_features"]["sales_lag_2"] is None
    assert isinstance(record["wday"], int)
    assert isinstance(record["sell_price"], float)
    assert isinstance(record["lag_features"]["sales_lag_1"], int)
    json.dumps(record, allow_nan=False)  # No NaNs or NumPy scalars remain.


def test_prepare_record_requires_base_columns(app):
    row = app.source.iloc[0].drop("sell_price")

    with pytest.raises(KeyError, match="sell_price"):
        app.module.prepare_record(row)


def test_clear_table_filters_by_nonnegative_id_and_executes(app):
    app.module.clear_table()

    app.client.table.assert_called_once_with("sales_records")
    app.table.delete.assert_called_once_with()
    app.table.delete.return_value.gte.assert_called_once_with("id", 0)
    app.table.delete.return_value.gte.return_value.execute.assert_called_once_with()
    app.table.insert.assert_not_called()


def test_insert_data_clears_first_inserts_each_row_once_and_stops(app):
    expected = [app.module.prepare_record(row) for _, row in app.source.iterrows()]

    app.module.insert_data()

    # No extra records are inserted, and clearing comes before the first insert.
    assert app.table.method_calls == [
        call.delete(),
        call.insert(expected[0]),
        call.insert(expected[1]),
    ]
    app.table.delete.return_value.gte.return_value.execute.assert_called_once_with()
    assert app.table.insert.return_value.execute.call_count == len(app.source)
    assert app.sleep.call_args_list == [call(5), call(5)]


def test_restart_clears_the_table_before_reinserting(app):
    """Check the script's reset-on-start behavior, not live DB persistence."""
    app.module.insert_data()
    app.module.insert_data()

    # Each invocation clears first. This test does not prove the remote table's
    # permission settings or delete behavior; those require integration tests.
    assert app.table.method_calls == [
        call.delete(),
        call.insert(app.module.prepare_record(app.source.iloc[0])),
        call.insert(app.module.prepare_record(app.source.iloc[1])),
        call.delete(),
        call.insert(app.module.prepare_record(app.source.iloc[0])),
        call.insert(app.module.prepare_record(app.source.iloc[1])),
    ]
    assert app.table.delete.return_value.gte.return_value.execute.call_count == 2
    assert app.table.insert.call_count == 4


def test_insert_data_on_empty_csv_clears_but_does_not_insert_or_sleep(app):
    app.module.df = app.source.iloc[0:0]

    app.module.insert_data()

    app.table.delete.assert_called_once_with()
    app.table.insert.assert_not_called()
    app.sleep.assert_not_called()


def test_insert_failure_stops_execution_and_reraises(app):
    app.table.insert.return_value.execute.side_effect = RuntimeError("insert failed")

    with pytest.raises(RuntimeError, match="insert failed"):
        app.module.insert_data()

    app.table.delete.assert_called_once_with()
    app.table.insert.assert_called_once()
    app.sleep.assert_not_called()


def test_clear_failure_prevents_any_insert(app):
    app.table.delete.return_value.gte.return_value.execute.side_effect = RuntimeError(
        "delete failed"
    )

    with pytest.raises(RuntimeError, match="delete failed"):
        app.module.insert_data()

    app.table.insert.assert_not_called()
    app.sleep.assert_not_called()
