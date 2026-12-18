"""Health checks: measure, record in governance/health, alert when a threshold is crossed.

Metrics:
  live_age_min       minutes since the newest live reading (bronze/pv_live). Alerts only in daylight:
                     the poller sends nothing at night, when the device reports no new reading.
  consumer_lag       messages in pv.raw not yet committed by the writer's consumer group
  dead_letters       messages in pv.dead (any is worth a look)
  batch_age_h        hours since the batch pipeline last wrote (governance/lineage)
  quarantine_pct     quarantine rate of the latest Silver batch (governance/quality)
  commit_guard       1 when the object store accepts a second write under If-None-Match: * (concurrent
                     Delta commits could then be lost), 0 when it refuses it as it should

A metric that cannot be measured (Redpanda down, table missing) is recorded as null and raises its own
alert, so silence never means "fine". Alerts go to ntfy when NTFY_URL is set (e.g. https://ntfy.sh/<topic>),
and always to the log. Exit code 1 when there is an alert, so a systemd OnFailure= hook can react too.

Run: uv run python -m solarskies.health
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import requests
from deltalake import DeltaTable, write_deltalake

from solarskies import logs
from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.silver import UTC_OFFSET_HOURS
from solarskies.storage import CommitGuardError, check_commit_guard

log = logging.getLogger("health")
HEALTH_SCHEMA = pa.schema([
    ("checked_at", pa.timestamp("us", tz="UTC")), ("metric", pa.string()), ("value", pa.float64()),
    ("threshold", pa.float64()), ("alert", pa.bool_()), ("message", pa.string()),
])


@dataclass(frozen=True)
class Thresholds:
    live_age_min: float = 30
    consumer_lag: float = 50
    dead_letters: float = 0
    batch_age_h: float = 26           # the pipeline runs hourly; a day plus margin before alerting
    quarantine_pct: float = 20
    daylight_local: tuple[int, int] = (8, 17)
    commit_guard: float = 0

    @classmethod
    def from_env(cls) -> Thresholds:
        f = lambda name, default: float(os.environ.get(f"HEALTH_{name.upper()}", default))
        d = cls()
        return cls(f("live_age_min", d.live_age_min), f("consumer_lag", d.consumer_lag),
                   f("dead_letters", d.dead_letters), f("batch_age_h", d.batch_age_h),
                   float(os.environ.get("SOLARSKIES_MAX_QUARANTINE_PCT", d.quarantine_pct)))


def evaluate(metrics: dict[str, float | None], now: datetime, t: Thresholds) -> list[dict]:
    """Pure: metrics -> one row per metric, with alert and message."""
    local_hour = (now + timedelta(hours=UTC_OFFSET_HOURS)).hour
    daylight = t.daylight_local[0] <= local_hour < t.daylight_local[1]
    rows = []
    for name, value in metrics.items():
        limit = getattr(t, name)
        if value is None:
            alert, msg = True, f"{name}: could not be measured"
        elif name == "live_age_min" and not daylight:
            alert, msg = False, f"{name}: {value:.0f} min (night, not checked)"
        else:
            alert = value > limit
            msg = f"{name}: {value:g} {'>' if alert else '<='} {limit:g}"
        rows.append({"checked_at": now, "metric": name, "value": value, "threshold": float(limit),
                     "alert": alert, "message": msg})
    return rows


def _table(uri: str, opts: dict) -> pa.Table | None:
    return DeltaTable(uri, storage_options=opts).to_pyarrow_table() \
        if DeltaTable.is_deltatable(uri, storage_options=opts) else None


def measure_lake(settings: S3Settings, now: datetime, root: tuple[str, ...] = ()) -> dict[str, float | None]:
    opts, uri = settings.storage_options, lambda *p: settings.table_uri(*root, *p)
    out: dict[str, float | None] = {}
    live = _table(uri("bronze", "pv_live"), opts)
    if live is not None and live.num_rows:
        newest = pc.max(live.column("device_time")).as_py()                    # local time, naive
        newest_utc = newest.replace(tzinfo=UTC) - timedelta(hours=UTC_OFFSET_HOURS)
        out["live_age_min"] = round((now - newest_utc).total_seconds() / 60, 1)
    else:
        out["live_age_min"] = None
    lineage = _table(uri("governance", "lineage"), opts)
    out["batch_age_h"] = (round((now - pc.max(lineage.column("logged_at")).as_py()).total_seconds() / 3600, 2)
                          if lineage is not None and lineage.num_rows else None)
    quality = _table(uri("governance", "quality"), opts)
    if quality is not None and quality.num_rows:
        out["quarantine_pct"] = duckdb.sql("""
            WITH last AS (SELECT batch_id FROM quality ORDER BY logged_at DESC, batch_id DESC LIMIT 1)
            SELECT round(100.0 * max(q.rows_failed) / max(q.rows_checked), 2)
            FROM quality q JOIN last USING (batch_id)
            WHERE q.logged_at = (SELECT max(logged_at) FROM quality)
        """).fetchall()[0][0]
    else:
        out["quarantine_pct"] = None
    return out


def measure_guard(settings: S3Settings) -> dict[str, float | None]:
    try:
        check_commit_guard(settings)
        return {"commit_guard": 0.0}
    except CommitGuardError:
        return {"commit_guard": 1.0}
    except Exception as e:  # store unreachable: recorded as "could not be measured"
        log.warning("commit guard not checked: %s", e)
        return {"commit_guard": None}


def measure_kafka(brokers: str | None = None, group: str = "solarskies-bronze") -> dict[str, float | None]:
    """Consumer lag on pv.raw and the size of pv.dead; None for each when Redpanda cannot be reached."""
    try:
        from confluent_kafka import Consumer, TopicPartition
        c = Consumer({"bootstrap.servers": brokers or os.environ.get("REDPANDA_BROKERS", "127.0.0.1:19092"),
                      "group.id": group, "enable.auto.commit": False})
        try:
            def partitions(topic):
                md = c.list_topics(topic, timeout=5).topics.get(topic)
                return [] if md is None or md.error else [TopicPartition(topic, p) for p in md.partitions]
            lag = 0
            for tp in c.committed(partitions("pv.raw"), timeout=5):
                low, high = c.get_watermark_offsets(tp, timeout=5)
                lag += high - (tp.offset if tp.offset >= 0 else low)
            dead = sum(h - lo for lo, h in (c.get_watermark_offsets(tp, timeout=5) for tp in partitions("pv.dead")))
            return {"consumer_lag": float(lag), "dead_letters": float(dead)}
        finally:
            c.close()
    except Exception as e:  # Redpanda down or unreachable: recorded as "could not be measured"
        log.warning("kafka metrics unavailable: %s", e)
        return {"consumer_lag": None, "dead_letters": None}


def notify(alerts: list[dict], url: str | None = None) -> bool:
    url = url or os.environ.get("NTFY_URL")
    for a in alerts:
        log.error("ALERT %s", a["message"])
    if not alerts or not url:
        return False
    requests.post(url, data="\n".join(a["message"] for a in alerts).encode(), timeout=10,
                  headers={"Title": f"SolarSkies: {len(alerts)} alert(s)", "Priority": "high", "Tags": "warning"})
    return True


def run(settings: S3Settings | None = None, now: datetime | None = None, kafka: bool = True,
        thresholds: Thresholds | None = None, root: tuple[str, ...] = ()) -> list[dict]:
    s = settings or s3_settings()
    now = now or datetime.now(UTC)
    metrics = measure_lake(s, now, root) | measure_guard(s)
    if kafka:
        metrics |= measure_kafka()
    rows = evaluate(metrics, now, thresholds or Thresholds.from_env())
    gov = Governance(settings=s, prefix=(*root, "governance"))
    write_deltalake(gov.uri("health"), pa.Table.from_pylist(rows, schema=HEALTH_SCHEMA), mode="append",
                    storage_options=s.storage_options)
    return rows


def main() -> None:
    logs.setup()
    rows = run()
    for r in rows:
        log.info(("ALERT " if r["alert"] else "ok    ") + r["message"])
    alerts = [r for r in rows if r["alert"]]
    notify(alerts)
    if alerts:
        raise SystemExit(1)


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
