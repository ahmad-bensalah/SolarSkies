"""T6: each demo asserts its expected result. Runs on a private Bronze/Silver built for the test."""

import uuid

import pytest

from solarskies import silver
from solarskies.bronze import load_all
from solarskies.config import s3_settings
from solarskies.demos import (
    demo_1_schema_evolution,
    demo_2_merge_correction,
    demo_3_gdpr_vacuum,
    demo_4_check_constraint,
    demo_5_time_travel,
    demo_6_optimize_zorder,
)
from solarskies.demos.common import DemoContext
from solarskies.sources import BATCHES
from solarskies.storage import ensure_bucket

pytestmark = [
    pytest.mark.infra,
    pytest.mark.skipif(not all(b.path.exists() for b in BATCHES), reason="data/raw not present"),
]


@pytest.fixture(scope="module")
def ctx():
    s = s3_settings()
    ensure_bucket(settings=s)
    run_id = uuid.uuid4().hex
    u = {k: s.table_uri("_test", run_id, k) for k in ("bronze", "silver", "quarantine")}
    load_all(uri=u["bronze"], settings=s)
    silver.run(settings=s, **u)
    return DemoContext(settings=s, prefix=("_test", run_id, "demo"), bronze=u["bronze"], silver=u["silver"])


def test_demo_1(ctx):
    r = demo_1_schema_evolution.run(ctx)
    assert r["column_before"] is False
    assert r["rejected_without_merge"] is not None
    assert r["column_after"] is True
    assert r["june_nulls"] == r["june_rows"] == 720
    assert r["july_imputed"] > 0


def test_demo_2(ctx):
    r = demo_2_merge_correction.run(ctx)
    assert r["rows_updated"] == 1
    assert r["value_now"] == r["new_value"] != r["old_value"]
    assert r["value_v0"] == r["old_value"]
    assert r["operation"] == "MERGE"
    assert r["reason"] == demo_2_merge_correction.REASON and r["ticket"] == "DEMO-2"
    assert r["rows"] == r["rows_before"]
    assert r["bronze_versions"] == 1 and r["quarantined"] == 0
    assert r["energy_now"] < r["energy_v0"]


def test_demo_3(ctx):
    r = demo_3_gdpr_vacuum.run(ctx)
    assert r["before"] > 0
    assert r["after"] == 0 and r["current_rows_for_day"] == 0
    assert r["still_in_v0"] == r["before"]
    assert r["files_removed"] >= 1
    assert r["v0_readable_after_vacuum"] is False
    for layer in ("bronze", "silver", "gold"):
        x = r["layers"][layer]
        assert x["before"] > 0 and x["after"] == 0 and x["still_in_v0"] == x["before"]
        assert x["v0_readable_after_vacuum"] is False
    assert r["layers"]["bronze"]["before"] == 24 and r["layers"]["gold"]["before"] == 1
    assert r["register_rows"] >= 3


def test_demo_4(ctx):
    r = demo_4_check_constraint.run(ctx)
    assert "delta.constraints.pv_total_non_negative" in r["constraints"]
    assert r["rejected"] is not None
    assert r["version_unchanged"] is True
    assert r["rows"] == r["rows_expected"]


def test_demo_5(ctx):
    r = demo_5_time_travel.run(ctx)
    assert [v for v, _ in r["history"]] == [0, 1, 2]
    assert r["rows_by_version"] == {0: 744, 1: 744 + 672, 2: 744 + 672 + 744}
    assert r["rows_at_first_mark"] == 744
    assert r["restore_version"] == 3 and r["last_operation"] == "RESTORE"
    assert r["rows_after_restore"] == 744


def test_demo_6(ctx):
    r = demo_6_optimize_zorder.run(ctx)
    assert r["files_before"] > r["files_after"]
    assert r["files_after"] == r["partitions"]
    assert r["same_data"] is True
    assert r["operation"] == "OPTIMIZE"


@pytest.mark.realdata
def test_demo_1_real_counts(ctx):
    assert demo_1_schema_evolution.run(ctx)["july_imputed"] == 22
