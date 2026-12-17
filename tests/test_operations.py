"""P4: maintenance, the batch lock, health checks."""

import threading
import time
import uuid

import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake

from solarskies import maintenance
from solarskies.lock import LockTimeout, batch_lock


def test_batch_lock_excludes_a_second_job(tmp_path):
    path = tmp_path / "batch.lock"
    held = threading.Event()
    release = threading.Event()

    def first():
        with batch_lock(path=path):
            held.set()
            release.wait(5)

    t = threading.Thread(target=first)
    t.start()
    held.wait(5)
    with pytest.raises(LockTimeout), batch_lock(timeout=1.5, path=path):
        pass
    release.set()
    t.join()
    with batch_lock(timeout=1, path=path):       # free again once the first job is done
        pass


@pytest.fixture
def s3():
    from solarskies.config import s3_settings
    from solarskies.storage import ensure_bucket
    s = s3_settings()
    ensure_bucket(settings=s)
    return s, ("_test", uuid.uuid4().hex)


@pytest.mark.infra
def test_maintenance_compacts_and_vacuums(s3, tmp_path, monkeypatch):
    s, root = s3
    opts = s.storage_options
    batch, live = s.table_uri(*root, "gold", "daily_yield"), s.table_uri(*root, "bronze", "pv_live")
    for uri in (batch, live):
        for i in range(6):
            write_deltalake(uri, pa.table({"k": [i]}), mode="append", storage_options=opts)
    monkeypatch.setattr("solarskies.lock.LOCK_FILE", tmp_path / "batch.lock")
    done = maintenance.run(settings=s, root="/".join(root), retention_hours=0)
    assert [m.table for m in done] == [batch]                     # stream tables belong to the writer
    m = done[0]
    assert (m.files_before, m.files_after, m.files_vacuumed) == (6, 1, 6)
    assert DeltaTable(batch, storage_options=opts).to_pyarrow_table().num_rows == 6
    assert len(DeltaTable(live, storage_options=opts).file_uris()) == 6


@pytest.mark.infra
def test_writer_maintains_its_own_tables_once_a_day(s3):
    from solarskies.stream.writer import maybe_maintain
    s, root = s3
    uri = s.table_uri(*root, "bronze", "pv_live")
    for i in range(4):
        write_deltalake(uri, pa.table({"k": [i]}), mode="append", storage_options=s.storage_options)
    now = time.time()
    assert maybe_maintain(now - 3600, now, [uri], s) == now - 3600        # not due: nothing happens
    assert len(DeltaTable(uri, storage_options=s.storage_options).file_uris()) == 4
    assert maybe_maintain(now - 90000, now, [uri], s) == now               # due: compacted
    assert len(DeltaTable(uri, storage_options=s.storage_options).file_uris()) == 1


# ---- 4.4 health ---------------------------------------------------------------------------------

from datetime import UTC, datetime, timedelta  # noqa: E402

from solarskies import health  # noqa: E402

NOON = datetime(2026, 12, 17, 11, 0, tzinfo=UTC)           # 12:00 in Sfax
MIDNIGHT = datetime(2026, 12, 17, 23, 0, tzinfo=UTC)


def alerts(metrics, now=NOON):
    return {r["metric"] for r in health.evaluate(metrics, now, health.Thresholds()) if r["alert"]}


def test_health_flags_stale_live():
    assert alerts({"live_age_min": 90}) == {"live_age_min"}
    assert alerts({"live_age_min": 10}) == set()
    assert alerts({"live_age_min": 600}, now=MIDNIGHT) == set()        # night: no readings expected


def test_health_thresholds_and_unmeasurable():
    ok = {"consumer_lag": 3, "dead_letters": 0, "batch_age_h": 2, "quarantine_pct": 1.7}
    assert alerts(ok) == set()
    assert alerts({**ok, "dead_letters": 1, "batch_age_h": 30}) == {"dead_letters", "batch_age_h"}
    assert alerts({**ok, "consumer_lag": None}) == {"consumer_lag"}     # silence is not "fine"


def test_notify_posts_once(monkeypatch):
    sent = []
    monkeypatch.setattr(health.requests, "post", lambda url, data, timeout, headers: sent.append((url, data)))
    rows = health.evaluate({"dead_letters": 2, "consumer_lag": 0}, NOON, health.Thresholds())
    assert health.notify([r for r in rows if r["alert"]], url="https://ntfy.example/topic") is True
    assert len(sent) == 1 and b"dead_letters" in sent[0][1]
    assert health.notify([], url="https://ntfy.example/topic") is False


@pytest.mark.infra
def test_health_measures_the_lake(s3):
    from solarskies.governance import Governance
    s, root = s3
    gov = Governance(settings=s, prefix=(*root, "governance"))
    gov.lineage("bronze", target=s.table_uri(*root, "bronze", "x"), target_version=0, rows=1, batches=["b"])
    now = datetime.now(UTC)
    rows = health.run(settings=s, now=now + timedelta(hours=3), kafka=False, root=root)
    by = {r["metric"]: r for r in rows}
    assert 2.9 < by["batch_age_h"]["value"] < 3.1 and not by["batch_age_h"]["alert"]
    assert by["live_age_min"]["value"] is None                           # no live table here
    recorded = DeltaTable(gov.uri("health"), storage_options=s.storage_options).to_pyarrow_table()
    assert recorded.num_rows == len(rows)


# ---- 4.5 logs -----------------------------------------------------------------------------------

def test_json_logs_carry_the_run_id(monkeypatch):
    import io
    import json
    import logging

    from solarskies import logs
    buf = io.StringIO()
    run_id = logs.setup(fmt="json", stream=buf)
    logging.getLogger("pipeline").info("silver +5 rows")
    try:
        raise ZeroDivisionError("division by zero")
    except ZeroDivisionError:
        logging.getLogger("writer").exception("write failed")
    lines = [json.loads(x) for x in buf.getvalue().splitlines()]
    assert [(x["component"], x["run_id"]) for x in lines] == [("pipeline", run_id), ("writer", run_id)]
    assert "ZeroDivisionError" in lines[1]["exc"]
    logs.setup()                                  # back to plain text for the other tests
