import numpy as np
import pandas as pd
from ..schemas.training_result_spec import TrainingResult

def predict_regression(
    result: TrainingResult,
    data: pd.DataFrame,
) -> pd.DataFrame:
    """Generate predictions using a trained regression pipeline."""

    df = data.copy()

    # Apply the same transformations used during training
    for transform in result.transformations:
        source = df[transform.source_feature]
        name = f"{transform.source_feature}_{transform.operation}"

        df[name] = (
            np.square(source)
            if transform.operation == "square"
            else np.log1p(source)
        )

    # Select features in the same order as training
    X = df[result.feature_columns]

    # Pipeline automatically applies fitted preprocessing
    predictions = result.model.predict(X)

    return pd.DataFrame({
        "prediction": predictions
    }, index=df.index)