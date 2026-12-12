import sys
from uuid import uuid4
from ..schemas.memory_spec import IncidentMemory
from .save_memory import save_memory
from .session_memory import update_stage
from ..schemas.monitoring_context_spec import MonitoringContext
from agents import function_tool,RunContextWrapper
from pathlib import Path
import joblib
from ..schemas.experiment_spec import ExperimentSpec, HyperparameterSearch
import pandas as pd
from .trainer import train_regression
from datetime import datetime
from .save_training_result import save_result
from ..training.sample_preprocessor import preprocessor_builder
import json
from pydantic import ValidationError

# @function_tool
# def run_experiment(config: ExperimentConfig) -> dict:
#     """Launch an approved model training experiment."""

#     validated_config = validate_experiment_config(config)

#     return submit_cloud_run_job(
#         validated_config.model_dump()
#     )


def _run_experiment_impl(
    ctx: RunContextWrapper[MonitoringContext],
    spec: ExperimentSpec
) -> dict:
    """Execute a controlled regression experiment using an approved ExperimentSpec.

Use this tool when model degradation or drift analysis provides sufficient
evidence to justify retraining, feature engineering, or regularization.

The tool performs time-series cross-validation, evaluates model performance 
using MAE, WAPE, and bias, and selects the best hyperparameters.

The complete TrainingResult, including the fitted model pipeline, preprocessing
components, validation results, and feature configuration, is retained by the
harness for persistence and further evaluation.

Returns only the experiment ID, validation metrics, selected hyperparameters,
and artifact reference to the agent.

Do not interpret experiment execution as successful model improvement.
Compare the measured results against the production baseline before
recommending deployment.
"""
    # 1. Experiment starts
    timestamp = datetime.now().strftime("%Y%m%d%H%M")
    print(timestamp)
    # Generate a unique ID for this experiment
    experiment_id = f"{timestamp}_{uuid4().hex[:12]}"
    update_stage(
        memory=ctx.context.memory,
        stage="experiment",
        run_id=experiment_id,
        status="STARTED",
        message="Starting same-model retraining",
    )
    save_memory(ctx.context.memory)
    # validated_config = validate_experiment_config(spec)
   
    # 2. Experiment progresses
    update_stage(
        memory=ctx.context.memory,
        stage="experiment",
        run_id=experiment_id,
        status="IN_PROGRESS",
        message="Training model",
    )
    save_memory(ctx.context.memory)
    
    
    # Execute training
    # result1 = train_regression(spec, ctx.context.data)  ################no more necessary

    ######training  integration####################################

    from ..training.utilities.llm_utility_tools.training_integration import submit_experiment, wait_for_experiment
    from ..training.utilities.llm_utility_tools.retrieve_experiment import load_experiment_model
    from ..schemas.training_result_spec import TrainingResult


    # Temporarily disable ordinal encoding to ensure
    # compatibility with the tested training pipeline.

    spec.training_config.preprocessor_config["ordinal_ftrs"] = []
    spec.training_config.preprocessor_config["ordinal_cats"] = []

    print("Preprocessing configuration validated( ordinal features removed for now):", flush=True)
    print(
        json.dumps(
            spec.training_config.preprocessor_config,
            indent=2
        ),
        flush=True
    )
        
    print("\n===== AGENT GENERATED EXPERIMENT SPEC =====")
    print(spec.model_dump_json(indent=2))
    print("===========================================\n")

    submission = submit_experiment(
                    experiment_id=experiment_id,
                    data=ctx.context.data,
                    training_config=spec.training_config) ## add my contract as such to ExperimentSpec(): training_config:RunConfig to make sure my contract is respected

    execution_name = submission["execution"]["execution_name"]

    if not execution_name:
            raise RuntimeError(
                    "Cloud Run did not return an execution name"
                             )
    

    ##outputs from wait_for_experiment()
    
    #         "experiment_id": experiment_id,
    #           "status": "COMPLETED",
    #            "metrics": results["metrics"],
    #           "hyperparameters": results["hyperparameters"], 
    #          "cv_results": cv_df, 
    #         "model_gcs_uri": model_uri
                
    result= wait_for_experiment(experiment_id= experiment_id, execution_name=execution_name, poll_interval = 15,
                                timeout = 1800)

    
    
    model= load_experiment_model(experiment_id)

    training_result = TrainingResult(
        experiment_id=experiment_id,
        model=model,
        metrics=result["metrics"],
        hyperparameters=result["hyperparameters"],
        cv_results=result["cv_results"],
        model_gcs_uri=result["model_gcs_uri"],
                )

    print("Training result constructed successfully")
    print("Experiment:", training_result.experiment_id)
    print("Model type:", type(training_result.model))

    ###################set up commands
    # '''
    # export AGENT_SA="training-runner@ac215-507918.iam.gserviceaccount.com"
    # gcloud auth login
    # gcloud config set project ac215-507918
    # gcloud config set auth/impersonate_service_account "$AGENT_SA"
    # gcloud auth application-default login --impersonate-service-account="$AGENT_SA"

    # lailasomhana@gmail.com
    # '''



    ####################################



    # Persist to disk
    #print(f"Saving experiment result to artifacts/{experiment_id}/training_result.joblib")  #################################### commented out since the results are already saved on W&b
    #gcs_uri = save_result(experiment_id, ctx.context.incident, result)    #######################you can always retrieve results from W&B using the get_experiment_results(experiment_id: str) function in training/utilities/llm_utility_tools
   
    # Also keep in memory for this run
    ctx.context.training_results[experiment_id] = training_result #result   ########################commented out result to replace with a TrainingResult object
    ctx.context.experiment_specs[experiment_id] = (spec.model_copy(deep=True))
    
    # 3. Experiment completes
    update_stage(
        memory=ctx.context.memory,
        stage="experiment",
        run_id=experiment_id,
        status="COMPLETED",
        message="Training completed",
        #result= {"artifact_path": gcs_uri, "metrics": result.metrics},   ################replaced out since result is already provided above
        result= {"metrics": training_result.metrics, "model_gcs_uri": training_result.model_gcs_uri}    #################replacement since the results are saved in W&B
        )  

    save_memory(ctx.context.memory)
    # Return only summary to LLM       
    return {
        "experiment_id": experiment_id,   
        "status": "COMPLETED",  #optional
        #"artifact_path": gcs_uri,    #################################### commented out since results are not saved in GCS but in W&B
         "metrics": training_result.metrics,
         "hyperparameters": training_result.hyperparameters, #optional
         "model_gcs_uri": training_result.model_gcs_uri, #optional
    }



