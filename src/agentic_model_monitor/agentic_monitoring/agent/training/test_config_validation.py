from pathlib import Path
import json
from training.trainer.task import RunConfig, build_model, validate_model_grid

with open(Path(__file__).with_name("sample_training_config.json")) as f:
    config = RunConfig.model_validate(json.load(f))

model = build_model(config)

validate_model_grid(
    model,
    config.param_grid,
    is_xgboost=(config.model_name == "xgboost")
)

print("Configuration valid!")
print("Model:", model)