"""Strict, versioned configuration schemas shared by CLI, DVC and agent tools."""
from pathlib import Path
import json
import re
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

class SourceConfig(StrictModel):
    provider: str = "supabase"
    table: str = "sales_records"
    order_column: str = "id"
    batch_size: int = Field(default=500, ge=1, le=1000)
    max_rows: int = Field(default=5000, ge=1, le=100000)
    customer_column: str | None = None
    customer_value: str | None = None

    @model_validator(mode="after")
    def check_source(self):
        if self.provider != "supabase":
            raise ValueError("Only Supabase is supported")
        for value in [self.table, self.order_column, self.customer_column]:
            if value is not None and not NAME.fullmatch(value):
                raise ValueError(f"Invalid SQL identifier: {value!r}")
        if (self.customer_column is None) != (self.customer_value is None):
            raise ValueError("customer_column and customer_value must both be present")
        return self

class FeaturesConfig(StrictModel):
    mode: str = "nested_lags"  # nested_lags, raw_timeseries, flat
    current: list[str] = Field(default_factory=list)
    history: list[str] = Field(default_factory=list)
    lag_count: int = Field(default=128, ge=1, le=512)
    numeric: list[str] = Field(default_factory=list)
    categorical: list[str] = Field(default_factory=list)
    target: str | None = None
    date_column: str | None = None
    group_columns: list[str] = Field(default_factory=list)
    nonnegative: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=lambda: ["id", "created_at"])
    drop_incomplete_history: bool = True

    @model_validator(mode="after")
    def check_features(self):
        if self.mode not in {"nested_lags", "raw_timeseries", "flat"}:
            raise ValueError("mode must be nested_lags, raw_timeseries or flat")
        if self.mode == "nested_lags" and (not self.current or not self.history):
            raise ValueError("nested_lags requires current and history columns")
        if self.mode == "raw_timeseries" and (not self.date_column or not self.history):
            raise ValueError("raw_timeseries requires date_column and history features")
        for key in [*self.current, *self.history, *self.numeric, *self.categorical,
                    *self.group_columns, *self.nonnegative]:
            if not NAME.fullmatch(key):
                raise ValueError(f"Invalid feature name: {key!r}")
        if set(self.numeric) & set(self.categorical):
            raise ValueError("A feature cannot be numeric and categorical")
        return self

class CustomerConfig(StrictModel):
    version: int = 1
    customer_id: str
    source: SourceConfig
    features: FeaturesConfig
    wandb_project: str = "agentic-model-maintenance"

    @model_validator(mode="after")
    def check_customer(self):
        if self.version != 1 or not NAME.fullmatch(self.customer_id):
            raise ValueError("Unsupported version or invalid customer_id")
        return self

def load_customer_config(path: str | Path) -> CustomerConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Customer YAML must contain a mapping")
    return CustomerConfig.model_validate(data)

class ImputeConfig(StrictModel):
    numeric: str = "median"
    categorical: str = "most_frequent"
    scaler: str = "standard"  # standard, none
    encoder: str = "onehot"  # onehot, ordinal

class TrainerConfig(StrictModel):
    version: int = 1
    customer_id: str
    numeric_features: list[str]
    categorical_features: list[str]
    transformations: ImputeConfig = Field(default_factory=ImputeConfig)
    source_snapshot_sha256: str | None = None

    @model_validator(mode="after")
    def check_config(self):
        if self.version != 1:
            raise ValueError("Only trainer config version 1 supported")
        if not self.numeric_features and not self.categorical_features:
            raise ValueError("At least one model feature required")
        if len(self.numeric_features + self.categorical_features) != len(set(self.numeric_features + self.categorical_features)):
            raise ValueError("Duplicate or overlapping feature names")
        if self.transformations.numeric not in {"median", "mean", "most_frequent"}:
            raise ValueError("Unsupported numerical imputer")
        if self.transformations.categorical not in {"most_frequent", "constant"}:
            raise ValueError("Unsupported categorical imputer")
        if self.transformations.scaler not in {"standard", "none"}:
            raise ValueError("Unsupported scaler")
        if self.transformations.encoder not in {"onehot", "ordinal"}:
            raise ValueError("Unsupported encoder")
        for name in self.numeric_features + self.categorical_features:
            if not NAME.fullmatch(name):
                raise ValueError("Unsafe feature name")
        return self

def load_trainer_config(path: str | Path) -> TrainerConfig:
    return TrainerConfig.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))
