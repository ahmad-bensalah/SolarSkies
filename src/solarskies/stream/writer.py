"""Micro-batch writer: consume pv.raw, flush every N minutes (or N messages) into bronze/pv_live.

- Raw readings as received (points kept as JSON), plus _batch_id / _source_file / _ingested_at.
- Idempotent: MERGE inserts only (ps_key, device_time) pairs not yet in the table, so a replay of
  the topic adds 0 rows.
- Offsets are committed only after the Delta commit succeeds (at-least-once + idempotent = exactly once
  in the table).
- A message that cannot be parsed goes to the dead-letter topic pv.dead with its error, so one bad
  message never blocks the partition. If pv.dead cannot be written, nothing is committed.
- The MERGE only reads files that can hold the batch's readings (device_time >= the batch minimum),
  so its cost stays flat as the table grows.
- Lineage goes to governance/lineage_stream: this process is the only writer of that table.
- About once a day it compacts and vacuums its own two tables (it is their only writer, so this is safe).

Run: uv run python -m solarskies.stream.writer [--flush-seconds 300] [--once]
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from solarskies import logs
from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.storage import check_commit_guard, ensure_bucket
from solarskies.stream.poller import TOPIC

LIVE_TABLE = ("bronze", "pv_live")
DEAD_TOPIC = "pv.dead"
DEVICE_TIME = "%Y%m%d%H%M%S"
log = logging.getLogger("writer")

LIVE_SCHEMA = pa.schema([
    ("ps_key", pa.string()), ("ps_id", pa.int64()), ("device_time", pa.timestamp("s")),
    ("dev_fault_status", pa.int64()), ("polled_at", pa.timestamp("us", tz="UTC")), ("points_json", pa.string()),
    ("_batch_id", pa.string()), ("_source_file", pa.string()), ("_ingested_at", pa.timestamp("us", tz="UTC")),
    ("_kafka_partition", pa.int32()), ("_kafka_offset", pa.int64()), ("_ingest_date", pa.string()),
])


@dataclass(frozen=True)
class Message:
    value: bytes
    partition: int
    offset: int


class Consumer(Protocol):
    def poll_batch(self, max_messages: int, timeout: float) -> list[Message]: ...
    def commit(self) -> None: ...


class DeadLetters(Protocol):
    def send(self, message: Message, error: str) -> None: ...


def _parse(m: Message, ingested_at: datetime, batch_id: str) -> dict:
    d = json.loads(m.value)
    if not isinstance(d, dict) or not isinstance(d.get("ps_key"), str):
        raise ValueError("ps_key missing")
    points = d.get("points", {})
    if not isinstance(points, dict):
        raise ValueError("points is not an object")
    return {
        "ps_key": d["ps_key"], "ps_id": d.get("ps_id"),
        "device_time": datetime.strptime(str(d.get("device_time")), DEVICE_TIME),
        "dev_fault_status": d.get("dev_fault_status"),
        "polled_at": datetime.fromisoformat(d["polled_at"]),
        "points_json": json.dumps(points, sort_keys=True),
        "_batch_id": batch_id, "_source_file": f"kafka://{TOPIC}/{m.partition}@{m.offset}",
        "_ingested_at": ingested_at, "_kafka_partition": m.partition, "_kafka_offset": m.offset,
        "_ingest_date": ingested_at.strftime("%Y-%m-%d"),
    }


def to_rows(messages: list[Message], ingested_at: datetime, batch_id: str) -> tuple[pa.Table, list[tuple[Message, str]]]:
    """Parse a micro-batch. Returns the valid rows and the messages that could not be parsed, with the error."""
    rows, dead = [], []
    for m in messages:
        try:
            rows.append(_parse(m, ingested_at, batch_id))
        except (ValueError, TypeError, KeyError) as e:      # json.JSONDecodeError and UnicodeDecodeError are ValueErrors
            dead.append((m, f"{type(e).__name__}: {e}"))
    table = pa.Table.from_pylist(rows, schema=LIVE_SCHEMA)
    # the same reading may arrive twice inside one batch: keep the first
    seen, keep = set(), []
    for i, (k, t) in enumerate(zip(table.column("ps_key").to_pylist(), table.column("device_time").to_pylist(), strict=True)):
        if (k, t) not in seen:
            seen.add((k, t))
            keep.append(i)
    return table.take(keep), dead


def merge_predicate(data: pa.Table) -> str:
    """Match on the key, and bound the target to the batch's earliest reading so that delta-rs skips every
    file whose device_time statistics are older (an exact bound: a matching row has the same device_time)."""
    earliest = min(data.column("device_time").to_pylist())
    return ("t.ps_key = s.ps_key AND t.device_time = s.device_time "
            f"AND t.device_time >= '{earliest:%Y-%m-%d %H:%M:%S}'")


def write_micro_batch(messages: list[Message], uri: str, settings: S3Settings, gov: Governance | None = None,
                      dead_letters: DeadLetters | None = None, stats: dict | None = None) -> int:
    """Write one micro-batch. Returns rows actually inserted (0 for a replay). Unparseable messages go to
    dead_letters first (or are logged and dropped when there is none); `stats` receives the MERGE metrics."""
    if not messages:
        return 0
    now = datetime.now(UTC)
    first = messages[0]       # the offset makes the id unique, even for two flushes in the same second
    batch_id = f"stream-{now:%Y%m%dT%H%M%S}-{first.partition}@{first.offset}"
    data, dead = to_rows(messages, now, batch_id)
    for m, error in dead:
        log.error("dead letter %d@%d: %s", m.partition, m.offset, error)
        if dead_letters is not None:
            dead_letters.send(m, error)
    opts = settings.storage_options
    inserted = 0
    if data.num_rows and not DeltaTable.is_deltatable(uri, storage_options=opts):
        write_deltalake(uri, data, partition_by=["_ingest_date"], storage_options=opts)
        inserted = data.num_rows
    elif data.num_rows:
        metrics = (
            DeltaTable(uri, storage_options=opts)
            .merge(source=data, predicate=merge_predicate(data), source_alias="s", target_alias="t")
            .when_not_matched_insert_all()
            .execute()
        )
        inserted = metrics.get("num_target_rows_inserted", 0)
        if stats is not None:
            stats.update(metrics)
    if gov and DeltaTable.is_deltatable(uri, storage_options=opts):
        gov.lineage("bronze_stream", target=uri, target_version=DeltaTable(uri, storage_options=opts).version(),
                    rows=inserted, batches=[batch_id], source=f"kafka://{TOPIC}", table="lineage_stream",
                    offsets=[f"{m.partition}@{m.offset}" for m in messages], dead_letters=len(dead))
    return inserted


def run_once(consumer: Consumer, uri: str, settings: S3Settings, max_messages: int = 500,
             timeout: float = 5.0, gov: Governance | None = None, dead_letters: DeadLetters | None = None) -> int:
    """Poll one micro-batch, write it (dead letters first), then commit the offsets, only if all of it succeeded."""
    messages = consumer.poll_batch(max_messages, timeout)
    inserted = write_micro_batch(messages, uri, settings, gov, dead_letters)
    if messages:
        consumer.commit()
    return inserted


MAINTAIN_EVERY_S = 24 * 3600


def maybe_maintain(last: float | None, now: float, uris: list[str], settings: S3Settings,
                   every_s: float = MAINTAIN_EVERY_S) -> float | None:
    """Compact + vacuum the stream's own tables when `every_s` has passed. Returns the new 'last' time."""
    if last is not None and now - last < every_s:
        return last
    from solarskies.maintenance import maintain
    for uri in uris:
        if DeltaTable.is_deltatable(uri, storage_options=settings.storage_options):
            m = maintain(uri, settings)
            log.info("maintenance %s: files %d -> %d, vacuumed %d", uri, m.files_before, m.files_after,
                     m.files_vacuumed)
    return now


