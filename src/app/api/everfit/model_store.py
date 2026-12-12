"""Per-workspace, versioned model files. Objects are never overwritten or deleted.

Layout:  <EVERFIT_MODEL_STORE_URI>/<workspace_id>/models/<model_id>/model<.pkl|.joblib>

The base is either gs://bucket/prefix (deployment) or a local directory (offline runs
and tests). The backend only copies bytes here; it never deserializes a model.
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path, PurePosixPath

ALLOWED_EXTENSIONS = (".joblib", ".pkl")


class ModelStoreError(RuntimeError):
    pass


def split_gs(uri: str) -> tuple[str, str]:
    if not uri.startswith("gs://") or "/" not in uri[5:]:
        raise ModelStoreError("Expected a gs://bucket/object URI.")
    bucket, name = uri[5:].split("/", 1)
    if not bucket or not name:
        raise ModelStoreError("Expected a gs://bucket/object URI.")
    return bucket, name


def model_extension(name: str) -> str:
    ext = PurePosixPath(name or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ModelStoreError("Model files must be .joblib or .pkl.")
    return ext


class ModelStore:
    def __init__(self, base_uri: str, gcs_client_factory=None):
        self.base = (base_uri or "").rstrip("/")
        if not self.base:
            raise ModelStoreError("EVERFIT_MODEL_STORE_URI is not configured.")
        self.is_gcs = self.base.startswith("gs://")
        self._client_factory = gcs_client_factory
        self._client = None

    def _gcs(self):
        if self._client is None:
            if self._client_factory is None:
                raise ModelStoreError("No Google Cloud Storage client configured.")
            self._client = self._client_factory()
        return self._client

    def uri_for(self, workspace_id: str, model_id: str, ext: str) -> str:
        return f"{self.base}/{workspace_id}/models/{model_id}/model{ext}"

    # ------------------------------------------------------------ write
    def put_bytes(self, workspace_id: str, model_id: str, ext: str, data: bytes) -> str:
        uri = self.uri_for(workspace_id, model_id, ext)
        if self.is_gcs:
            bucket, name = split_gs(uri)
            blob = self._gcs().bucket(bucket).blob(name)
            # if_generation_match=0: fail instead of overwriting an existing object.
            blob.upload_from_string(data, content_type="application/octet-stream",
                                    if_generation_match=0)
        else:
            path = Path(uri)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "xb") as handle:          # "x": never overwrite
                handle.write(data)
        return uri

    def copy_from(self, workspace_id: str, model_id: str, source_uri: str) -> str:
        """Copy an existing model (e.g. the shared demo reference model) into the workspace.
        The source object is only read, never modified."""
        ext = model_extension(source_uri)
        dest = self.uri_for(workspace_id, model_id, ext)
        if self.is_gcs and source_uri.startswith("gs://"):
            src_bucket_name, src_name = split_gs(source_uri)
            dst_bucket_name, dst_name = split_gs(dest)
            client = self._gcs()
            src_bucket = client.bucket(src_bucket_name)
            src_bucket.copy_blob(src_bucket.blob(src_name), client.bucket(dst_bucket_name),
                                 dst_name, if_generation_match=0)
            return dest
        if not self.is_gcs and not source_uri.startswith("gs://"):
            target = Path(dest)
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                raise ModelStoreError("Refusing to overwrite an existing model version.")
            shutil.copyfile(source_uri, target)
            return dest
        return self.put_bytes(workspace_id, model_id, ext, self.read_bytes(source_uri))

    # ------------------------------------------------------------ read
    def read_bytes(self, uri: str) -> bytes:
        if uri.startswith("gs://"):
            bucket, name = split_gs(uri)
            return self._gcs().bucket(bucket).blob(name).download_as_bytes()
        return Path(uri).read_bytes()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
