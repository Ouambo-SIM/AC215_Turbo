
"""Next-day regression trainer. ExperimentSpec is validated upstream."""


from ..schemas.experiment_spec import ExperimentSpec
import numpy as np
import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, Ridge, Lasso
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from .raw_data import get_supabase_data
from ..schemas.training_result_spec import TrainingResult


def train_regression(spec: ExperimentSpec,data: pd.DataFrame, n_folds=7):
    """Train next-day regression with time-series cross-validation."""

    # 1. Load data with pre-calculated lags
    df = data.copy()

    date_col = "created_at"
    target_col = "sales_quantity"

    df[date_col] = pd.to_datetime(df[date_col])
    df = df.sort_values(date_col).reset_index(drop=True)

    # 2. Apply requested feature transformations
    for transform in spec.transformations:
        source = df[transform.source_feature]
        name = f"{transform.source_feature}_{transform.operation}"

        df[name] = (
            np.square(source)
            if transform.operation == "square"
            else np.log1p(source)
        )

    features = list(spec.features)

    X = df[features]
    y = df[target_col]

    # 3. Preprocessing
    numeric = X.select_dtypes(include="number").columns.tolist()
    categorical = [col for col in features if col not in numeric]

    preprocess = ColumnTransformer([
        ("numeric", Pipeline([
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
        ]), numeric),

        ("categorical", Pipeline([
            ("impute", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]), categorical),
    ])

    # 4. Model factory
    def build_model(alpha):
        models = {
            "linear_regression": lambda: LinearRegression(),
            "ridge": lambda: Ridge(alpha=alpha),
            "lasso": lambda: Lasso(alpha=alpha, max_iter=10000),
        }

        return Pipeline([
            ("preprocess", preprocess),
            ("regressor", models[spec.model_family]()),
        ])

    # 5. Hyperparameter candidates
    alphas = (
        [None]
        if spec.model_family == "linear_regression"
        else spec.hyperparameter_search.alpha[:spec.max_trials]
    )

    # 6. Time-series cross-validation
    cv = TimeSeriesSplit(
        n_splits=n_folds,
        test_size=1,
        max_train_size=spec.training_window_days,
    )

    results = []

    for alpha in alphas:
        for fold, (train_idx, valid_idx) in enumerate(
            cv.split(X), start=1
        ):
            X_train = X.iloc[train_idx]
            X_valid = X.iloc[valid_idx]

            y_train = y.iloc[train_idx]
            y_valid = y.iloc[valid_idx]

            model = build_model(alpha)
            model.fit(X_train, y_train)

            prediction = model.predict(X_valid)
            actual = y_valid.to_numpy()

            error = actual - prediction

            results.append({
                "fold": fold,
                "date": df.iloc[valid_idx[0]][date_col],
                "alpha": alpha,
                "mae": float(np.mean(np.abs(error))),
                "wape": (
                    float(
                        np.sum(np.abs(error)) /
                        np.sum(np.abs(actual))
                    )
                    if np.sum(np.abs(actual))
                    else np.nan
                ),
                "bias": float(np.mean(error)),
            })

    # 7. Select best alpha
    trials = pd.DataFrame(results)

    best_index = (
        trials.groupby("alpha", dropna=False)["mae"]
        .mean()
        .idxmin()
    )

    best_alpha = (
        None if pd.isna(best_index)
        else float(best_index)
    )

    folds = trials[
        trials["alpha"].isna()
        if best_alpha is None
        else trials["alpha"] == best_alpha
    ].copy()

    # 8. Train final model on latest training window
    final_X = X.iloc[-spec.training_window_days:]
    final_y = y.iloc[-spec.training_window_days:]

    model = build_model(best_alpha)
    model.fit(final_X, final_y)

    # 9. Return final pipeline and validation metrics
    return  TrainingResult(
        model=model,
        metrics={
            metric: float(folds[metric].mean())
            for metric in ("mae", "wape", "bias")
        },
        folds=folds,
        selected_alpha=best_alpha,
        feature_columns=features,
        transformations=spec.transformations,
    )
