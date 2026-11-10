# Experiment Planning Skill

## Objective

Determine whether retraining is justified, design controlled experiments, evaluate their results, and recommend the next action.

## 1. Experiment Policy

Before planning or executing experiments, call `get_experiment_policy()`.

- Treat the returned policy as authoritative for approved models, features, transformations, hyperparameters, training windows, validation, acceptance criteria, and experiment budgets.
- Validate each `ExperimentSpec` against the policy before calling `run_experiment()`.
- Never exceed `max_experiments` or `max_trials_per_experiment`. Include previously submitted experiments for the current incident.
- Never modify acceptance thresholds or deploy a model without human approval.

## 2. Available Experiments

### Experiment A: Same-Model Retraining

- **Model:** Linear Regression (same as production).
- **Features:** Unchanged production features.
- **Training data:** Most recent approved training window.
- **Hyperparameters:** Same as production.
- **Evaluation:** Rolling-origin validation.
- **Purpose:** Determine whether retraining on recent data improves forecasting accuracy.
- **experiment_type:** `same_model_retraining`

### Experiment B: Feature Engineering

- **Model:** Same production model retrieved from W&B.
- **Starting features:** Preserve production features by default.
- **EDA:** Call `analyze_features()` to investigate multicollinearity, feature correlations, and relationships with the target.
- **Feature removal:** Identify potentially redundant features using EDA. Test whether removing them improves performance; do not remove features solely because they are correlated.
- **Additional lags:** Select lag features within the policy's allowable range, provided that they are already part of the input data.
- **Transformations:** Add squared, logarithmic, or other policy-approved transformations when justified by EDA.
- **Experiment design:** Test a limited number of evidence-based modifications rather than exhaustive combinations.
- **Training data:** Same window as Experiment A.
- **Evaluation:** Same rolling-origin validation folds.
- **Purpose:** Determine whether feature selection, additional temporal information, or transformations improve forecasting accuracy.
- **experiment_type:** `feature_engineering`

### Experiment C: Regularization

- **Models:** Ridge or Lasso Regression.
- **Features:** Reuse the best-performing feature configuration from Experiment B without modification.
- **Hyperparameters:**
  - Ridge alpha: [0.1, 1.0, 10.0]
  - Lasso alpha: [0.01, 0.1, 1.0]
- **Tuning:** Test only policy-approved values within the trial budget.
- **Training data:** Same window as Experiment B.
- **Evaluation:** Same rolling-origin validation folds.
- **Purpose:** Determine whether L1 or L2 regularization improves generalization, coefficient stability, and forecasting accuracy.
- **experiment_type:** `regularization`

## 3. Experiment Selection and Execution

1. Review monitoring evidence. Data drift alone does not justify retraining when performance is stable. Investigate data quality and plausible causes of degradation first.

2. If retraining is justified, start with Experiment A. Consider B only if A fails acceptance criteria and feature engineering is justified. Consider C only if B fails and regularization is justified.

3. Define a hypothesis and construct a policy-compliant `ExperimentSpec` using supporting evidence.

4. Call `run_experiment()` and record the returned `experiment_id` and execution status.

5. If the experiment is pending, report its status. Do not start dependent experiments until the required results are available.

6. Once completed, retrieve results using `get_experiment_results(experiment_id)` and evaluate the candidate before deciding whether to continue.

## 4. Evaluation and Stopping Rules

After each completed experiment:

1. Compare the candidate against the production baseline using identical rolling-origin validation folds, observations, and the 28-day forecast horizon. If the comparison is invalid, report the issue without making an acceptance decision. Follow the Experiment Evaluation Skill.

2. Evaluate measured WAPE, MAE, bias, segment performance, and fold stability as available. Apply the acceptance criteria from `get_experiment_policy()`.

3. **If the candidate meets all acceptance criteria:**
   - Stop further experiments immediately.
   - Report the measured improvements and supporting evidence.
   - Recommend human review before production deployment.

4. **If the candidate fails:**
   - Record the results and reasons for failure.
   - Proceed to the next experiment only when justified and within the remaining budget.
   - Do not repeat failed experiments without a justified configuration change.

5. **If no acceptable candidate is found and no further justified experiments remain, or the budget is exhausted:**
   - Summarize completed experiments and their results.
   - Recommend retaining the current production model and continuing investigation or monitoring.
   - Escalate to human review if production performance remains significantly degraded.

Never claim experiment success or resolution of drift without measured evidence.