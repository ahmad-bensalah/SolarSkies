"""Micro-batch writer: consume pv.raw, flush every N minutes (or N messages) into bronze/pv_live.

- Raw readings as received (points kept as JSON), plus _batch_id / _source_file / _ingested_at.
- Idempotent: MERGE inserts only (ps_key, device_time) pairs not yet in the table, so a replay of
  the topic adds 0 rows.
- Offsets are committed only after the Delta commit succeeds (at-least-once + idempotent = exactly once
  in the table).

Run: uv run python -m solarskies.stream.writer [--flush-seconds 300] [--once]
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.storage import ensure_bucket
from solarskies.stream.poller import TOPIC

LIVE_TABLE = ("bronze", "pv_live")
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


def to_rows(messages: list[Message], ingested_at: datetime, batch_id: str) -> pa.Table:
    rows = []
    for m in messages:
        d = json.loads(m.value)
        rows.append({
            "ps_key": d["ps_key"], "ps_id": d.get("ps_id"),
            "device_time": datetime.strptime(d["device_time"], "%Y%m%d%H%M%S"),
            "dev_fault_status": d.get("dev_fault_status"),
            "polled_at": datetime.fromisoformat(d["polled_at"]),
            "points_json": json.dumps(d.get("points", {}), sort_keys=True),
            "_batch_id": batch_id, "_source_file": f"kafka://{TOPIC}/{m.partition}@{m.offset}",
            "_ingested_at": ingested_at, "_kafka_partition": m.partition, "_kafka_offset": m.offset,
            "_ingest_date": ingested_at.strftime("%Y-%m-%d"),
        })
    table = pa.Table.from_pylist(rows, schema=LIVE_SCHEMA)
    # the same reading may arrive twice inside one batch: keep the first
    seen, keep = set(), []
    for i, (k, t) in enumerate(zip(table.column("ps_key").to_pylist(), table.column("device_time").to_pylist())):
        if (k, t) not in seen:
            seen.add((k, t)); keep.append(i)
    return table.take(keep)


def write_micro_batch(messages: list[Message], uri: str, settings: S3Settings,
                      gov: Governance | None = None) -> int:
    """Write one micro-batch. Returns rows actually inserted (0 for a replay)."""
    if not messages:
        return 0
    now = datetime.now(timezone.utc)
    batch_id = "stream-" + now.strftime("%Y%m%dT%H%M%S")
    data = to_rows(messages, now, batch_id)
    opts = settings.storage_options
    if not DeltaTable.is_deltatable(uri, storage_options=opts):
        write_deltalake(uri, data, partition_by=["_ingest_date"], storage_options=opts)
        inserted = data.num_rows
    else:
        metrics = (
            DeltaTable(uri, storage_options=opts)
            .merge(source=data, predicate="t.ps_key = s.ps_key AND t.device_time = s.device_time",
                   source_alias="s", target_alias="t")
            .when_not_matched_insert_all()
            .execute()
        )
        inserted = metrics.get("num_target_rows_inserted", 0)
    if gov:
        gov.lineage("bronze_stream", target=uri, target_version=DeltaTable(uri, storage_options=opts).version(),
                    rows=inserted, batches=[batch_id], source=f"kafka://{TOPIC}",
                    offsets=[f"{m.partition}@{m.offset}" for m in messages])
    return inserted


def run_once(consumer: Consumer, uri: str, settings: S3Settings, max_messages: int = 500,
             timeout: float = 5.0, gov: Governance | None = None) -> int:
    """Poll one micro-batch, write it, then commit the offsets (only if the write succeeded)."""
    messages = consumer.poll_batch(max_messages, timeout)
    inserted = write_micro_batch(messages, uri, settings, gov)
    if messages:
        consumer.commit()
    return inserted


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
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    s = s3_settings()
    ensure_bucket(settings=s)
    uri, consumer, gov = s.table_uri(*LIVE_TABLE), KafkaConsumer(), Governance()
    try:
        while True:
            n = run_once(consumer, uri, s, timeout=10 if args.once else args.flush_seconds, gov=gov)
            log.info("micro-batch: %d new row(s) in %s", n, "/".join(LIVE_TABLE))
            if args.once:
                break
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
