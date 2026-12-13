# MS5 — Production prediction/degradation monitoring

## What it does

On **Evaluate** (no training), the monitoring agent loads the fitted production
pipeline and aligned observations from the workspace's connected Supabase table.
It calls `production_model.predict()` once on the actual model input features,
with the expected `feature_names_in_` and their training order. It compares the
**same model** on historical rows versus the latest 30 rows, ordered by
`created_at` (minimum 30 historical and 30 current labeled rows).

Output includes actual observed `sales_quantity`, production predictions,
MAE, WAPE, RMSE, signed bias (actual minus prediction), relative MAE change,
residual KS test, and a cautious degradation indicator. It does **not** treat
`Sales_Quantity_lag1` as a label or `sales_quantity` as a prediction.

This is observational monitoring, not out-of-sample certification. The workspace
must provide labels aligned with the model's forecast horizon, and `created_at`
must reflect the observation sequence. `possible_concept_drift` is a *signal*;
no causal concept drift can be proven from a residual KS test alone.

When inference is impossible (incompatible features, unseen categorical values,
missing labels, bad timestamps, or too little data), model performance is
reported as **unavailable**, not invented. Feature drift is still computed.
This workflow does not train or promote a model and does not write to Supabase.

## Local checks

From the repository root:

```bash
uv run --locked python -m pytest -q \
  tests/unit/test_production_performance.py \
  tests/unit/test_drift_detection_coverage.py \
  tests/unit/test_evaluation_evidence.py \
  tests/unit/test_agent_response_coverage.py
uv run --locked just ci
cd src/app/frontend && npm test && cd ../../..
```

Rebuild the already configured local stack:

```bash
docker compose -f src/app/docker-compose.integration.yml up -d --build --force-recreate --wait
curl -fsS http://127.0.0.1:8080/api/health
```

Open **Evaluate** for a model known to predict successfully on the connected
workspace's data. A completed initial evaluation should now show a new finding
categorized `production_model_performance` with *historical and recent MAE*,
recent WAPE, signed bias, and residual KS p-value. This evidence is from the
production model's real predictions, not from an experiment replay. The
experiment/approval flow remains unchanged.

If the model can't predict on the dataset, the evaluation should still complete
with drift evidence, but **must not claim measured prediction degradation**.
Do not re-run a paid training job to test these diagnostics.

## Why the prior implementation was misleading

The old `detect_model_degradation` compared `Sales_Quantity_lag1` to
`sales_quantity`, which are both values already in the data, and never called
the deployed model. This patch replaces that comparison with explicit
production inference, and exposes measured performance in the agent's
structured findings.
