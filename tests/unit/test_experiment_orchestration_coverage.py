"""Offline tests for Turbo experiment orchestration."""

import asyncio
import importlib
import json
import sys
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest


MODULE = "agentic_monitoring.agent.tools.run_experiment"


@pytest.fixture
def experiment(monkeypatch):
    # Stub cloud-dependent imports BEFORE loading run_experiment.
    # This prevents import-time GCS initialization.
    base = "agentic_monitoring.agent"
    dependencies = {
        f"{base}.tools.save_memory": {
            "save_memory": lambda *args, **kwargs: None,
        },
        f"{base}.tools.save_training_result": {
            "save_result": lambda *args, **kwargs: None,
        },
        f"{base}.tools.trainer": {
            "train_regression": lambda *args, **kwargs: None,
        },
        f"{base}.training.sample_preprocessor": {
            "preprocessor_builder": lambda *args, **kwargs: None,
        },
    }

    for name, attributes in dependencies.items():
        stub = ModuleType(name)
        for attribute, value in attributes.items():
            setattr(stub, attribute, value)
        monkeypatch.setitem(sys.modules, name, stub)

    # Ensure the import resolves against the mocked dependencies.
    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    module = importlib.import_module(MODULE)

    stages = []
    saves = []

    monkeypatch.setattr(
        module,
        "update_stage",
        lambda **kwargs: stages.append(kwargs),
    )
    monkeypatch.setattr(
        module,
        "save_memory",
        lambda memory: saves.append(memory),
    )

    context = SimpleNamespace(
        data=pd.DataFrame({"sales_quantity": [10, 20, 30]}),
        memory=SimpleNamespace(),
        training_results={},
        experiment_specs={},
    )
    ctx = SimpleNamespace(context=context)

    class FakeSpec:
        experiment_type = "same_model_retraining"
        training_config = SimpleNamespace(
            preprocessor_config={
                "ordinal_ftrs": ["day_of_month"],
                "ordinal_cats": ["created_at"],
            }
        )

        def model_dump_json(self, **kwargs):
            return json.dumps({
                "experiment_type": self.experiment_type
            })

        def model_copy(self, **kwargs):
            return self

    spec = FakeSpec()

    # Replace dynamic cloud integration modules with offline fakes.
    integration_name = (
        "agentic_monitoring.agent.training.utilities."
        "llm_utility_tools.training_integration"
    )
    retrieval_name = (
        "agentic_monitoring.agent.training.utilities."
        "llm_utility_tools.retrieve_experiment"
    )
    result_name = (
        "agentic_monitoring.agent.schemas.training_result_spec"
    )

    integration = ModuleType(integration_name)
    retrieval = ModuleType(retrieval_name)
    result_module = ModuleType(result_name)

    def submit_experiment(**kwargs):
        return {
            "execution": {"execution_name": "fake-cloud-run-execution"}
        }

    def wait_for_experiment(**kwargs):
        return {
            "metrics": {"mae": 1.5, "wape": 0.1},
            "hyperparameters": {"alpha": 0.1},
            "cv_results": [],
            "model_gcs_uri": "gs://test-bucket/fake-model.joblib",
        }

    integration.submit_experiment = submit_experiment
    integration.wait_for_experiment = wait_for_experiment

    retrieval.load_experiment_model = lambda experiment_id: (
        "fake-trained-model"
    )

    class FakeTrainingResult:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    result_module.TrainingResult = FakeTrainingResult

    monkeypatch.setitem(sys.modules, integration_name, integration)
    monkeypatch.setitem(sys.modules, retrieval_name, retrieval)
    monkeypatch.setitem(sys.modules, result_name, result_module)

    return SimpleNamespace(
        module=module,
        ctx=ctx,
        spec=spec,
        stages=stages,
        saves=saves,
        integration=integration,
    )


def test_experiment_completes_and_records_result(experiment):
    result = experiment.module._run_experiment_impl(
        experiment.ctx,
        experiment.spec,
    )

    assert result["status"] == "COMPLETED"
    assert result["metrics"]["mae"] == 1.5
    assert result["hyperparameters"]["alpha"] == 0.1

    experiment_id = result["experiment_id"]

    assert experiment_id in experiment.ctx.context.training_results
    assert experiment_id in experiment.ctx.context.experiment_specs

    training = experiment.ctx.context.training_results[
        experiment_id
    ]

    assert training.model == "fake-trained-model"
    assert training.model_gcs_uri == (
        "gs://test-bucket/fake-model.joblib"
    )

    statuses = [item["status"] for item in experiment.stages]
    assert statuses == ["STARTED", "IN_PROGRESS", "COMPLETED"]
    assert len(experiment.saves) == 3

    config = experiment.spec.training_config.preprocessor_config
    assert config["ordinal_ftrs"] == []
    assert config["ordinal_cats"] == []


def test_experiment_rejects_missing_execution_name(experiment):
    experiment.integration.submit_experiment = (
        lambda **kwargs: {
            "execution": {"execution_name": ""}
        }
    )

    with pytest.raises(
        RuntimeError,
        match="Cloud Run did not return an execution name",
    ):
        experiment.module._run_experiment_impl(
            experiment.ctx,
            experiment.spec,
        )

    statuses = [item["status"] for item in experiment.stages]
    assert statuses == ["STARTED", "IN_PROGRESS"]
    assert experiment.ctx.context.training_results == {}


def test_experiment_propagates_failed_submission(experiment):
    def failed_submission(**kwargs):
        raise RuntimeError("Synthetic Cloud Run failure")

    experiment.integration.submit_experiment = failed_submission

    with pytest.raises(
        RuntimeError,
        match="Synthetic Cloud Run failure",
    ):
        experiment.module._run_experiment_impl(
            experiment.ctx,
            experiment.spec,
        )

    assert experiment.ctx.context.training_results == {}
    assert experiment.stages[-1]["status"] == "IN_PROGRESS"


def test_debug_invoke_normalizes_lasso_configuration(
    experiment, monkeypatch
):
    module = experiment.module
    forwarded = []

    async def fake_invoke(ctx, arguments):
        forwarded.append(json.loads(arguments))
        return {"status": "mocked"}

    monkeypatch.setattr(module, "original_invoke", fake_invoke)

    def fake_validate(payload):
        return SimpleNamespace(
            model_dump=lambda mode="json": payload
        )

    monkeypatch.setattr(
        module.ExperimentSpec,
        "model_validate",
        fake_validate,
    )

    raw = json.dumps({
        "spec": {
            "experiment_type": "same_model_retraining",
            "model_family": "lasso",
        },
        "training_config": {
            "model_name": "lasso",
            "model_params": {"fit_intercept": False},
        },
    })

    output = asyncio.run(
        module.debug_invoke(object(), raw)
    )

    assert output == {"status": "mocked"}
    assert len(forwarded) == 1

    spec = forwarded[0]["spec"]
    training = spec["training_config"]

    assert training["model_name"] == "lasso"
    assert training["model_params"]["fit_intercept"] is False
    assert "random_state" in training["model_params"]
    assert "preprocessor_config" in training
    assert "param_grid" in training


def test_debug_invoke_rejects_non_lasso_without_config(
    experiment,
):
    raw = json.dumps({
        "spec": {
            "model_family": "random_forest",
        }
    })

    with pytest.raises(
        ValueError,
        match="explicit training_config",
    ):
        asyncio.run(
            experiment.module.debug_invoke(object(), raw)
        )
