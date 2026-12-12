"""Safe agent-ready functions; framework adapters may decorate these functions."""
from pathlib import Path
from .config import load_customer_config, load_trainer_config
from .config_builder import generate_trainer_config, save_config
from .preprocessor_builder import preprocessor_builder

def tool(func):
    """Lightweight registry decorator (not an LLM runtime)."""
    func.agent_tool = True
    return func

@tool
def create_preprocessor_config(customer_config_path:str, output_path:str) -> dict:
    """Build validated JSON config from an approved local YAML path."""
    base=Path("configs").resolve()
    path=Path(customer_config_path).resolve()
    output=Path(output_path).resolve()
    if not path.is_relative_to(base) or not output.is_relative_to(base):
        raise ValueError("Agent may only read/write approved configs/ paths")
    customer=load_customer_config(path)
    cfg=generate_trainer_config(customer)
    sha=save_config(cfg,output)
    return {"customer_id":cfg.customer_id,"config_path":str(output),"sha256":sha,"feature_count":len(cfg.numeric_features)+len(cfg.categorical_features)}

@tool
def inspect_preprocessor_config(config_path:str)->dict:
    """Validate and summarize an existing trainer JSON; never execute code."""
    path=Path(config_path).resolve()
    if not path.is_relative_to(Path("configs").resolve()):
        raise ValueError("Only configs/ paths are allowed")
    cfg=load_trainer_config(path)
    transformer=preprocessor_builder(cfg)
    return {"customer_id":cfg.customer_id,"features":len(cfg.numeric_features)+len(cfg.categorical_features),"transformers":[x[0] for x in transformer.transformers]}

@tool
def publish_preprocessor_config(config_path: str, bucket_name: str) -> dict:
    """Publish a validated JSON config under an immutable GCS name."""
    path = Path(config_path).resolve()
    if not path.is_relative_to(Path("configs").resolve()):
        raise ValueError("Only approved configs/ paths can be published")
    from .gcs_store import publish_config
    uri = publish_config(str(path), bucket_name)
    return {"config_uri": uri}

@tool
def run_preprocessing_from_snapshot(customer_config_path: str, snapshot_path: str) -> dict:
    """Process an existing, approved snapshot. No arbitrary SQL or commands."""
    config_path = Path(customer_config_path).resolve()
    snapshot = Path(snapshot_path).resolve()
    if not config_path.is_relative_to(Path("configs").resolve()):
        raise ValueError("Config must be inside configs/")
    if not snapshot.is_relative_to(Path("data/snapshots").resolve()) or snapshot.suffix != ".jsonl":
        raise ValueError("Only data/snapshots/*.jsonl is allowed")
    cfg = load_customer_config(config_path)
    from .pipeline_cli import preprocess
    out = f"data/processed/{cfg.customer_id}.parquet"
    rep = f"data/reports/{cfg.customer_id}.json"
    trainer = f"configs/generated/{cfg.customer_id}_trainer.json"
    preprocess(config_path, snapshot, out, rep, trainer, wandb=False)
    return {"customer_id":cfg.customer_id,"output":out,"report":rep,"trainer_config":trainer}
