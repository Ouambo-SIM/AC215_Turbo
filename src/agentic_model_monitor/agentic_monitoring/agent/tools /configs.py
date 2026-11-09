
from agents import function_tool

@function_tool
def get_experiment_policy() -> dict:
    """Return approved experiment types and execution constraints."""
    return {
        "experiments": {
            "same_model_retraining": {
                "description": (
                    "Retrain the production model using recent data "
                    "without changing its features or model family."
                ),
                "model_family": "linear_regression",
                "feature_source": "production"
            },
            "feature_engineering": {
                "description": (
                    "Use EDA to detect multicollinearity, investigate "
                    "redundant features, add approved lag features, "
                    "and test justified feature transformations."
                ),
                "model_family": "linear_regression",
                "feature_source": "production",
                "allowed_operations": [
                    "remove_redundant_features",
                    "add_lags",
                    "add_transformations"
                ],
                "requires_eda": True
            },
            "regularization": {
                "description": (
                    "Apply Ridge or Lasso to the best-performing "
                    "feature set obtained from Experiment B."
                ),
                "allowed_model_families": ["ridge", "lasso"],
                "feature_source": "best_experiment_b",
                "keep_features_fixed": True,
                "hyperparameter_search": {
                    "ridge": {"alpha": [0.1, 1.0, 10.0]},
                    "lasso": {"alpha": [0.01, 0.1, 1.0]}
                }
            }
        },

        "production_features": [
            "lag_1", "lag_2", "lag_7",
            "price", "promotion"
        ],

        "feature_engineering": {
            "preserve_production_features_by_default": True,
            "allow_feature_removal": True,
            "feature_removal_requires_eda": True,
            "max_lag_days": 56,
            "allowed_lag_source": "sales",
            "allowed_transformations": [
                "square",
                "log1p"
            ],
            "transformable_features": [
                "price"
            ],
            "require_leakage_safe_features": True
        },

        "training_window_days": {
            "value": 365,
            "description": (
                "Use the most recent 365 days of approved "
                "historical training data."
            )
        },

        "validation": {
            "strategy": "rolling_origin",
            "forecast_horizon_days": 28,
            "same_folds_for_all_experiments": True
        },

        "experiment_budget": {
            "max_experiments": 3,
            "max_trials_per_experiment": 3
        },

        "acceptance": {
            "policy_id": "retail_acceptance_v1",
            "minimum_relative_wape_improvement": {
                "value": 0.05,
                "description": (
                    "Candidate WAPE must be at least 5% lower "
                    "than baseline WAPE on identical validation folds."
                )
            }
        },

        "deployment": {
            "requires_human_approval": True
        }
    }
