"""Short-lived, read-only compatibility test for trusted sklearn uploads.

The API passes only a temporary model path and workspace ID, never database secrets.
This subprocess validates the **actual fitted pipeline**, feature names, categorical
encoders and numerical predictions against the same source data used by the agent.
No refit, category editing, production write, or model modification occurs.

Do not run this module on untrusted pickles. Joblib/pickle deserialization may execute
arbitrary Python and a subprocess is NOT a security sandbox.
"""
from __future__ import annotations

import sys
from pathlib import Path


class ModelIncompatible(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def check_predictions(model, data) -> None:
    """Check the whole monitoring window, not just its first row."""
    import numpy as np

    if "sales_quantity" not in data or data.empty:
        raise ModelIncompatible("incompatible_model")
    features = data.drop(columns=["sales_quantity"])
    if not callable(getattr(model, "predict", None)):
        raise ModelIncompatible("incompatible_model")
    if hasattr(model, "feature_names_in_"):
        required = list(model.feature_names_in_)
        if any(name not in features.columns for name in required):
            raise ModelIncompatible("missing_features")
        features = features[required]
    try:
        predictions = np.asarray(model.predict(features), dtype=float).reshape(-1)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        if "unknown categor" in str(exc).lower():
            raise ModelIncompatible("unknown_categories") from None
        raise ModelIncompatible("incompatible_model") from None
    if len(predictions) != len(data) or not np.isfinite(predictions).all():
        raise ModelIncompatible("invalid_predictions")


def run(model_path: Path, workspace_id: str) -> int:
    # Keep model bytes out of the API process; the workspace credentials are
    # decrypted only inside this short-lived worker and never logged.
    from everfit.security import decrypt_secret
    from everfit.store import get_store
    from data_processor.monitoring_data import get_supabase_data

    try:
        workspace = get_store().get_workspace(workspace_id)
        if workspace is None or not workspace.get("db_key_ciphertext"):
            raise ValueError("No connected workspace")
        import os
        secret = decrypt_secret(workspace["db_key_ciphertext"], os.environ.get("EVERFIT_ENCRYPTION_KEY", ""))
        data = get_supabase_data(workspace["db_url"], secret, p=128,
                                 include_all_lags=True, table=workspace["db_table"])
    except Exception:  # noqa: BLE001 - don't reveal credentials, URLs or row values
        print("EVERFIT_PREFLIGHT_DATA_UNAVAILABLE", flush=True)
        return 2

    try:
        # The saved demo/reference artifacts may use __main__.CyclicalEncoder.
        import __main__
        import joblib
        from agentic_monitoring.agent.training.sample_preprocessor import CyclicalEncoder
        if not hasattr(__main__, "CyclicalEncoder"):
            __main__.CyclicalEncoder = CyclicalEncoder
        model = joblib.load(model_path)
        check_predictions(model, data)
    except ModelIncompatible as exc:
        print(f"EVERFIT_PREFLIGHT_INCOMPATIBLE:{exc.code}", flush=True)
        return 3
    except Exception:  # noqa: BLE001 - invalid/unsupported files get a safe error
        print("EVERFIT_PREFLIGHT_INCOMPATIBLE:incompatible_model", flush=True)
        return 3

    print("EVERFIT_PREFLIGHT_OK", flush=True)
    return 0


def main() -> int:
    if len(sys.argv) != 3:
        return 4
    return run(Path(sys.argv[1]), sys.argv[2])


if __name__ == "__main__":
    raise SystemExit(main())
