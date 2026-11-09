from agents import function_tool

@function_tool
def evaluate_experiment(experiment_id: str) -> dict:
    """Evaluate a completed experiment against its baseline."""

    baseline, candidate = load_experiment_results(experiment_id)

    return compare_models(
        baseline=baseline,
        candidate=candidate
    )