def run_experiment(
    ctx: RunContextWrapper[MonitoringContext],
    spec: ExperimentSpec,
) -> dict:
    """Execute the experiment and record failures for the agent and incident memory."""
    try:
        return _run_experiment_impl(ctx, spec)
    except Exception as exc:
        # An unsuccessful remote job must never be reported as a completed experiment.
        failure = {
            "status": "FAILED",
            "experiment_type": spec.experiment_type,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
        }
        try:
            update_stage(
                memory=ctx.context.memory,
                stage="experiment",
                run_id="failed_experiment",
                status="FAILED",
                message=str(exc),
                result=failure,
            )
            save_memory(ctx.context.memory)
        except Exception:
            # Failure to save incident memory must not hide the original failure.
            pass
        return failure




if main := __name__ == "__main__":
    if len(sys.argv) > 1:
        debug = sys.argv[1]
        if debug == "debug":
            print("Running in debug mode. Using local data and skipping cloud job submission.")
            
            config = """
 
{
  "target_column": "sales_quantity",


  "preprocessor_config": {
    "lags": [2],
    "cat_ftrs": ["event_name_1","event_type_1","event_name_2","event_type_2"],
    "ordinal_ftrs": [],
    "ordinal_cats": ["day_of_month","created_at"],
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
    "model__alpha": [0.001, 0.01, 0.1, 1, 10, 100, 1000],
    "model__max_iter": [10000]
  },
  "cv_splits": 4,
  
  "output_prefix": "training-runs",
  "wandb_project": "forecasting-monitoring"
}

"""
            spec = ExperimentSpec(
                experiment_type="same_model_retraining",
                hypothesis=(
                    "Retraining the production linear regression model using "
                    "recent sales data will reduce MAE and WAPE."
                ),
                baseline_model="production_latest",
                model_family="lasso",
                features=[
                    'wday', 'month', 'event_name_1', 'event_type_1', 'event_name_2',
                    'event_type_2', 'sell_price','sales_quantity', 'day_of_month', 
                    'sell_price_lag1', 'Sales_Quantity_lag1', 'sell_price_lag2',
                    'Sales_Quantity_lag2'
                ],
                removed_features=[],
                added_lags=[],
                transformations=[],
                training_window_days=365,
                validation_strategy="rolling_origin",
                forecast_horizon_days=1,
                hyperparameter_search=HyperparameterSearch(alpha=[]),
                max_trials=1,
                evidence_refs=["model_degradation_001"],
                training_config=json.loads(config) ########################very important for no errors with pydantic
            )
            import os
            SUPABASE_URL= os.environ.get("SUPABASE_URL")
            SUPABASE_KEY= os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
            from .raw_data import get_supabase_data
            data = get_supabase_data(SUPABASE_URL, SUPABASE_KEY, p=128, include_all_lags=True)
            ctx = RunContextWrapper(
                context=MonitoringContext(data=data, incident="1234",
                                                        memory=IncidentMemory(
                                                        incident_id="1234",
                                                        model_version="production_latest",
                                                    )))
            result = run_experiment(ctx, spec)
            print("Experiment result:", result)

