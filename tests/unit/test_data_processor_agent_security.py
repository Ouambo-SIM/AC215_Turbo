"""Offline security and orchestration tests for Data Processor tools."""

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from data_processor import agent_tools


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "configs").mkdir()
    (tmp_path / "data" / "snapshots").mkdir(parents=True)
    return tmp_path


def test_create_config_success(workspace, monkeypatch):
    source = workspace / "configs" / "customer.yaml"
    output = workspace / "configs" / "trainer.json"
    source.write_text("customer_id: test\n")

    cfg = SimpleNamespace(
        customer_id="test",
        numeric_features=["price", "quantity"],
        categorical_features=["region"],
    )

    monkeypatch.setattr(
        agent_tools,
        "load_customer_config",
        lambda path: SimpleNamespace(customer_id="test"),
    )
    monkeypatch.setattr(
        agent_tools,
        "generate_trainer_config",
        lambda customer: cfg,
    )

    saved = []

    def fake_save(config, path):
        saved.append(Path(path))
        return "test-sha256"

    monkeypatch.setattr(agent_tools, "save_config", fake_save)

    result = agent_tools.create_preprocessor_config(
        str(source), str(output)
    )

    assert result["customer_id"] == "test"
    assert result["feature_count"] == 3
    assert result["sha256"] == "test-sha256"
    assert saved == [output.resolve()]


@pytest.mark.parametrize(
    "source,output",
    [
        ("../secret.yaml", "configs/trainer.json"),
        ("configs/customer.yaml", "../outside.json"),
    ],
)
def test_create_config_rejects_outside_paths(
    workspace, source, output
):
    with pytest.raises(ValueError, match="approved"):
        agent_tools.create_preprocessor_config(source, output)


def test_inspect_config_success(workspace, monkeypatch):
    path = workspace / "configs" / "trainer.json"
    path.write_text("{}")

    cfg = SimpleNamespace(
        customer_id="test",
        numeric_features=["price"],
        categorical_features=["region"],
    )
    transformer = SimpleNamespace(
        transformers=[
            ("numeric", object(), ["price"]),
            ("categorical", object(), ["region"]),
        ]
    )

    monkeypatch.setattr(
        agent_tools, "load_trainer_config", lambda path: cfg
    )
    monkeypatch.setattr(
        agent_tools, "preprocessor_builder", lambda config: transformer
    )

    result = agent_tools.inspect_preprocessor_config(str(path))

    assert result["customer_id"] == "test"
    assert result["features"] == 2
    assert result["transformers"] == ["numeric", "categorical"]


def test_inspect_config_rejects_outside_path(workspace):
    with pytest.raises(ValueError, match="configs/"):
        agent_tools.inspect_preprocessor_config("../trainer.json")


def test_publish_config_success(workspace, monkeypatch):
    from data_processor import gcs_store

    path = workspace / "configs" / "trainer.json"
    path.write_text("{}")

    calls = []

    def fake_publish(local_path, bucket):
        calls.append((local_path, bucket))
        return "gs://approved-bucket/config.json"

    monkeypatch.setattr(gcs_store, "publish_config", fake_publish)

    result = agent_tools.publish_preprocessor_config(
        str(path), "approved-bucket"
    )

    assert result == {
        "config_uri": "gs://approved-bucket/config.json"
    }
    assert calls == [(str(path.resolve()), "approved-bucket")]


def test_publish_config_rejects_outside_path(workspace):
    with pytest.raises(ValueError, match="approved"):
        agent_tools.publish_preprocessor_config(
            "../secret.json", "approved-bucket"
        )


def test_preprocessing_snapshot_success(workspace, monkeypatch):
    config = workspace / "configs" / "customer.yaml"
    snapshot = workspace / "data" / "snapshots" / "records.jsonl"
    config.write_text("customer_id: test\n")
    snapshot.write_text('{"quantity": 10}\n')

    monkeypatch.setattr(
        agent_tools,
        "load_customer_config",
        lambda path: SimpleNamespace(customer_id="test"),
    )

    module_name = "data_processor.pipeline_cli"
    fake_module = ModuleType(module_name)
    calls = []

    def fake_preprocess(*args, **kwargs):
        calls.append((args, kwargs))

    fake_module.preprocess = fake_preprocess
    monkeypatch.setitem(sys.modules, module_name, fake_module)

    result = agent_tools.run_preprocessing_from_snapshot(
        str(config), str(snapshot)
    )

    assert result["customer_id"] == "test"
    assert result["output"] == "data/processed/test.parquet"
    assert result["report"] == "data/reports/test.json"
    assert result["trainer_config"] == (
        "configs/generated/test_trainer.json"
    )
    assert len(calls) == 1
    assert calls[0][1] == {"wandb": False}
    assert Path(calls[0][0][0]) == config.resolve()
    assert Path(calls[0][0][1]) == snapshot.resolve()


@pytest.mark.parametrize(
    "config,snapshot,error",
    [
        ("../customer.yaml", "data/snapshots/records.jsonl", "configs/"),
        ("configs/customer.yaml", "../outside.jsonl", "snapshots/"),
        ("configs/customer.yaml", "data/snapshots/records.csv", "snapshots/"),
    ],
)
def test_preprocessing_rejects_unapproved_inputs(
    workspace, config, snapshot, error
):
    with pytest.raises(ValueError, match=error):
        agent_tools.run_preprocessing_from_snapshot(
            config, snapshot
        )


def test_tools_are_registered():
    for name in (
        "create_preprocessor_config",
        "inspect_preprocessor_config",
        "publish_preprocessor_config",
        "run_preprocessing_from_snapshot",
    ):
        assert getattr(agent_tools, name).agent_tool is True
