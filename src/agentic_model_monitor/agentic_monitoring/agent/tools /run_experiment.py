from agents import function_tool

@function_tool
def run_experiment(config: ExperimentConfig) -> dict:
    """Launch an approved model training experiment."""

    validated_config = validate_experiment_config(config)

    return submit_cloud_run_job(
        validated_config.model_dump()
    )