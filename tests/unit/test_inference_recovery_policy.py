import ast
import importlib
import math
import os
from pathlib import Path

import pandas as pd
import pytest
from fastapi import HTTPException

module = importlib.import_module("agentic_monitoring.agent.tools.evaluate_experiment")


def test_persistence_alignment():
    y = list(range(200))
    data = pd.DataFrame({"id": range(1, 201), "sales_quantity": y,
                         "Sales_Quantity_lag1": [0] + y[:-1],
                         "created_at": pd.date_range("2025-01-01", periods=200)})
    assert module._persistence_rmse(data, data.tail(40)) == pytest.approx(1.0)
    data.loc[190, "Sales_Quantity_lag1"] = 999
    with pytest.raises(ValueError, match="not verified"):
        module._persistence_rmse(data, data.tail(40))


def _gate():
    tree = ast.parse(Path("src/app/api/turbo_api.py").read_text())
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name in {"_validate_recovery_evidence", "_verified_candidate"}]
    namespace = {"math": math, "os": os, "HTTPException": HTTPException}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<policy>", "exec"), namespace)
    return namespace["_verified_candidate"]


@pytest.fixture
def evidence(monkeypatch):
    monkeypatch.setenv("EVERFIT_RECOVERY_TRAINING_BUCKET", "test-bucket")
    uri = "gs://test-bucket/training-runs/exp1/model.joblib"
    return {"experiment_id": "exp1", "artifact_ref": uri, "metric_comparison": [],
            "recovery_evidence": {"policy": "unknown_category_persistence_v1",
              "experiment_id": "exp1", "workspace_id": "workspace1",
              "reference_model_uri": "gs://test-bucket/everfit/workspaces/workspace1/models/original/model.pkl",
              "artifact_uri": uri, "artifact_sha256": "a" * 64,
              "evaluation_split": "chronological_holdout_20_percent",
              "evaluation_rows": 40, "inference_rows": 199,
              "candidate_rmse": 3.0, "persistence_rmse": 5.0}}


def test_recovery_evidence_eligible(evidence):
    assert _gate()({"experiments": [evidence]}, "exp1") is evidence


@pytest.mark.parametrize("key,value", [("candidate_rmse", 5.0), ("candidate_rmse", float("nan")),
    ("evaluation_rows", 10), ("artifact_sha256", "bad"),
    ("experiment_id", "other"), ("artifact_uri", "gs://other/model.joblib"),
    ("policy", "other"), ("candidate_rmse", True)])
def test_invalid_recovery_evidence_blocked(evidence, key, value):
    evidence["recovery_evidence"][key] = value
    with pytest.raises(HTTPException) as error:
        _gate()({"experiments": [evidence]}, "exp1")
    assert error.value.status_code == 409


@pytest.mark.parametrize("mode", ["stale", "changed_artifact", "valid"])
def test_recovery_promotion_checks_identity(evidence, tmp_path, mode):
    import hashlib
    import uuid

    raw = b"test candidate bytes"
    evidence["recovery_evidence"]["artifact_sha256"] = hashlib.sha256(raw).hexdigest()
    workspace = {"id": "workspace1", "production_model_id": "original"}
    calls = []

    class Models:
        def read_bytes(self, uri):
            assert uri == evidence["artifact_ref"]
            return b"different" if mode == "changed_artifact" else raw

        def put_bytes(self, workspace_id, model_id, extension, data):
            assert data == raw
            calls.append("copy")
            return "gs://test-bucket/version.joblib"

    class DB:
        def get_workspace(self, workspace_id):
            return {**workspace, "production_model_id": "newer" if mode == "stale" else "original"}

        def list_model_versions(self, workspace_id):
            return [{"id": "original", "uri": "gs://test-bucket/everfit/workspaces/workspace1/models/original/model.pkl"}]

        def promote_model_version(self, workspace_id, **kwargs):
            assert kwargs["expected_model_id"] == "original"
            calls.extend(["register", "promote"])
            return {"id": kwargs["model_id"]}

    tree = ast.parse(Path("src/app/api/turbo_api.py").read_text())
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name in {"_validate_recovery_evidence", "_promote_candidate"}]
    ns = {"math": math, "os": os, "HTTPException": HTTPException, "uuid": uuid,
          "_model_store": Models, "store": DB, "_ws_dir": lambda _: tmp_path,
          "sha256_hex": lambda b: hashlib.sha256(b).hexdigest()}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<promotion>", "exec"), ns)
    promote = ns["_promote_candidate"]
    if mode == "valid":
        assert promote(workspace, "incident1", "exp1", evidence)["id"]
        assert calls == ["copy", "register", "promote"]
    else:
        with pytest.raises(HTTPException) as error:
            promote(workspace, "incident1", "exp1", evidence)
        assert error.value.status_code == 409
        assert calls == []
