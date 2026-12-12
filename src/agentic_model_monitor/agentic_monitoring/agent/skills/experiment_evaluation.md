# Experiment Evaluation Skill

## Objective
Evaluate whether an experimental forecasting model improves upon the current production model and determine the next action.

## 1. Retrieve Experiment Results
- Use `get_experiment_results(experiment_id)` when training results need to be retrieved from W&B.
- After training completes, call `evaluate_experiment(experiment_id)` to compare the candidate against the production reference model.
- Use the actual metrics returned by the evaluation tool.
- Python retains training and evaluation results in the MonitoringContext.

## 2. Validate Comparability
Before comparing models, verify:
- Both models use the same evaluation periods and rolling-origin folds.
- Both models use the same 1-day forecasting horizon.
- Metrics are calculated on the same observations.
- No target leakage or future information was used.
- Candidate and baseline results are from compatible data and evaluation configurations.

If these conditions are not met, return `INVALID_COMPARISON`.

## 3. Compare Model Performance

Evaluate the measured metrics returned by the evaluation tool:

- RMSE: Lower is better.
- Bias: Prefer values closer to zero.
- WAPE and MAE: Evaluate when available.
- Segment performance: Evaluate when available.
- Stability across validation folds: Evaluate when available.

Use the acceptance metrics defined by get_experiment_policy().

Do not invent unavailable metrics or substitute RMSE for
a mandatory acceptance metric.

Python retains measured metrics and calculates numerical
improvements. The Agent interprets those results.

If a required acceptance metric is unavailable, report
that acceptance cannot be established.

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

The following experiment decisions are internal evaluation
statuses, not final AgentNarrative recommendation actions.

The final recommendation must use an action defined in
the Agent Decision Policy.

For a candidate satisfying all acceptance criteria,
use REQUEST_HUMAN_REVIEW as the final recommendation.

For failed or invalid evaluations, retain the current
production model and escalate when continuation is blocked.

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
## 6. Required Output

Python automatically collects and retains:

- Experiment identifiers
- Executed experiment configurations
- Training results
- Baseline metrics
- Candidate metrics
- Metric improvements
- Model artifact URIs

The Agent is responsible for interpreting these results.

In the final AgentNarrative:

- Explain the measured performance differences.
- Identify satisfied and unsatisfied acceptance criteria.
- Explain missing metrics and evaluation limitations.
- Provide evidence-based findings.
- Provide a recommendation consistent with the Agent
  Decision Policy.

Do not reconstruct experiment objects, training
configurations, metric_comparison arrays, or artifact URIs.

Never report an experiment as successful without actual
measured results.