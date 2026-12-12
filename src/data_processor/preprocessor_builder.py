"""Public contract for Vertex AI trainer: JSON -> unfitted sklearn transformer."""
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler
from .config import TrainerConfig

def preprocessor_builder(config: dict | TrainerConfig) -> ColumnTransformer:
    """Create an UNFITTED transformer. Trainer must fit only training split."""
    cfg = config if isinstance(config, TrainerConfig) else TrainerConfig.model_validate(config)
    t = cfg.transformations
    numeric_steps = [("imputer", SimpleImputer(strategy=t.numeric))]
    if t.scaler == "standard":
        numeric_steps.append(("scaler", StandardScaler()))
    cat_steps = [("imputer", SimpleImputer(strategy=t.categorical, fill_value="missing"))]
    if t.encoder == "onehot":
        cat_steps.append(("encoder", OneHotEncoder(handle_unknown="ignore")))
    else:
        cat_steps.append(("encoder", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)))
    transformers = []
    if cfg.numeric_features:
        transformers.append(("numerical", Pipeline(numeric_steps), cfg.numeric_features))
    if cfg.categorical_features:
        transformers.append(("categorical", Pipeline(cat_steps), cfg.categorical_features))
    return ColumnTransformer(transformers, remainder="drop")
