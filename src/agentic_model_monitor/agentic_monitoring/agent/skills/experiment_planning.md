# Experiment Planning Skill

## Objective

Determine whether model recovery experimentation is justified, design controlled experiments, evaluate their results, and recommend the next action.

Once experimentation is justified, the Agent MUST execute experiments sequentially (A → B → C) until the predefined acceptance criteria are met, all three experiments have been evaluated, or a mandatory constraint prevents further execution.

## 1. Experiment Policy

### Training Backend Configuration Requirements

Every ExperimentSpec submitted to run_experiment must
contain a valid training_config conforming to RunConfig.

The training backend supports only the following
model_name values:

- lasso
- ridge
- random_forest
- xgboost

Never use linear_regression as training_config.model_name.

The experiment policy may further restrict which of these
models can be used.

Required training configuration:

- model_name: A supported and policy-approved model.
- model_params: Valid parameters for the selected model.
- param_grid: A nonempty dictionary of hyperparameters.
- Each param_grid entry must contain a nonempty list.
- Use the model__ prefix for model hyperparameters.
- cv_splits: 4
- target_column: sales_quantity
- preprocessor_config: A nonempty preprocessing configuration.
- output_prefix: training-runs
- wandb_project: forecasting-monitoring

Never submit an empty param_grid or preprocessor_config.

Never include the contemporaneous target variable
sales_quantity as a model predictor.

Do not invent production model configurations or
hyperparameters. Retrieve or use explicitly supplied
production metadata.

If the production model is unsupported by the training
backend, report the incompatibility rather than silently
substituting another model.

Before planning or executing experiments, call `get_experiment_policy()`.

- Treat the returned policy as authoritative for approved models, features, transformations, hyperparameters, training windows, validation, acceptance criteria, and experiment budgets.
- Validate each `ExperimentSpec` against the policy before calling `run_experiment()`.
- Never exceed `max_experiments` or `max_trials_per_experiment`. Include previously submitted experiments for the current incident.
- Never modify acceptance thresholds or deploy a model without human approval.
- Once experimentation is justified, the Agent MUST follow the A → B → C execution sequence, subject to policy, safety, data-quality, execution, and budget constraints.
- A successfully completed experiment does not necessarily mean the candidate meets acceptance criteria. Acceptance MUST be determined using actual measured results.


### Reference Training Configuration

The following is a tested Lasso training configuration.
Use it as a reference for the structure and supported
preprocessing parameters. Adapt it only when justified
by the experiment policy and actual model metadata.

```json
{
  "target_column": "sales_quantity",
  "preprocessor_config": {
    "lags": [2],
    "cat_ftrs": [
      "event_name_1",
      "event_type_1",
      "event_name_2",
      "event_type_2"
    ],
    "ordinal_ftrs": [],
    "ordinal_cats": [],
    "target_ftr_tolag": [],
    "month_ftrs": ["month"],
    "wday_ftrs": ["wday"]
  },
  "model_name": "lasso",
  "model_params": {
    "fit_intercept": true,
    "random_state": 90
  },
  "param_grid": {
    "model__alpha": [0.01, 0.1, 1.0],
    "model__max_iter": [10000]
  },
  "cv_splits": 4,
  "output_prefix": "training-runs",
  "wandb_project": "forecasting-monitoring"
}
```
### Preprocessing Constraints

For the current training backend:

- ordinal_ftrs must always be an empty list.
- ordinal_cats must always be an empty list.
- Do not introduce ordinal encoding.
- Encode month using month_ftrs.
- Encode weekday using wday_ftrs.
- Encode event names and event types using cat_ftrs.
- Do not assign the same feature to multiple encoding groups.


### Tool Argument Structure

The run_experiment tool accepts exactly one argument: spec.

All ExperimentSpec fields, including training_config,
must be nested inside spec.

Never place training_config, max_trials, or any other
ExperimentSpec field outside spec.

Do not duplicate fields at the root of the tool arguments.

## 2. Available Experiments

### Experiment A: Same-Model Retraining

