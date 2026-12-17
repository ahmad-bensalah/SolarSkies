"""T3: stream path with a mock API and an in-memory broker (no network, no Redpanda needed).

test_token_refresh    an expired token triggers one re-login, then the call succeeds
test_poller_*         only new device readings are published
test_stream_replay    replaying the topic adds 0 rows; offsets are committed only after a successful write
"""

import json
import uuid
from datetime import datetime, timezone

import pytest
from deltalake import DeltaTable

from solarskies.config import s3_settings
from solarskies.storage import ensure_bucket
from solarskies.stream.poller import Poller, to_message
from solarskies.stream.sungrow import SungrowClient, SungrowError, SungrowSettings
from solarskies.stream.writer import Message, run_once

SETTINGS = SungrowSettings("https://api.test", "appkey", "access", "account", "password")


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeAPI:
    """Mimics the iSolarCloud endpoints. Tokens listed in `expired` are rejected."""

    def __init__(self, readings):
        self.readings, self.expired, self.logins, self.calls = list(readings), set(), 0, []

    def post(self, url, json, headers, timeout):
        path = url.removeprefix("https://api.test")
        self.calls.append(path)
        assert headers["x-access-key"] == "access" and json["appkey"] == "appkey"
        if path == "/openapi/login":
            self.logins += 1
            return FakeResponse({"result_code": "1", "result_data": {"token": f"t{self.logins}"}})
        if json["token"] in self.expired:
            return FakeResponse({"result_code": "E00003", "result_msg": "token invalid", "result_data": None})
        reading = self.readings[0] if len(self.readings) == 1 else self.readings.pop(0)
        return FakeResponse({"result_code": "1", "result_data": {
            "fail_ps_key_list": [], "device_point_list": [{"device_point": reading}]}})


def reading(device_time, p24=512.0):
    return {"ps_key": "1730443_55_1_1", "ps_id": 1730443, "device_time": device_time,
            "dev_fault_status": 4, "uuid": 1, "p24": p24, "p25": None, "communication_dev_sn": "x"}


class FakeProducer:
    def __init__(self):
        self.messages = []

    def produce(self, topic, key, value):
        self.messages.append((topic, key, value))

    def flush(self, timeout=None):
        return 0


def test_token_refresh():
    api = FakeAPI([reading("20261211120000")])
    client = SungrowClient(SETTINGS, session=api)
    client.realtime("1730443_55_1_1", ["13003"])
    assert client.logins == 1
    api.expired.add("t1")                              # the token expires on the server
    points = client.realtime("1730443_55_1_1", ["13003"])
    assert client.logins == 2 and client.token == "t2"
    assert points[0]["p24"] == 512.0


def test_token_refresh_gives_up_after_one_retry():
    api = FakeAPI([reading("20261211120000")])
    client = SungrowClient(SETTINGS, session=api)
    api.expired.update({"t1", "t2", "t3"})
    with pytest.raises(SungrowError):
        client.realtime("1730443_55_1_1", ["13003"])
    assert client.logins == 2


def test_settings_repr_hides_credentials():
    assert "password" not in repr(SETTINGS) and "access" not in repr(SETTINGS)


def test_poller_publishes_only_new_readings():
    api = FakeAPI([reading("20261211120000"), reading("20261211120000"), reading("20261211120500")])
    producer = FakeProducer()
    poller = Poller(SungrowClient(SETTINGS, session=api), producer)
    assert [poller.poll_once() for _ in range(3)] == [1, 0, 1]
    topic, key, value = producer.messages[0]
    msg = json.loads(value)
    assert topic == "pv.raw" and key == b"1730443_55_1_1"
    assert msg["points"] == {"p24": 512.0, "p25": None}            # only pNN points kept


def test_to_message_keeps_metadata():
    msg = to_message(reading("20261211120000"), datetime(2026, 12, 11, 11, tzinfo=timezone.utc))
    assert msg["device_time"] == "20261211120000" and msg["ps_id"] == 1730443


class FakeConsumer:
    """In-memory broker partition: poll_batch returns from the committed offset; commit moves it."""

    def __init__(self, messages):
        self.log, self.committed, self.position, self.commits = messages, 0, 0, 0

    def poll_batch(self, max_messages, timeout):
        batch = self.log[self.committed:self.committed + max_messages]
        self.position = self.committed + len(batch)
        return batch

    def commit(self):
        self.committed, self.commits = self.position, self.commits + 1


def messages(n, start=0):
    out = []
    for i in range(start, start + n):
        r = to_message(reading(f"202612111{i:02d}000", p24=float(i)), datetime(2026, 12, 11, tzinfo=timezone.utc))
        out.append(Message(json.dumps(r).encode(), 0, i))
    return out


@pytest.fixture
def s3():
    s = s3_settings()
    ensure_bucket(settings=s)
    return s, s.table_uri("_test", uuid.uuid4().hex, "pv_live")


@pytest.mark.infra
def test_stream_replay(s3):
    s, uri = s3
    msgs = messages(6)
    first = FakeConsumer(msgs)
    assert run_once(first, uri, s, max_messages=4) == 4
    assert run_once(first, uri, s, max_messages=4) == 2
    assert first.committed == 6

    replay = FakeConsumer(msgs + msgs[:3])                # new consumer group re-reads everything + duplicates
    while replay.committed < len(replay.log):
        assert run_once(replay, uri, s, max_messages=5) == 0
    t = DeltaTable(uri, storage_options=s.storage_options).to_pyarrow_table()
    assert t.num_rows == 6
    assert sorted(t.column("_kafka_offset").to_pylist()) == list(range(6))
    for col in ("_batch_id", "_source_file", "_ingested_at"):
        assert t.column(col).null_count == 0


@pytest.mark.infra
def test_offsets_not_committed_when_write_fails(s3, monkeypatch):
    s, uri = s3
    consumer = FakeConsumer(messages(3))
    import solarskies.stream.writer as writer

    def boom(*a, **k):
        raise RuntimeError("S3 down")
    monkeypatch.setattr(writer, "write_micro_batch", boom)
    with pytest.raises(RuntimeError):
        writer.run_once(consumer, uri, s)
    assert consumer.commits == 0 and consumer.committed == 0   # the batch will be re-read
