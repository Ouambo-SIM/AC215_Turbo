import pandas as pd
from sklearn.preprocessing import StandardScaler, MinMaxScaler, RobustScaler

def make_training_set(data, target_col="sales_quantity"):
    if target_col not in data.columns:
        raise KeyError(f"Target column {target_col!r} not found")

    y = pd.to_numeric(data[target_col], errors="coerce")
    valid_rows = y.notna()

    # Exclude the target and metadata columns from the features.
    X = data.drop(columns=[target_col, "id"], errors="ignore")# kept "created_at" fror cross validation
    X = X.loc[valid_rows]

    categorical_cols = X.select_dtypes(
        include=["object", "category", "bool"]
    ).columns

    X = pd.get_dummies(
        X,
        columns=categorical_cols.remove("created_at") if "created_at" in categorical_cols else categorical_cols,
        dummy_na=True,
        dtype=int
    )
  

    def scale_features(data, method="standard", scaler=None):
        """Scale features and return (scaled_data, fitted_scaler)."""
        if method not in {"standard", "minmax", "robust"}:
            raise ValueError("method must be 'standard', 'minmax', or 'robust'")

        if scaler is None:
            scaler_class = {
                "standard": StandardScaler,
                "minmax": MinMaxScaler,
                "robust": RobustScaler,
            }[method]
            scaler = scaler_class()
            values = scaler.fit_transform(data)
        else:
            values = scaler.transform(data)

        if isinstance(data, pd.DataFrame):
            scaled = pd.DataFrame(values, index=data.index, columns=data.columns)
        else:
            scaled = values

        return scaled, scaler
    
   
    X_scaled, scaler = scale_features(X, method="standard")
    return X_scaled, y.loc[valid_rows],scaler

