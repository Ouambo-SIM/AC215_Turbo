"""Resolve the latest W&B model artifact. MODEL_ARTIFACT is a W&B artifact path.

Example: entity/project/model-name:latest
For a W&B Registry collection, use its supported artifact path/alias instead.
"""
import wandb


def latest_model_artifact(artifact_path: str) -> dict:
    api = wandb.Api()
    artifact = api.artifact(artifact_path, type="model")
    return {
        "artifact_path": artifact_path,
        "artifact_id": artifact.id,
        "artifact_version": artifact.version,
        "artifact_digest": artifact.digest,
        "metadata": artifact.metadata,
    }
