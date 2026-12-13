"""Compatibility validation: uploads never replace production if the pipeline cannot predict."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi import HTTPException
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder
from sklearn.dummy import DummyRegressor

from everfit.model_preflight import ModelIncompatible, check_predictions


def _dataset():
    return pd.DataFrame({"event": ["none", "sale", "none"],
                         "sales_quantity": [1.0, 2.0, 3.0]})


def test_compatible_fitted_model_passes():
    df = _dataset()
    pipeline = Pipeline([
        ("preprocess", ColumnTransformer([
            ("events", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), ["event"])
        ])),
        ("regressor", DummyRegressor(strategy="mean")),
    ]).fit(df[["event"]], df["sales_quantity"])
    check_predictions(pipeline, df)


def test_uploaded_fitted_model_rejects_unseen_categories():
    df = _dataset()
    pipeline = Pipeline([
        ("preprocess", ColumnTransformer([
            ("events", OrdinalEncoder(), ["event"])
        ])),
        ("regressor", DummyRegressor(strategy="mean")),
    ]).fit(df.iloc[[0]][["event"]], df.iloc[[0]]["sales_quantity"])
    with pytest.raises(ModelIncompatible, match="unknown_categories"):
        check_predictions(pipeline, df)


def test_model_with_missing_required_features_is_rejected():
    df = _dataset()
    model = DummyRegressor().fit(pd.DataFrame({"other": [5.0, 6.0]}), [1.0, 2.0])
    with pytest.raises(ModelIncompatible, match="missing_features"):
        check_predictions(model, df)


class BrokenPredictor:
    def predict(self, X):
        return [np.nan] * len(X)


def test_nonfinite_predictions_rejected():
    with pytest.raises(ModelIncompatible, match="invalid_predictions"):
        check_predictions(BrokenPredictor(), _dataset())


@pytest.mark.integration
def test_rejected_upload_preserves_old_production(everfit_env, client, monkeypatch):
    api = everfit_env.turbo_api
    original = client.get("/auth/me").json()["workspace"]["production_model"]["model_version"]
    def reject(*_args):
        raise HTTPException(422, "Upload rejected: incompatible model.")
    monkeypatch.setattr(api, "_preflight_upload_model", reject)
    response = client.post("/models/upload", files={"file": ("bad.pkl", b"untrusted fake bytes")})
    assert response.status_code == 422
    assert client.get("/auth/me").json()["workspace"]["production_model"]["model_version"] == original
    assert len(client.get("/models").json()["models"]) == 1


@pytest.mark.integration
def test_compatible_upload_keeps_versioned_storage_behavior(everfit_env, client):
    response = client.post("/models/upload", files={"file": ("good.pkl", b"fake test model")})
    assert response.status_code == 200
    assert response.json()["source"] == "upload"
    assert client.get("/auth/me").json()["workspace"]["production_model"]["model_version"] == response.json()["model_version"]


def test_future_training_preprocessor_handles_unseen_ordinal_category():
    from agentic_monitoring.agent.training.sample_preprocessor import preprocessor_builder

    prep = preprocessor_builder(month_ftrs=[], wday_ftrs=[], cat_ftrs=[],
                                ordinal_ftrs=["priority"], ordinal_cats=[["low", "high"]])
    prep.fit(pd.DataFrame({"priority": ["low", "high"]}))
    observed = prep.transform(pd.DataFrame({"priority": ["new"]}))
    assert np.isfinite(np.asarray(observed)).all()
