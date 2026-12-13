"""Offline tests for Turbo evaluation, profiling and GCS publishing."""

import asyncio
import hashlib
import importlib
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from agents import RunContextWrapper
from agents.tool_context import ToolContext


@pytest.fixture
def evaluation(monkeypatch):
    module = importlib.import_module(
        "agentic_monitoring.agent.tools.evaluate_experiment"
    )

    baseline = object()
    candidate = object()
    calls = []

    def compare_models(**kwargs):
        calls.append(kwargs)
        return {
            "baseline": {"rmse": 2.0},
            "candidate": {"rmse": 1.0},
            "candidate_better": True,
        }

    monkeypatch.setattr(module, "compare_models", compare_models)

    context = SimpleNamespace(
        reference_model=baseline,
        training_results={
            "exp-1": SimpleNamespace(
                model=candidate,
                metrics={"best_test_rmse": 1.0},
            )
        },
        evaluation_results={},
        data=pd.DataFrame({
            "sales_quantity": [10, 20, 30],
            "feature": [1, 2, 3],
        }),
    )

    def fake_holdout(experiment_id, runtime_data):
        return runtime_data.tail(1).copy()

    monkeypatch.setattr(
        module, "_load_experiment_holdout", fake_holdout
    )

    return SimpleNamespace(
        module=module,
        context=context,
        ctx=RunContextWrapper(context=context),
        baseline=baseline,
        candidate=candidate,
        calls=calls,
    )


def test_evaluation_uses_models_from_context(evaluation):
    result = evaluation.module._evaluate_experiment_impl(
        evaluation.ctx, "exp-1"
    )

    assert result["candidate_better"] is True
    assert evaluation.calls[0]["baseline_model"] is evaluation.baseline
    assert evaluation.calls[0]["candidate_model"] is evaluation.candidate
    assert evaluation.calls[0]["target_column"] == "sales_quantity"
    assert len(evaluation.calls[0]["data"]) == 1
    assert result["evaluation_rows"] == 1
    assert result["evaluation_split"] == "chronological_holdout_20_percent"
    assert evaluation.context.evaluation_results["exp-1"] is result


def test_evaluation_reuses_cached_result(evaluation):
    cached = {"candidate_better": False}
    evaluation.context.evaluation_results["exp-1"] = cached

    result = evaluation.module._evaluate_experiment_impl(
        evaluation.ctx, "exp-1"
    )

    assert result is cached
    assert evaluation.calls == []


def test_evaluation_loads_missing_reference_model(
    evaluation, monkeypatch
):
    evaluation.context.reference_model = None
    calls = []

    def fake_load():
        calls.append("load_reference")
        return evaluation.baseline

    monkeypatch.setattr(
        evaluation.module,
        "load_pipeline_from_gcs",
        fake_load,
    )

    result = evaluation.module._evaluate_experiment_impl(
        evaluation.ctx, "exp-1"
    )

    assert result["candidate_better"] is True
    assert calls == ["load_reference"]


def test_evaluation_downloads_candidate_when_not_in_context(
    evaluation, monkeypatch
):
    evaluation.context.training_results.clear()
    calls = []

    def fake_load(experiment_id):
        calls.append(experiment_id)
        return evaluation.candidate

    monkeypatch.setattr(
        evaluation.module,
        "load_experiment_model",
        fake_load,
        raising=False,
    )

    with pytest.raises(
        ValueError, match="Missing verified training results"
    ):
        evaluation.module._evaluate_experiment_impl(
            evaluation.ctx, "exp-2"
        )

    assert calls == ["exp-2"]
    assert evaluation.context.evaluation_results == {}


def test_evaluation_rejects_missing_candidate(evaluation):
    evaluation.context.training_results["exp-1"].model = None

    with pytest.raises(ValueError, match="not found"):
        evaluation.module._evaluate_experiment_impl(
            evaluation.ctx, "exp-1"
        )

    assert evaluation.context.evaluation_results == {}


def test_evaluation_propagates_comparison_failure(
    evaluation, monkeypatch
):
    def broken_comparison(**kwargs):
        raise RuntimeError("Synthetic evaluation failure")

    monkeypatch.setattr(
        evaluation.module,
        "compare_models",
        broken_comparison,
    )

    with pytest.raises(RuntimeError, match="Synthetic evaluation failure"):
        evaluation.module._evaluate_experiment_impl(
            evaluation.ctx, "exp-1"
        )

    assert evaluation.context.evaluation_results == {}


def test_evaluation_rejects_inconsistent_training_rmse(evaluation):
    evaluation.context.training_results["exp-1"].metrics = {
        "best_test_rmse": 99.0
    }

    with pytest.raises(
        ValueError, match="Candidate test RMSE verification failed"
    ):
        evaluation.module._evaluate_experiment_impl(
            evaluation.ctx, "exp-1"
        )

    assert evaluation.context.evaluation_results == {}


def profile_data(data, model=None):
    module = importlib.import_module(
        "agentic_monitoring.agent.tools.data_profile"
    )
    tool = module.data_profile

    arguments = "{}"
    run_ctx = RunContextWrapper(
        context=SimpleNamespace(
            data=data,
            reference_model=model,
        )
    )
    tool_ctx = ToolContext.from_agent_context(
        run_ctx,
        tool_call_id="offline-profile-test",
        tool_name=tool.name,
        tool_arguments=arguments,
    )

    result = asyncio.run(
        tool.on_invoke_tool(tool_ctx, arguments)
    )
    return json.loads(result) if isinstance(result, str) else result


