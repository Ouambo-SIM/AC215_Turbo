# Milestone 5 — configurable monitoring (no retraining)

The default initial evaluation reports the *same* production model's errors on the
historical rows versus the most recent 30 rows, as well as bounded feature drift.
The production model must be fitted, predict on the data's feature schema, and have
observed labels aligned to its forecasting horizon; this cannot be proven by the code alone.

Configure only if your dataset differs from the defaults. Put these in your local
`secrets/turbo.env` (never commit credentials or data):

```dotenv
EVERFIT_MONITOR_TARGET_COLUMN=sales_quantity
EVERFIT_MONITOR_TIMESTAMP_COLUMN=created_at
EVERFIT_MONITOR_RECENT_ROWS=30
EVERFIT_MONITOR_MIN_HISTORY_ROWS=30
EVERFIT_MONITOR_MAX_DRIFT_FEATURES=12
EVERFIT_MONITOR_DRIFT_ALPHA=0.05
EVERFIT_MONITOR_DEGRADATION_THRESHOLD=0.15
EVERFIT_MONITOR_DRIFT_EXCLUDE=id,index
EVERFIT_MONITOR_DRIFT_PRIORITY=sell_price,Sales_Quantity_lag1,Sales_Quantity_lag7,wday,month,day_of_month,snap_CA,snap_TX,snap_WI
```

- Drift exclusions apply to the **exploratory sampled KS tests**, not to model
  inputs used by `.predict()`. Excluding a needed model input would break inference.
- The label and timestamp fields are excluded automatically from drift features.
- Threshold `0.15` is a **15% relative increase in MAE**, not 15 MAE units.
- WAPE is a fraction (e.g., `0.88` = 88%). Positive bias means underprediction.
- At 0.05, the KS residual test alone does not prove causal concept drift.
- On GKE, `kubernetes/configure-env.py` forwards these settings to the Cloud Run
  **agent job** when `kubernetes/deploy.sh` runs; simply changing local env does
  not update a running cloud deployment. Ensure the job is redeployed using the
  approved infrastructure procedure.
- Existing model artifacts are never retrained or altered by these settings.

Test locally:

```bash
uv run --locked python -m pytest -q tests/unit/test_monitoring_config.py
uv run --locked just ci
```
