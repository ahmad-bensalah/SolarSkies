"""Concurrent Delta commits on SeaweedFS: delta-rs writes each commit with If-None-Match: *, and the store
must refuse the second writer of a version so that delta-rs retries instead of overwriting."""

import multiprocessing as mp
import uuid
from datetime import UTC, datetime

import pyarrow as pa
import pytest
from botocore.exceptions import ClientError
from deltalake import DeltaTable, write_deltalake

from solarskies import health, storage

WRITERS, COMMITS = 2, 10


class IgnoresConditions:
    """An S3 client whose store accepts every PUT, as a store without conditional writes would."""

    def put_object(self, **kwargs):
        return {}

    def delete_object(self, **kwargs):
        return {}


class RefusesSecond:
    def __init__(self):
        self.keys = set()

    def put_object(self, Key, IfNoneMatch=None, **kwargs):
        if IfNoneMatch == "*" and Key in self.keys:
            raise ClientError({"Error": {"Code": "PreconditionFailed"},
                               "ResponseMetadata": {"HTTPStatusCode": 412}}, "PutObject")
        self.keys.add(Key)
        return {}

    def delete_object(self, Key, **kwargs):
        self.keys.discard(Key)
        return {}


@pytest.fixture
def fake_settings():
    from solarskies.config import S3Settings
    return S3Settings("http://store.invalid", "k", "s", "bucket")


def test_guard_refuses_a_store_that_ignores_conditions(monkeypatch, fake_settings):
    monkeypatch.setattr(storage, "s3_client", lambda s: IgnoresConditions())
    with pytest.raises(storage.CommitGuardError):
        storage.check_commit_guard(fake_settings)


def test_guard_accepts_a_store_that_refuses_the_second_write(monkeypatch, fake_settings):
    client = RefusesSecond()
    monkeypatch.setattr(storage, "s3_client", lambda s: client)
    storage.check_commit_guard(fake_settings)
    assert client.keys == set()                     # the probe object is removed


def test_health_alerts_on_a_broken_guard(monkeypatch, fake_settings):
    monkeypatch.setattr(storage, "s3_client", lambda s: IgnoresConditions())
    rows = health.evaluate(health.measure_guard(fake_settings), datetime.now(UTC), health.Thresholds())
    assert [(r["metric"], r["alert"]) for r in rows] == [("commit_guard", True)]


@pytest.mark.infra
def test_seaweedfs_honours_the_guard():
    storage.check_commit_guard()


def _append(uri: str, writer: int, start) -> None:
    from solarskies.config import s3_settings
    opts = s3_settings().storage_options
    start.wait()
    for i in range(COMMITS):
        write_deltalake(uri, pa.table({"writer": [writer], "i": [i]}), mode="append", storage_options=opts)


@pytest.mark.infra
def test_concurrent_writers_lose_no_commit():
    from solarskies.config import s3_settings
    s = s3_settings()
    storage.ensure_bucket(settings=s)
    uri = s.table_uri("_test", uuid.uuid4().hex, "race")
    write_deltalake(uri, pa.table({"writer": [0], "i": [0]}), storage_options=s.storage_options)
    ctx = mp.get_context("spawn")                   # the delta-rs runtime does not survive fork
    with ctx.Manager() as m:
        start = m.Event()
        procs = [ctx.Process(target=_append, args=(uri, w, start)) for w in range(1, WRITERS + 1)]
        for p in procs:
            p.start()
        start.set()
        for p in procs:
            p.join(120)
        assert [p.exitcode for p in procs] == [0] * WRITERS
    dt = DeltaTable(uri, storage_options=s.storage_options)
    assert dt.to_pyarrow_table().num_rows == 1 + WRITERS * COMMITS
    assert dt.version() == WRITERS * COMMITS
