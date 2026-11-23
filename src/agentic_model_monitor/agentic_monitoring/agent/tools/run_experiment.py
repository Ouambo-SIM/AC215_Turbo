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

# @function_tool
# def run_experiment(config: ExperimentConfig) -> dict:
#     """Launch an approved model training experiment."""

#     validated_config = validate_experiment_config(config)

#     return submit_cloud_run_job(
#         validated_config.model_dump()
#     )


def run_experiment(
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
    # save_memory(ctx.context.memory)
    # validated_config = validate_experiment_config(spec)
   
    # 2. Experiment progresses
    update_stage(
        memory=ctx.context.memory,
        stage="experiment",
        run_id=experiment_id,
        status="IN_PROGRESS",
        message="Training model",
    )
    # save_memory(ctx.context.memory)
    
    
    # Execute training
    # result1 = train_regression(spec, ctx.context.data)

    ######Franck integration################

    from ..training.utilities.llm_utility_tools.training_integration import submit_experiment, wait_for_experiment
    from ..training.utilities.llm_utility_tools.retrieve_experiment import load_experiment_model

    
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
    print(result)
    model= load_experiment_model(experiment_id)
    print(model)
    '''
    export AGENT_SA="training-runner@ac215-507918.iam.gserviceaccount.com"
    gcloud auth login
    gcloud config set project ac215-507918
    gcloud config set auth/impersonate_service_account "$AGENT_SA"
    gcloud auth application-default login --impersonate-service-account="$AGENT_SA"

    lailasomhana@gmail.com
    '''



    ####################################



    # Persist to disk
    print(f"Saving experiment result to artifacts/{experiment_id}/training_result.joblib")
    gcs_uri = save_result(experiment_id, ctx.context.incident, result)
   
    # Also keep in memory for this run
    ctx.context.training_results[experiment_id] = result

    # 3. Experiment completes
    update_stage(
        memory=ctx.context.memory,
        stage="experiment",
        run_id=experiment_id,
        status="COMPLETED",
        message="Training completed",
        result={"artifact_path": gcs_uri, "metrics": result.metrics},
    )
    # save_memory(ctx.context.memory)
    # Return only summary to LLM
    return {
        "experiment_id": experiment_id,
        "artifact_path": gcs_uri,
        "metrics": result.metrics
    }

import sys
if main := __name__ == "__main__":
    if len(sys.argv) > 1:
        debug = sys.argv[1]
        if debug == "debug":
            print("Running in debug mode. Using local data and skipping cloud job submission.")
            
            config = """
 
{
  "data_uri": "gs://training_request_bucket/data/sales_records_for_test.csv",
  "target_column": "sell_price",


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
  
  "experiment_id": "franck_is_great!_1000",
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
                model_family="linear_regression",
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
                training_config=config
            )
            import os
            SUPABASE_URL= os.environ.get("SUPABASE_URL")
            SUPABASE_KEY= os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
            from .raw_data import get_supabase_data
            data = get_supabase_data(SUPABASE_URL, SUPABASE_KEY)
            ctx = RunContextWrapper(
                context=MonitoringContext(data=data, incident="1234",
                                                        memory=IncidentMemory(
                                                        incident_id="1234",
                                                        model_version="production_latest",
                                                    )))
            result = run_experiment(ctx, spec)
            print("Experiment result:", result)

run_experiment = function_tool(run_experiment,  strict_mode=False)