- **Model:** Lasso Regression (same as production).
- **Training backend model_name:** `lasso`.
- **ExperimentSpec model_family:** `lasso`.
- **Features:** Unchanged production features.
- **Training data:** Most recent approved training window.
- **Hyperparameters:** Same as production.
- **Evaluation:** Rolling-origin validation.
- **Purpose:** Determine whether retraining on recent data improves forecasting accuracy.
- **experiment_type:** `same_model_retraining`

### Experiment B: Feature Engineering

- **Model:** Same production model family retrieved from W&B.
- **Starting features:** Preserve production features by default.
- **EDA:** Call `analyze_features()` to investigate multicollinearity, feature correlations, and relationships with the target.
- **Feature removal:** Identify potentially redundant features using EDA. Test whether removing them improves performance; do not remove features solely because they are correlated.
- **Additional lags:** Select lag features within the policy's allowable range, provided that they are already part of the input data and available at prediction time.
- **Transformations:** Add squared, logarithmic, or other policy-approved transformations when justified by EDA. Avoid data leakage.
- **Experiment design:** Test a limited number of evidence-based modifications rather than exhaustive combinations.
- **Training data:** Same window as Experiment A.
- **Evaluation:** Same rolling-origin validation folds.
- **Purpose:** Determine whether feature selection, additional temporal information, or transformations improve forecasting accuracy.
- **experiment_type:** `feature_engineering`

### Experiment C: Regularization

- **Models:** Ridge or Lasso Regression.
- **Features:** Reuse the best-performing validated feature configuration from Experiment B without modification. If B produces no valid feature configuration, use the approved production features.
- **Hyperparameters:**
  - Ridge alpha: [0.1, 1.0, 10.0]
  - Lasso alpha: [0.01, 0.1, 1.0]
- **Tuning:** Test only policy-approved values within the trial budget.
- **Training data:** Same approved window as Experiment B.
- **Evaluation:** Same rolling-origin validation folds.
- **Purpose:** Determine whether L1 or L2 regularization improves generalization, coefficient stability, and forecasting accuracy.
- **experiment_type:** `regularization`

## 3. Experiment Selection and Execution

1. Review monitoring evidence. Data drift alone does not justify retraining when performance is stable. Investigate data quality and plausible causes of degradation first.

2. Once monitoring evidence establishes that experimentation is justified, the Agent MUST enter the sequential recovery workflow:

   - **Experiment A:** MUST execute first.
   - **Experiment B:** MUST execute if A does not meet acceptance criteria.
   - **Experiment C:** MUST execute if B does not meet acceptance criteria.
   - The Agent MUST NOT skip B or C merely because EDA does not reveal an obvious feature or regularization problem.
   - The Agent MUST NOT terminate experimentation solely because a preceding experiment showed no improvement.
   - Execution remains subject to approved policy, safety, data-quality, resource, and budget constraints.

3. Before each experiment, the Agent MUST:
   - Define a testable hypothesis and expected improvement.
   - Construct a policy-compliant `ExperimentSpec`.
   - Select the smallest reasonable approved configuration.
   - Verify sufficient experiment and trial budget remains.
   - Use evidence from monitoring, EDA, and preceding experiments to guide configuration selection.

4. Call `run_experiment()` using a valid ExperimentSpec.
   Python retains the executed specification, experiment_id,
   training results, and model artifact URI in MonitoringContext.
   Use the returned experiment_id for subsequent tool calls.

5. If the experiment is pending:
   - Report its execution status.
   - Do not start dependent experiments until the required results are available.
   - Resume the recovery workflow when the results become available.

6. Once training completes, the Agent MUST call
   `evaluate_experiment(experiment_id)` before determining
   whether to continue.

   Retrieve additional training results using
   `get_experiment_results(experiment_id)` when needed.

   Use the actual evaluation results to determine whether
   the candidate satisfies the predefined acceptance criteria.

   If evaluation fails, do not interpret the failure as
   evidence that the candidate performed poorly.

