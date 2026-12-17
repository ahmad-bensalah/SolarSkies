"""T0: SeaweedFS S3 works for raw objects and for Delta tables."""

import uuid

import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake

from solarskies.config import s3_settings
from solarskies.storage import ensure_bucket, s3_client

pytestmark = pytest.mark.infra


@pytest.fixture(scope="module")
def settings():
    s = s3_settings()
    ensure_bucket(settings=s)
    return s


def test_s3_roundtrip(settings):
    client = s3_client(settings)
    key = f"_test/{uuid.uuid4()}.txt"
    client.put_object(Bucket=settings.bucket, Key=key, Body=b"solarskies")
    body = client.get_object(Bucket=settings.bucket, Key=key)["Body"].read()
    client.delete_object(Bucket=settings.bucket, Key=key)
    assert body == b"solarskies"


def test_delta_roundtrip(settings):
    uri = settings.table_uri("_test", f"delta_{uuid.uuid4().hex}")
    data = pa.table({"id": [1, 2, 3], "pv_w": [0.0, 120.5, 340.0]})
    write_deltalake(uri, data, storage_options=settings.storage_options)
    write_deltalake(uri, data, mode="append", storage_options=settings.storage_options)

    dt = DeltaTable(uri, storage_options=settings.storage_options)
    assert dt.version() == 1
    assert dt.to_pyarrow_table().num_rows == 6
    # time travel to version 0
    assert DeltaTable(uri, version=0, storage_options=settings.storage_options).to_pyarrow_table().num_rows == 3


def test_settings_repr_hides_keys(settings):
    assert settings.secret_key not in repr(settings)
    assert settings.access_key not in repr(settings)
