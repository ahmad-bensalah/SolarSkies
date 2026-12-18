"""T3: stream path with a mock API and an in-memory broker (no network, no Redpanda needed).

test_token_refresh    an expired token triggers one re-login, then the call succeeds
test_poller_*         only new device readings are published
test_stream_replay    replaying the topic adds 0 rows; offsets are committed only after a successful write
"""

import json
import uuid
from datetime import UTC, datetime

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
    msg = to_message(reading("20261211120000"), datetime(2026, 12, 11, 11, tzinfo=UTC))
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
        r = to_message(reading(f"202612111{i:02d}000", p24=float(i)), datetime(2026, 12, 11, tzinfo=UTC))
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


# --- P1: dead letters, separate stream lineage, bounded MERGE, poller backoff ----------------------

class FakeDeadLetters:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send(self, message, error):
        if self.fail:
            raise RuntimeError("pv.dead unavailable")
        self.sent.append((message, error))


def test_to_rows_splits_bad_messages():
    from solarskies.stream.writer import to_rows
    good = messages(2)
    bad = [Message(b"{not json", 0, 10),
           Message(json.dumps({"ps_key": "x"}).encode(), 0, 11),                          # no device_time
           Message(json.dumps({**json.loads(good[0].value), "device_time": "yesterday"}).encode(), 0, 12)]
    table, dead = to_rows(good + bad, datetime(2026, 12, 11, tzinfo=UTC), "b1")
    assert table.num_rows == 2
    assert [m.offset for m, _ in dead] == [10, 11, 12]
    assert all(err for _, err in dead)


@pytest.mark.infra
def test_poison_message_goes_to_dlq(s3):
    s, uri = s3
    consumer = FakeConsumer([*messages(1), Message(b"\xff garbage", 0, 1), *messages(1, start=2)])
    dlq = FakeDeadLetters()
    assert run_once(consumer, uri, s, dead_letters=dlq) == 2
    assert [m.offset for m, _ in dlq.sent] == [1]
    assert consumer.committed == 3                        # the poison message no longer blocks the partition


@pytest.mark.infra
def test_offsets_not_committed_when_dlq_fails(s3):
    s, uri = s3
    consumer = FakeConsumer([Message(b"garbage", 0, 0)])
    with pytest.raises(RuntimeError):
        run_once(consumer, uri, s, dead_letters=FakeDeadLetters(fail=True))
    assert consumer.commits == 0


@pytest.mark.infra
def test_stream_lineage_is_its_own_table(s3):
    """The writer and the batch pipeline never commit to the same Delta table (no retries against each other)."""
    from solarskies.governance import Governance
    s, uri = s3
    gov = Governance(settings=s, prefix=("_test", uuid.uuid4().hex, "governance"))
    run_once(FakeConsumer(messages(2)), uri, s, gov=gov)
    opts = s.storage_options
    assert DeltaTable.is_deltatable(gov.uri("lineage_stream"), storage_options=opts)
    assert not DeltaTable.is_deltatable(gov.uri("lineage"), storage_options=opts)
    row = DeltaTable(gov.uri("lineage_stream"), storage_options=opts).to_pyarrow_table().to_pylist()[0]
    assert row["step"] == "bronze_stream" and row["rows"] == 2


@pytest.mark.infra
def test_merge_skips_old_files(s3):
    """Dedup only looks at files that can hold the batch's device_times; replays still add 0 rows."""
    from solarskies.stream.writer import write_micro_batch
    s, uri = s3
    for i in range(4):                                          # 4 earlier micro-batches -> 4 files
        write_micro_batch(messages(1, start=i), uri, s)
    stats = {}
    assert write_micro_batch(messages(1, start=5), uri, s, stats=stats) == 1
    assert stats["num_target_files_skipped_during_scan"] >= 3
    assert write_micro_batch([*messages(4), *messages(1, start=5)], uri, s) == 0   # full replay: nothing new


def test_poller_backoff():
    from solarskies.stream.poller import next_delay
    assert next_delay(0, 300) == 300                            # healthy: the normal interval
    assert [next_delay(n, 300) for n in range(1, 7)] == [30, 60, 120, 240, 300, 300]
    assert next_delay(3, 60) == 120                             # doubling from 30 s ...
    assert next_delay(9, 60) == 300                             # ... capped at max(interval, 5 min)
    assert next_delay(9, 900) == 900


def test_poller_loop_logs_and_backs_off(caplog):
    from solarskies.stream.poller import run_loop

    class Flaky:
        client = type("C", (), {"logins": 1})()
        last_device_time = None

        def __init__(self):
            self.calls = 0

        def poll_once(self):
            self.calls += 1
            if self.calls <= 2:
                raise ConnectionError("gateway down")
            return 1

    sleeps = []
    with caplog.at_level("ERROR", logger="poller"):
        run_loop(Flaky(), interval=300, sleep=sleeps.append, iterations=4)
    assert sleeps == [30, 60, 300, 300]
    assert sum("gateway down" in r.message for r in caplog.records) == 2


@pytest.mark.infra
def test_batch_ids_unique_within_a_second(s3):
    s, uri = s3
    from solarskies.stream.writer import write_micro_batch
    for i in range(3):                                     # three flushes well inside one second
        write_micro_batch(messages(1, start=i), uri, s)
    ids = DeltaTable(uri, storage_options=s.storage_options).to_pyarrow_table().column("_batch_id").to_pylist()
    assert len(set(ids)) == 3
