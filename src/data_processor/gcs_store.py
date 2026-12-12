"""Immutable GCS configuration publishing; optional google-cloud-storage dependency."""
import hashlib
import os
from pathlib import Path

def publish_config(local_json_path: str, bucket_name: str) -> str:
    """Upload a config by SHA256; require explicit approved bucket."""
    allowed = os.environ.get("PREPROCESS_CONFIG_BUCKET", "")
    if not allowed or bucket_name != allowed:
        raise ValueError("Destination bucket is not approved")
    raw = Path(local_json_path).read_bytes()
    import json
    from .config import TrainerConfig
    cfg=TrainerConfig.model_validate(json.loads(raw))
    digest=hashlib.sha256(raw).hexdigest()
    key=f"preprocessing-configs/{cfg.customer_id}/{digest}.json"
    try:
        from google.cloud import storage
    except ImportError as exc:
        raise RuntimeError("Install google-cloud-storage to publish configurations") from exc
    blob=storage.Client().bucket(bucket_name).blob(key)
    blob.upload_from_string(raw, content_type="application/json", if_generation_match=0)
    return f"gs://{bucket_name}/{key}"