7. If the candidate fails acceptance criteria:
   - Record the measured results and reasons for failure.
   - MUST proceed to the next experiment in the A → B → C sequence.
   - MUST NOT treat lack of improvement as justification for stopping.
   - MUST NOT require additional evidence of multicollinearity or feature correlation problems before executing B or C.
   - Continue subject to mandatory policy, safety, data-quality, execution, and budget constraints.

8. Track completed, pending, failed, and blocked experiments for the current incident. Do not unnecessarily repeat completed experiments.

9. If a required experiment cannot be executed:
   - Record the specific blocking condition.
   - Do not silently skip the experiment.
   - Determine whether remaining experiments can be executed independently and within policy.
   - Escalate when continuation is not possible.

## 4. Evaluation and Stopping Rules

After each completed experiment:

1. **Validate the comparison.**
   - Compare the candidate against the production baseline using identical rolling-origin validation folds, observations, and the 1-day forecast horizon.
   - If the comparison is invalid, report the issue without making an acceptance decision.
   - Follow the Experiment Evaluation Skill.

2. **Evaluate measured performance.**
   - Compare WAPE, MAE, bias, segment performance, and fold stability as available.
   - Check for unacceptable regressions.
   - Apply the predefined acceptance criteria from `get_experiment_policy()`.
   - Distinguish successful experiment execution from successful model recovery.

3. **If the candidate meets all acceptance criteria:**
   - MUST stop further experiments immediately.
   - Report measured improvements and supporting evidence.
   - Return `REQUEST_HUMAN_REVIEW` for deployment approval.
   - MUST NOT deploy automatically.

4. **If the candidate fails acceptance criteria:**
   - MUST record the measured results and reasons for failure.
   - MUST proceed to the next experiment in the A → B → C sequence, provided execution is permitted by policy and budget.
   - MUST NOT stop solely because the candidate showed no improvement.
   - MUST NOT interpret failure of A as evidence that B or C cannot improve performance.
   - MUST NOT repeat failed experiments without a justified configuration change.

5. **If an experiment is pending, fails execution, or produces invalid results:**
   - MUST NOT make an acceptance decision without valid measurements.
   - MUST report the execution status or evaluation problem.
   - MUST distinguish execution failure from failure to meet acceptance criteria.
   - MUST resume when valid results become available or escalate when continuation is blocked.
   - MUST NOT report the recovery workflow as successfully completed.

6. **Early stopping is permitted only when:**
   - A completed experiment meets all predefined acceptance criteria.
   - A mandatory safety, data-quality, resource, policy, or budget constraint prevents further execution.
   - All three experiments have been executed and evaluated.

   A pending experiment pauses the workflow; it does not constitute completion.

7. **If all experiments fail to meet acceptance criteria:**
   - MUST summarize the measured results from Experiments A, B, and C.
   - MUST identify the best validated candidate, if available.
   - MUST recommend retaining the current production model until human approval.
   - MUST return `ESCALATE` or `REQUEST_HUMAN_REVIEW` according to the incident policy.
   - MUST recommend further investigation of unresolved performance degradation.

8. **Mandatory completion rule:**
   - The Agent MUST NOT declare the recovery workflow complete while an eligible required experiment remains unexecuted.
   - The Agent MUST NOT terminate after Experiment A or B solely because the experiment failed to improve performance.
   - The Agent MUST NOT claim successful model recovery based only on successful training execution.
   - Every termination decision MUST be supported by measured acceptance results or a documented blocking constraint.

Never claim experiment success or resolution of drift without measured evidence.


## 5. Final Response Responsibility

Experiment planning and execution remain the responsibility
of the Agent and its tools.

Generate complete ExperimentSpec objects only when calling
run_experiment.

Python retains the executed experiment specifications,
training results, evaluation results, and artifact URIs.

The final AgentNarrative must contain interpretation,
findings, and recommendations rather than reconstructed
experiment objects.

Do not generate an experiments array in the final response.

Preserve the A → B → C execution policy and all mandatory
stopping rules.