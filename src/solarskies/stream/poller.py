"""Poller: every SUNGROW_POLL_SECONDS, read the microinverter's real-time points and publish them to
Redpanda topic pv.raw (key = ps_key). A reading is published once: when the device has not reported
a new device_time (e.g. at night), nothing is sent. After a failed poll it retries sooner, then backs
off: 30 s, 60 s, 120 s ... up to max(interval, 5 min).

Run: uv run python -m solarskies.stream.poller [--once]
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from solarskies.stream.sungrow import SungrowClient

TOPIC = "pv.raw"
PS_KEY = os.environ.get("SUNGROW_PS_KEY", "1730443_55_1_1")
POINT_IDS = os.environ.get("SUNGROW_POINT_IDS", "13003,13119").split(",")
log = logging.getLogger("poller")


class Producer(Protocol):
    def produce(self, topic: str, key: bytes, value: bytes) -> None: ...
    def flush(self, timeout: float = ...) -> int: ...


def to_message(point: dict, polled_at: datetime) -> dict:
    """Keep the reading as received; only the metadata needed downstream is lifted out."""
    return {
        "ps_key": point["ps_key"],
        "ps_id": point.get("ps_id"),
        "device_time": point.get("device_time"),          # local time, yyyymmddHHMMSS
        "dev_fault_status": point.get("dev_fault_status"),
        "polled_at": polled_at.isoformat(),
        "points": {k: v for k, v in point.items() if k.startswith("p") and k[1:].isdigit()},
    }


class Poller:
    def __init__(self, client: SungrowClient, producer: Producer, ps_key: str = PS_KEY,
                 point_ids: list[str] | None = None, topic: str = TOPIC):
        self.client, self.producer, self.ps_key, self.topic = client, producer, ps_key, topic
        self.point_ids = point_ids or POINT_IDS
        self.last_device_time: str | None = None

    def poll_once(self) -> int:
        """One poll. Returns the number of messages published (0 when the reading is unchanged)."""
        sent = 0
        for point in self.client.realtime(self.ps_key, self.point_ids):
            msg = to_message(point, datetime.now(UTC))
            if msg["device_time"] is None or msg["device_time"] == self.last_device_time:
                continue
            self.producer.produce(self.topic, key=msg["ps_key"].encode(), value=json.dumps(msg).encode())
            self.last_device_time = msg["device_time"]
            sent += 1
        self.producer.flush(10)
        return sent


def kafka_producer():
    from confluent_kafka import Producer as KafkaProducer
    return KafkaProducer({"bootstrap.servers": os.environ.get("REDPANDA_BROKERS", "127.0.0.1:19092"),
                          "enable.idempotence": True, "acks": "all"})


FIRST_RETRY, MAX_BACKOFF = 30, 300


def next_delay(failures: int, interval: int) -> int:
    """Seconds to wait before the next poll after `failures` consecutive failures (0 = last poll worked)."""
    if failures == 0:
        return interval
    return min(FIRST_RETRY * 2 ** (failures - 1), max(interval, MAX_BACKOFF))


def run_loop(poller: Poller, interval: int, sleep: Callable[[float], None] = time.sleep,
             iterations: int | None = None) -> None:
    failures, i = 0, 0
    while iterations is None or i < iterations:
        i += 1
        try:
            n = poller.poll_once()
            failures = 0
            log.info("published %d message(s); device_time=%s; logins=%d", n, poller.last_device_time,
                     poller.client.logins)
        except Exception as e:  # the poller must survive any API or broker error
            failures += 1
            log.error("poll failed (%d in a row): %s: %s", failures, type(e).__name__, e)
        sleep(next_delay(failures, interval))


def main() -> None:
    ap = argparse.ArgumentParser(description="iSolarCloud -> Redpanda pv.raw")
    ap.add_argument("--once", action="store_true", help="poll once and exit")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    poller = Poller(SungrowClient(), kafka_producer())
    if args.once:
        log.info("published %d message(s)", poller.poll_once())
        return
    run_loop(poller, int(os.environ.get("SUNGROW_POLL_SECONDS", "300")))


if __name__ == "__main__":
    main()