class KafkaDeadLetters:
    """pv.dead: the original bytes, with the error and the source offset in the headers."""

    def __init__(self, brokers: str | None = None, topic: str = DEAD_TOPIC):
        from confluent_kafka import Producer
        self.topic = topic
        self._p = Producer({"bootstrap.servers": brokers or os.environ.get("REDPANDA_BROKERS", "127.0.0.1:19092"),
                            "enable.idempotence": True, "acks": "all"})

    def send(self, message: Message, error: str) -> None:
        self._p.produce(self.topic, value=message.value, headers={
            "error": error[:500], "source": f"{TOPIC}/{message.partition}@{message.offset}"})
        if self._p.flush(10):
            raise RuntimeError(f"{self.topic}: dead letter not acknowledged")


class KafkaConsumer:
    """Adapter from confluent_kafka.Consumer to the Consumer protocol (manual offset commits)."""

    def __init__(self, group: str = "solarskies-bronze", brokers: str | None = None, topic: str = TOPIC):
        from confluent_kafka import Consumer as _Consumer
        self._c = _Consumer({
            "bootstrap.servers": brokers or os.environ.get("REDPANDA_BROKERS", "127.0.0.1:19092"),
            "group.id": group, "enable.auto.commit": False, "auto.offset.reset": "earliest",
        })
        self._c.subscribe([topic])

    def poll_batch(self, max_messages: int, timeout: float) -> list[Message]:
        out = []
        for m in self._c.consume(num_messages=max_messages, timeout=timeout):
            if m.error():
                log.warning("kafka error: %s", m.error())
                continue
            out.append(Message(m.value(), m.partition(), m.offset()))
        return out

    def commit(self) -> None:
        self._c.commit(asynchronous=False)

    def close(self) -> None:
        self._c.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="Redpanda pv.raw -> bronze/pv_live (micro-batches)")
    ap.add_argument("--flush-seconds", type=int, default=int(os.environ.get("WRITER_FLUSH_SECONDS", "300")))
    ap.add_argument("--once", action="store_true", help="write one micro-batch and exit")
    args = ap.parse_args()
    logs.setup("%(asctime)s %(name)s %(message)s")
    s = s3_settings()
    ensure_bucket(settings=s)
    check_commit_guard(s)
    uri, consumer, gov, dlq = s.table_uri(*LIVE_TABLE), KafkaConsumer(), Governance(), KafkaDeadLetters()
    own_tables, last_maintained = [uri, gov.uri("lineage_stream")], time.time()   # first pass after a day
    try:
        while True:
            n = run_once(consumer, uri, s, timeout=10 if args.once else args.flush_seconds, gov=gov,
                         dead_letters=dlq)
            log.info("micro-batch: %d new row(s) in %s", n, "/".join(LIVE_TABLE))
            if args.once:
                break
            last_maintained = maybe_maintain(last_maintained, time.time(), own_tables, s)
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
