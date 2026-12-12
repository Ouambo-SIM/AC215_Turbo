"""Pure mock tests for object-store helper behavior; never authenticate with GCP."""
import json
from unittest.mock import MagicMock

import pandas as pd
import pytest

from agentic_monitoring.agent.tools.utilities import GSBucketSync


@pytest.fixture
def store():
    # Bypass __init__, which normally acquires cloud credentials.
    obj = object.__new__(GSBucketSync)
    obj.bucket_name = "test-bucket"
    obj.bucket = MagicMock()
    return obj


def test_upload_missing_file_raises(store, tmp_path):
    with pytest.raises(FileNotFoundError):
        store.write_text_to_bucket(str(tmp_path / "missing.txt"), "data/file.txt")


def test_upload_file_does_not_overwrite_by_default(store, tmp_path):
    p = tmp_path / "sample.txt"
    p.write_text("test")
    assert store.write_text_to_bucket(str(p), "objects/sample.txt") == "gs://test-bucket/objects/sample.txt"
    blob = store.bucket.blob.return_value
    blob.upload_from_filename.assert_called_once_with(str(p), if_generation_match=0)


def test_upload_file_can_overwrite(store, tmp_path):
    p = tmp_path / "sample.txt"
    p.write_text("test")
    store.write_text_to_bucket(str(p), "objects/sample.txt", overwrite=True)
    store.bucket.blob.return_value.upload_from_filename.assert_called_once_with(str(p), if_generation_match=None)


def test_download_creates_parent_folder(store, tmp_path):
    dst = tmp_path / "nested" / "file.json"
    assert store.read_from_bucket("objects/sample.json", str(dst)) == str(dst)
    assert dst.parent.is_dir()
    store.bucket.blob.return_value.download_to_filename.assert_called_once_with(str(dst))


def test_dataframe_upload_is_csv(store):
    uri = store.write_pdf_to_bucket(pd.DataFrame({"x": [1, 2]}), "reports/data.csv")
    assert uri == "gs://test-bucket/reports/data.csv"
    call = store.bucket.blob.return_value.upload_from_string.call_args
    assert "x\n1\n2" in call.args[0]
    assert call.kwargs["content_type"] == "text/csv"


def test_json_upload_and_read(store):
    data = {"score": 0.9}
    assert store.write_json_to_bucket(data, "reports/metrics.json", overwrite=True) == "gs://test-bucket/reports/metrics.json"
    call = store.bucket.blob.return_value.upload_from_string.call_args
    assert json.loads(call.args[0]) == data
    assert call.kwargs["if_generation_match"] is None
    store.bucket.blob.return_value.download_as_text.return_value = '{"score": 0.9}'
    assert store.read_json_from_bucket("reports/metrics.json") == data