run_experiment = function_tool(run_experiment,  strict_mode=False, 
                               failure_error_function=None,
                               )

original_invoke = run_experiment.on_invoke_tool


async def debug_invoke(ctx, raw_arguments):

    print("\n===== RAW LLM TOOL ARGUMENTS =====", flush=True)
    print(raw_arguments, flush=True)

    parsed = json.loads(raw_arguments)

    # Correct misplaced training_config
    if isinstance(parsed.get("spec"), dict):
        if (
            "training_config" not in parsed["spec"]
            and "training_config" in parsed
        ):
            parsed["spec"]["training_config"] = parsed.pop(
                "training_config"
            )

            print(
                "Corrected training_config nesting",
                flush=True
            )


    # TURBO_TRAINING_DEFAULTS_FIX
    # Fill missing training contract fields before validation.
    # Never silently substitute Lasso parameters for another model.
    if isinstance(parsed.get("spec"), dict):
        proposal = parsed["spec"]
        family = proposal.get("model_family", "lasso")

        if family == "lasso":
            training = proposal.get("training_config") or {}

            if not isinstance(training, dict):
                raise ValueError("training_config must be an object")

            if training.get("model_name", "lasso") != "lasso":
                raise ValueError("Conflicting experiment model and training model")

            defaults = {'target_column': 'sales_quantity', 'preprocessor_config': {'lags': [2], 'cat_ftrs': ['event_name_1', 'event_type_1', 'event_name_2', 'event_type_2'], 'ordinal_ftrs': [], 'ordinal_cats': ['day_of_month', 'created_at'], 'target_ftr_tolag': [], 'month_ftrs': ['month'], 'wday_ftrs': ['wday']}, 'model_name': 'lasso', 'model_params': {'fit_intercept': True, 'random_state': 90}, 'param_grid': {'model__alpha': [0.001, 0.01, 0.1, 1, 10, 100, 1000], 'model__max_iter': [10000]}, 'cv_splits': 4, 'output_prefix': 'training-runs', 'wandb_project': 'forecasting-monitoring'}
            completed = dict(defaults)
            completed.update(training)

            for field in ("preprocessor_config", "model_params", "param_grid"):
                if isinstance(training.get(field), dict):
                    completed[field] = {
                        **defaults.get(field, {}),
                        **training[field],
                    }

            proposal["training_config"] = completed

            print(
                "Completed Lasso training configuration from validated defaults",
                flush=True,
            )
        elif not proposal.get("training_config"):
            raise ValueError(
                "Non-Lasso experiments require an explicit training_config"
            )

    # Validate the experiment specification
    try:
        spec = ExperimentSpec.model_validate(parsed["spec"])
        print("ExperimentSpec validation passed", flush=True)

    except ValidationError as e:
        print("\n===== VALIDATION ERRORS =====", flush=True)
        print(e, flush=True)
        raise

    # Forward only the validated tool argument
    normalized_arguments = json.dumps({
        "spec": spec.model_dump(mode="json")
    })

    return await original_invoke(ctx, normalized_arguments)


run_experiment.on_invoke_tool = debug_invoke