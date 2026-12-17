"""T8: Superset is healthy, reads the DuckDB snapshot, and the dashboard has its charts.

Needs: docker compose --profile dashboard up -d, then solarskies.analysis and solarskies.dashboard.
Skipped when Superset is not running.
"""

import os

import pytest
import requests

from solarskies import dashboard

pytestmark = pytest.mark.infra


def _up() -> bool:
    try:
        return requests.get(f"{dashboard.URL}/health", timeout=3).ok
    except requests.RequestException:
        return False


requires_superset = pytest.mark.skipif(not _up() or not os.environ.get("SUPERSET_ADMIN_PASSWORD"),
                                       reason="Superset not running")


@requires_superset
def test_superset_health():
    r = requests.get(f"{dashboard.URL}/health", timeout=5)
    assert r.ok and r.text.strip() == "OK"


@requires_superset
def test_dashboard_built_and_queryable():
    api = dashboard.Superset()
    result = dashboard.build(api)                       # idempotent: safe to re-run
    assert set(result["datasets"]) == set(dashboard.DATASETS)
    assert len(result["charts"]) == len(dashboard.CHARTS)

    rows = api.sql(result["database"], "SELECT count(*) AS n FROM daily_yield")
    assert rows[0]["n"] == 243
    rows = api.sql(result["database"], "SELECT round(sum(energy_kwh)) AS kwh FROM performance_ratio")
    assert 1000 < rows[0]["kwh"] < 1100

    dash = api._req("GET", f"dashboard/{result['dashboard']}/charts")["result"]
    assert len(dash) == len(dashboard.CHARTS)


@requires_superset
def test_duckdb_is_read_only_for_superset():
    api = dashboard.Superset()
    db = api.find("database", "database_name", dashboard.DB_NAME)
    with pytest.raises(RuntimeError):
        api.sql(db, "CREATE TABLE should_fail AS SELECT 1")
