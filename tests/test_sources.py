"""T1: the 8 monthly batches have the expected schema and row counts."""

import calendar
from datetime import datetime, timedelta

import pyarrow.compute as pc
import pytest

from solarskies.sources import BATCHES, SCHEMA_V1, SCHEMA_V2, batch, read_batch

pytestmark = pytest.mark.skipif(
    not all(b.path.exists() for b in BATCHES), reason="data/raw not present (gitignored)"
)


@pytest.mark.parametrize("b", BATCHES, ids=lambda b: b.batch_id)
def test_schema(b):
    t = read_batch(b)
    assert t.schema == b.schema


def test_schema_versions():
    assert [b.schema_version for b in BATCHES] == [1] * 6 + [2] * 2
    assert SCHEMA_V2.names == [*SCHEMA_V1.names, "PV_imputed"]


@pytest.mark.parametrize("b", BATCHES, ids=lambda b: b.batch_id)
def test_counts(b):
    year, month = map(int, b.batch_id.split("-"))
    hours = calendar.monthrange(year, month)[1] * 24
    ts = read_batch(b).column("Timestamp")

    assert len(ts) == hours
    assert pc.count_distinct(ts).as_py() == hours
    assert pc.min(ts).as_py() == datetime(year, month, 1)
    assert pc.max(ts).as_py() == datetime(year, month, 1) + timedelta(hours=hours - 1)


def test_total_rows():
    assert sum(read_batch(b).num_rows for b in BATCHES) == 5832


@pytest.mark.realdata
def test_imputed_only_in_jul_aug():
    assert pc.sum(read_batch(batch("2026-07")).column("PV_imputed")).as_py() == 22
    assert pc.sum(read_batch(batch("2026-08")).column("PV_imputed")).as_py() == 15


def test_unknown_batch():
    with pytest.raises(KeyError):
        batch("2026-13")