def test_profile_without_reference_model():
    data = pd.DataFrame({
        "price": [1.0, None, 3.0],
        "region": ["CA", "TX", "CA"],
    })

    result = profile_data(data)

    assert result["rows"] == 3
    assert result["total_columns"] == 2
    assert result["selected_columns"] == 2
    assert result["total_missing_cells"] == 1
    assert result["top_missing_columns"]["price"] == 1
    assert result["production_feature_compatible"] is True


def test_profile_detects_missing_model_features():
    data = pd.DataFrame({
        "price": [1.0, 2.0],
        "region": ["CA", "TX"],
    })
    model = SimpleNamespace(
        feature_names_in_=["price", "missing_feature"]
    )

    result = profile_data(data, model)

    assert result["expected_feature_count"] == 2
    assert result["available_feature_count"] == 1
    assert result["missing_feature_count"] == 1
    assert result["selected_columns"] == 1
    assert result["missing_feature_examples"] == ["missing_feature"]
    assert result["production_feature_compatible"] is False


def test_profile_ignores_non_model_columns():
    data = pd.DataFrame({
        "price": [1.0, 2.0],
        "unused": [None, None],
    })
    model = SimpleNamespace(feature_names_in_=["price"])

    result = profile_data(data, model)

    assert result["selected_columns"] == 1
    assert result["total_missing_cells"] == 0
    assert result["production_feature_compatible"] is True


def test_gcs_rejects_unapproved_bucket(tmp_path, monkeypatch):
    from data_processor.gcs_store import publish_config

    config = tmp_path / "config.json"
    config.write_text("{}")
    monkeypatch.delenv("PREPROCESS_CONFIG_BUCKET", raising=False)

    with pytest.raises(ValueError, match="not approved"):
        publish_config(str(config), "unapproved-bucket")


def test_gcs_rejects_wrong_bucket(tmp_path, monkeypatch):
    from data_processor.gcs_store import publish_config

    config = tmp_path / "config.json"
    config.write_text("{}")
    monkeypatch.setenv("PREPROCESS_CONFIG_BUCKET", "approved-bucket")

    with pytest.raises(ValueError, match="not approved"):
        publish_config(str(config), "different-bucket")


def test_gcs_publishes_content_addressed_config(
    tmp_path, monkeypatch
):
    from data_processor import config as config_module
    from data_processor.gcs_store import publish_config
    from google.cloud import storage

    raw = b'{"customer_id":"test-customer"}'
    path = tmp_path / "config.json"
    path.write_bytes(raw)

    monkeypatch.setenv(
        "PREPROCESS_CONFIG_BUCKET", "approved-test-bucket"
    )

    monkeypatch.setattr(
        config_module.TrainerConfig,
        "model_validate",
        lambda data: SimpleNamespace(customer_id="test-customer"),
    )

    uploads = []

    class FakeBlob:
        def upload_from_string(self, content, **kwargs):
            uploads.append((content, kwargs))

    class FakeBucket:
        def blob(self, key):
            uploads.append(("key", key))
            return FakeBlob()

    class FakeClient:
        def bucket(self, name):
            uploads.append(("bucket", name))
            return FakeBucket()

    monkeypatch.setattr(storage, "Client", FakeClient)

    result = publish_config(
        str(path), "approved-test-bucket"
    )

    digest = hashlib.sha256(raw).hexdigest()
    expected_key = (
        f"preprocessing-configs/test-customer/{digest}.json"
    )

    assert result == (
        f"gs://approved-test-bucket/{expected_key}"
    )
    assert ("bucket", "approved-test-bucket") in uploads
    assert ("key", expected_key) in uploads
    assert (
        raw,
        {
            "content_type": "application/json",
            "if_generation_match": 0,
        },
    ) in uploads


def test_gcs_reports_missing_optional_dependency(
    tmp_path, monkeypatch
):
    """Reject publishing when the cloud storage package is absent."""
    import builtins

    from data_processor import config as config_module
    from data_processor.gcs_store import publish_config

    raw = b'{"customer_id":"test-customer"}'
    config_path = tmp_path / "config.json"
    config_path.write_bytes(raw)

    monkeypatch.setenv(
        "PREPROCESS_CONFIG_BUCKET", "approved-test-bucket"
    )
    monkeypatch.setattr(
        config_module.TrainerConfig,
        "model_validate",
        lambda data: SimpleNamespace(customer_id="test-customer"),
    )

    original_import = builtins.__import__

    def blocked_import(name, globals=None, locals=None,
                       fromlist=(), level=0):
        if name == "google.cloud" and "storage" in fromlist:
            raise ImportError("Simulated missing cloud storage")
        return original_import(
            name, globals, locals, fromlist, level
        )

    monkeypatch.setattr(builtins, "__import__", blocked_import)

    with pytest.raises(
        RuntimeError,
        match="Install google-cloud-storage",
    ):
        publish_config(
            str(config_path), "approved-test-bucket"
        )
