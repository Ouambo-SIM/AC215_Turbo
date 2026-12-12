"""Optional W&B logging; disabled unless explicitly requested."""
def track_preprocessing(report:dict, cfg, snapshot_sha:str, enabled:bool=False):
    if not enabled:
        return None
    try:
        import wandb
    except ImportError as exc:
        raise RuntimeError("Install wandb to enable preprocessing tracking") from exc
    with wandb.init(project=cfg.wandb_project, job_type="preprocessing",
                    config={"customer_id":cfg.customer_id,"schema_version":cfg.version,"snapshot_sha256":snapshot_sha,"mode":cfg.features.mode}) as run:
        run.log({key:report[key] for key in ("input_rows","output_rows","feature_count")})
        return run.id
