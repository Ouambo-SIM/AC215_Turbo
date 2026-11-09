# Experiment Evaluation Skill

## Objective
Evaluate whether an experimental forecasting model improves upon the current production model and determine the next action.

## 1. Retrieve Experiment Results
- Use `get_experiment_results(experiment_id)` to retrieve measured results from W&B.
- Retrieve the baseline model's evaluation results.
- If the experiment is still running, report `EXPERIMENT_PENDING`.
- Never infer or fabricate experiment metrics.

## 2. Validate Comparability
Before comparing models, verify:
- Both models use the same evaluation periods and rolling-origin folds.
- Both models use the same 28-day forecasting horizon.
- Metrics are calculated on the same observations.
- No target leakage or future information was used.
- Candidate and baseline results are from compatible data and evaluation configurations.

If these conditions are not met, return `INVALID_COMPARISON`.

## 3. Compare Model Performance
Evaluate:

- **WAPE:** Primary metric. Lower is better.
- **MAE:** Secondary metric. Lower is better.
- **Bias:** Mean prediction error. Prefer values closer to zero.
- **Segment performance:** Compare errors by product, store, promotion status, or other configured segments.
- **Stability:** Examine performance across validation folds.

Calculate the absolute and relative improvement for each metric.

## 4. Determine Experiment Success
Use predefined acceptance criteria from the experiment configuration.

Example criteria (illustrative, not production defaults):
- WAPE improves by at least 3% relative to baseline.
- MAE does not worsen by more than 2%.
- Absolute bias does not materially increase.
- No important business segment experiences a WAPE regression greater than 5% relative to baseline.
- Improvement is reasonably consistent across validation folds.

Do not change acceptance thresholds after observing results.

## 5. Decide the Next Action

### If the candidate satisfies all criteria
- Return `RECOMMEND_APPROVAL`.
- Explain the measured improvement.
- Recommend human review before model promotion.

### If the candidate fails
- Return `EXPERIMENT_REJECTED`.
- Identify which acceptance criteria failed.
- Recommend another approved experiment only if supported by the evidence and experiment budget.

### If results are unavailable
- Return `EXPERIMENT_PENDING`.
- Do not claim success or failure.

### If comparison is invalid
- Return `INVALID_COMPARISON`.
- Identify the comparability problem and request correction.

## 6. Required Output
Return a structured evaluation containing:
- experiment_id
- baseline_model_version
- candidate_model_version
- baseline_metrics
- candidate_metrics
- metric_improvements
- segment_regressions
- acceptance_criteria_results
- decision
- reasoning
- recommended_next_action

Never report an experiment as successful without actual measured results.