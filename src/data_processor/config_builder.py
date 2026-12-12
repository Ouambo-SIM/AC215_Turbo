"""Agent/trainer contract: derive and validate JSON from an approved customer schema."""
import hashlib
import json
from pathlib import Path
from .config import CustomerConfig, TrainerConfig
from .preprocessing import expected_columns

def generate_trainer_config(customer: CustomerConfig, output_columns: list[str] | None=None,
                            snapshot_sha256: str | None=None) -> TrainerConfig:
    f=customer.features
    cols=output_columns or expected_columns(customer)
    cols=[c for c in cols if c != f.target and c not in f.exclude]
    if not cols:
        raise ValueError("No features available for configuration")
    configured_categorical=set(f.categorical)
    configured_numeric=set(f.numeric)
    categorical=[]
    numerical=[]
    for col in cols:
        base=col.split("_lag",1)[0] if "_lag" in col else col
        if col in configured_categorical or base in configured_categorical:
            categorical.append(col)
        elif col in configured_numeric or base in configured_numeric:
            numerical.append(col)
        else:
            raise ValueError(f"Feature type not declared: {col}")
    return TrainerConfig(customer_id=customer.customer_id, numeric_features=numerical,
                         categorical_features=categorical, source_snapshot_sha256=snapshot_sha256)

def save_config(config: TrainerConfig, path: str | Path) -> str:
    data=config.model_dump_json(indent=2)
    target=Path(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(data+"\n", encoding="utf-8")
    return hashlib.sha256(data.encode("utf-8")).hexdigest()
