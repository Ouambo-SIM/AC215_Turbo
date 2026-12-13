import importlib
import json

import pandas as pd
import pytest
from google.cloud import storage

module = importlib.import_module(
    "agentic_monitoring.agent.tools.evaluate_experiment"
)


@pytest.fixture
def snapshot(monkeypatch):
    data = pd.DataFrame({
        "id": range(1, 101),
        "sales_quantity": range(100),
        "sell_price": [2.5] * 100,
    })

    config = {
        "experiment_id": "test-exp",
        "data_uri": "gs://test-bucket/data/test-exp.csv",
        "target_column": "sales_quantity",
        "time_column": None,
    }

    class FakeBlob:
        def download_as_text(self):
            return json.dumps(config)

        def download_as_bytes(self):
            return data.to_csv(index=False).encode()

    class FakeBucket:
        def blob(self, name):
            assert name in {
                "training-configs/test-exp.json",
                "data/test-exp.csv",
            }
            return FakeBlob()

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["project"] == "test-project"

        def bucket(self, name):
            assert name == "test-bucket"
            return FakeBucket()

    monkeypatch.setenv("TRAINING_BUCKET", "test-bucket")
    monkeypatch.setenv("TRAINING_PROJECT", "test-project")
    monkeypatch.setattr(storage, "Client", FakeClient)

    return data, config


def test_only_last_twenty_percent_is_evaluated(snapshot):
    data, _ = snapshot

    result = module._load_experiment_holdout(
        "test-exp", data
    )

    assert len(result) == 20
    assert result["id"].tolist() == list(range(81, 101))


def test_changed_dataset_is_rejected(snapshot):
    data, _ = snapshot

    changed = data.copy()
    changed.loc[0, "sell_price"] = 999

    with pytest.raises(ValueError, match="differs"):
        module._load_experiment_holdout(
            "test-exp", changed
        )


def test_wrong_experiment_identity_is_rejected(snapshot):
    data, config = snapshot
    config["experiment_id"] = "different-exp"

    with pytest.raises(ValueError, match="identity mismatch"):
        module._load_experiment_holdout(
            "test-exp", data
        )


def test_unsupported_time_split_is_rejected(snapshot):
    data, config = snapshot
    config["time_column"] = "created_at"

    with pytest.raises(ValueError, match="time-column"):
        module._load_experiment_holdout(
            "test-exp", data
        )


def test_unordered_observations_are_rejected(snapshot):
    data, _ = snapshot

    data["id"] = list(reversed(data["id"].tolist()))

    with pytest.raises(ValueError, match="order"):
        module._load_experiment_holdout(
            "test-exp", data
        )


def test_unknown_category_recovery_retains_candidate_metrics():
    class Baseline:
        def predict(self, X):
            raise ValueError("Found unknown categories")

    class Candidate:
        def predict(self, X):
            return [2.0, 3.0]

    data = pd.DataFrame({
        "sales_quantity": [2.0, 4.0],
        "feature": [1.0, 2.0],
    })

    result = module.compare_models(
        baseline_model=Baseline(),
        candidate_model=Candidate(),
        data=data,
        target_column="sales_quantity",
        allow_recovery=True,
    )

    assert result["recovery_status"] == "baseline_unknown_categories"
    assert result["candidate"]["rmse"] == pytest.approx(0.70710678)
    assert result["candidate_better"] is False
    assert "baseline" not in result


def test_normal_comparison_still_rejects_unknown_categories():
    class Baseline:
        def predict(self, X):
            raise ValueError("Found unknown categories")

    class Candidate:
        def predict(self, X):
            return [2.0, 3.0]

    data = pd.DataFrame({
        "sales_quantity": [2.0, 4.0],
        "feature": [1.0, 2.0],
    })

    with pytest.raises(ValueError, match="Baseline model prediction failed"):
        module.compare_models(
            baseline_model=Baseline(),
            candidate_model=Candidate(),
            data=data,
            target_column="sales_quantity",
        )
