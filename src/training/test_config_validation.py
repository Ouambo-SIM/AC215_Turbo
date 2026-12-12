import json
from trainer.task import RunConfig, build_model, validate_model_grid

with open("sample_training_config.json") as f:
    config = RunConfig.model_validate(json.load(f))

model = build_model(config)

validate_model_grid(
    model,
    config.param_grid,
    is_xgboost=(config.model_name == "xgboost")
)

print("Configuration valid!")
print("Model:", model)