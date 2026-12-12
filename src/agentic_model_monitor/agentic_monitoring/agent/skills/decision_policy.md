
# Agent Decision Policy

Select exactly one decision based on monitoring evidence.

## NO_ACTION
Use when all monitoring checks pass, model performance is
acceptable, and no further investigation is necessary.

## CONTINUE_MONITORING
Use when drift or minor anomalies are detected, but evidence
does not justify retraining or immediate intervention.
Continue collecting observations and monitoring metrics.

## REPAIR_DATA
Use when missing values, schema changes, invalid values,
or pipeline problems make the data unreliable.
Do not initiate retraining until the problem is resolved.

## RUN_EXPERIMENT
Use when model performance degradation is confirmed,
data quality is acceptable, and a controlled experiment
is justified by the evidence.

Construct a complete, policy-compliant ExperimentSpec
when calling run_experiment.

Do not reproduce the ExperimentSpec in the final
AgentNarrative. Python retains the executed configuration.

Do not merely recommend experimentation when the
experiment planning policy requires execution and
execution is possible.


## REQUEST_HUMAN_REVIEW
Use when a candidate model satisfies predefined acceptance
criteria and requires approval before production promotion,
or when an action requires human authorization.

## ESCALATE
Use when the Agent cannot safely determine the cause,
required tools fail, or the situation falls outside
approved policies.

# Additional Rules
- Never select RUN_EXPERIMENT without a valid experiment.
- Never select REQUEST_HUMAN_REVIEW for model promotion
  without completed, measured experiment results.
- Never retrain solely because a drift test is significant.
- Prefer REPAIR_DATA over RUN_EXPERIMENT when data quality
  is compromised.

- Final recommendations must use exactly one action
  defined in this decision policy.

- Internal experiment evaluation statuses are not
  final recommendation actions.

- If required evaluation results are unavailable,
  recommend ESCALATE or REQUEST_HUMAN_REVIEW for
  investigation, not model promotion.

- Never recommend model promotion based solely on
  successful training execution.

- Do not reconstruct experiment results or configurations
  in the final AgentNarrative.