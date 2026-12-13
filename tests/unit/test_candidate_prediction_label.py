import ast
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import mean_squared_error

SOURCE = Path(__file__).resolve().parents[2] / "src/agentic_model_monitor/agentic_monitoring/agent/tools/evaluate_experiment.py"


def _compare_models():
    tree = ast.parse(SOURCE.read_text())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "compare_models")
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {"np": np, "pd": pd, "mean_squared_error": mean_squared_error}
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace["compare_models"]


class Model:
    def __init__(self, value=None, error=None):
        self.value = value
        self.error = error

    def predict(self, x):
        if self.error:
            raise ValueError(self.error)
        return np.full(len(x), self.value)


@pytest.mark.parametrize("bad_side", ["baseline", "candidate"])
def test_prediction_error_identifies_failing_model(bad_side):
    compare = _compare_models()
    data = pd.DataFrame({"feature": [0, 1], "sales_quantity": [1, 2]})
    baseline = Model(value=1, error="unknown categories [1.0]" if bad_side == "baseline" else None)
    candidate = Model(value=1.5, error="unknown categories [1.0]" if bad_side == "candidate" else None)
    with pytest.raises(ValueError, match=rf"{bad_side.capitalize()} model prediction failed: unknown categories"):
        compare(baseline, candidate, data, "sales_quantity")


def test_successful_comparison_is_unchanged():
    compare = _compare_models()
    data = pd.DataFrame({"feature": [0, 1], "sales_quantity": [1, 2]})
    result = compare(Model(value=0), Model(value=1.5), data, "sales_quantity")
    assert result["candidate_better"] is True
