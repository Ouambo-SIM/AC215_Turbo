
import argparse
import json
import os
import sys
import uuid
from pathlib import Path

import pandas as pd

from agentic_monitoring.agent.training.utilities.llm_utility_tools.training_integration import (
    submit_experiment,
    check_experiment,
    wait_for_experiment,
)


def main():
    parser = argparse.ArgumentParser(
        description="Test the Cloud Run training integration end-to-end."
    )

    parser.add_argument(
        "--data",
        required=True,
        help="Path to local CSV training dataset"
    )

    parser.add_argument(
        "--config",
        required=True,
        help="Path to training configuration JSON"
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=1800,
        help="Maximum polling duration in seconds"
    )

    args = parser.parse_args()

    # ------------------------------------------------
    # 1. Load training data and configuration
    # ------------------------------------------------

    data_path = Path(args.data)
    config_path = Path(args.config)

    data = pd.read_csv(data_path)

    with open(config_path, "r", encoding="utf-8") as f:
        training_config = json.load(f)

    experiment_id = f"integration-{uuid.uuid4().hex[:12]}"

    print("\n========== TRAINING INTEGRATION TEST ==========")
    print(f"Experiment ID: {experiment_id}")
    print(f"Dataset shape: {data.shape}")
    print(f"Target column: {training_config.get('target_column')}")

    # ------------------------------------------------
    # 2. Submit the experiment
    # ------------------------------------------------

    print("\n[1] Submitting experiment...")

    submission = submit_experiment(
        experiment_id=experiment_id,
        data=data,
        training_config=training_config,
    )

    print("Submission successful.")
    print("Data URI:", submission["data_uri"])
    print("Config URI:", submission["config_uri"])

    # execute_training_job returns execution metadata
    execution_name = submission["execution"]["execution_name"]

    if not isinstance(execution_name, str) or not execution_name:
        raise RuntimeError(
            f"Invalid Cloud Run execution name: {execution_name!r}. "
            "Check execute_training_job() in training_request.py."
        )

    print("Execution name:", execution_name)

    # ------------------------------------------------
    # 3. Check the execution status
    # ------------------------------------------------

    print("\n[2] Checking initial experiment status...")

    status = check_experiment(
        experiment_id=experiment_id,
        execution_name=execution_name,
    )

    print("Initial status:", status["status"])

    # ------------------------------------------------
    # 4. Wait for training completion
    # ------------------------------------------------

    print("\n[3] Waiting for training to complete...")

    result = wait_for_experiment(
        experiment_id=experiment_id,
        execution_name=execution_name,
        poll_interval=15,
        timeout=args.timeout,
    )

    # ------------------------------------------------
    # 5. Inspect training results
    # ------------------------------------------------

    print("\n========== TRAINING COMPLETED ==========")

    print("Experiment ID:", result["experiment_id"])
    print("Final status:", result["status"])

    print("\n--- Training Metrics ---")
    for metric, value in result["metrics"].items():
        print(f"{metric}: {value}")

    print("\n--- Hyperparameters tested ---")
    print(json.dumps(
        result["hyperparameters"],
        indent=2,
        default=str
    ))

    print("\n--- Cross-validation Results ---")
    cv_results = result["cv_results"]

    if isinstance(cv_results, pd.DataFrame):
        print(cv_results.to_string(index=False))
    else:
        print(cv_results)

    print("\n--- Model Artifact ---")
    print("Model GCS URI:", result["model_gcs_uri"])

    print("\n========== TEST PASSED ==========")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nTEST FAILED: {type(e).__name__}: {e}")
        raise
