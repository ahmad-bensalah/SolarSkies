"""T8: build the SolarSkies dashboard in Superset through its REST API (idempotent: re-running updates
instead of duplicating).

    docker compose --profile dashboard up -d --build
    uv run python -m solarskies.analysis        # refresh data/solarskies.duckdb
    uv run python -m solarskies.dashboard       # database + datasets + charts + dashboard

Superset reads data/solarskies.duckdb read-only (mounted at /app/solarskies in the container).
"""

from __future__ import annotations

import json
import os

import requests

import solarskies.config  # noqa: F401  (loads .env)

URL = os.environ.get("SUPERSET_URL", "http://127.0.0.1:8088")
DB_NAME = "SolarSkies (DuckDB, Gold)"
DB_URI = "duckdb:////app/solarskies/solarskies.duckdb?access_mode=read_only"
DASHBOARD = "SolarSkies: PV production"
DATASETS = ["daily_yield", "performance_ratio", "weather_vs_pv", "silver_pv_hourly", "live_hourly", "energy_daily"]


def metric(sql: str, label: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": sql, "label": label}


def where(sql: str) -> dict:
    return {"clause": "WHERE", "expressionType": "SQL", "sqlExpression": sql}


CHARTS: list[dict] = [
    {"name": "Total energy, Jan-Aug 2026 (kWh)", "dataset": "performance_ratio", "viz_type": "big_number_total",
     "params": {"metric": metric("SUM(energy_kwh)", "kWh"), "y_axis_format": ",.0f"}},
    {"name": "Q1 Monthly energy (kWh)", "dataset": "performance_ratio", "viz_type": "echarts_timeseries_bar",
     "params": {"x_axis": "month", "metrics": [metric("SUM(energy_kwh)", "Energy (kWh)")],
                "x_axis_sort_asc": True, "show_value": True, "row_limit": 100}},
    {"name": "Daily energy (kWh)", "dataset": "daily_yield", "viz_type": "echarts_timeseries_line",
     "params": {"x_axis": "day", "time_grain_sqla": "P1D",
                "metrics": [metric("SUM(energy_kwh)", "Energy (kWh)"),
                            metric("SUM(insolation_kwh_m2)", "Insolation (kWh/m²)")], "row_limit": 1000}},
    {"name": "Q3 Output per W/m² by temperature (600-800 W/m², Apr-Aug)", "dataset": "weather_vs_pv",
     "viz_type": "echarts_timeseries_bar",
     "params": {"x_axis": "temp_band_c", "metrics": [metric("SUM(w_per_wm2 * hours) / SUM(hours)", "W per W/m²")],
                "adhoc_filters": [where("radiation_band_wm2 = 600 AND month >= '2026-04'"),
                                  {"clause": "HAVING", "expressionType": "SQL", "sqlExpression": "SUM(hours) >= 10"}],
                "x_axis_sort_asc": True, "show_value": True, "row_limit": 100}},
    {"name": "Q6 Inverter outage days", "dataset": "daily_yield", "viz_type": "table",
     "params": {"query_mode": "raw", "all_columns": ["day", "energy_kwh", "missing_daylight_hours", "insolation_kwh_m2"],
                "adhoc_filters": [where("inverter_outage")], "order_by_cols": [json.dumps(["day", True])],
                "row_limit": 100}},
    {"name": "Q7 Data reliability by month", "dataset": "performance_ratio", "viz_type": "table",
     "params": {"query_mode": "raw",
                "all_columns": ["month", "availability", "quarantined_hours", "imputed_hours", "filled_hours"],
                "order_by_cols": [json.dumps(["month", True])], "row_limit": 100}},
    {"name": "Q8 Performance ratio vs horizontal radiation (pr_ghi)", "dataset": "performance_ratio",
     "viz_type": "echarts_timeseries_line",
     "params": {"x_axis": "month", "metrics": [metric("AVG(pr_ghi)", "pr_ghi")], "x_axis_sort_asc": True,
                "markerEnabled": True, "row_limit": 100}},
    # live tiles: the stream path, refreshed each time the pipeline and analysis run
    {"name": "Live: mean power in the latest hour (W)", "dataset": "live_hourly", "viz_type": "big_number_total",
     "params": {"metric": metric("ARG_MAX(avg_power_w, hour_utc)", "W"), "y_axis_format": ",.0f"}},
    # big number with a daily trendline: it shows the latest day (Superset refuses sub-queries in custom SQL)
    {"name": "Live: energy on the latest day (kWh)", "dataset": "live_hourly", "viz_type": "big_number",
     "params": {"metric": metric("SUM(energy_kwh)", "kWh"), "y_axis_format": ",.2f",
                "x_axis": "day", "time_grain_sqla": "P1D", "show_trend_line": True}},
    {"name": "Energy per day, history and live (kWh)", "dataset": "energy_daily", "viz_type": "echarts_timeseries_bar",
     "params": {"x_axis": "day", "time_grain_sqla": "P1D", "metrics": [metric("SUM(energy_kwh)", "Energy (kWh)")],
                "groupby": ["source"], "stack": "Stack", "row_limit": 2000}},
]


class Superset:
    def __init__(self, url: str = URL, username: str = "admin", password: str | None = None):
        self.url, self.s = url.rstrip("/"), requests.Session()
        password = password or os.environ["SUPERSET_ADMIN_PASSWORD"]
        r = self.s.post(f"{self.url}/api/v1/security/login",
                        json={"username": username, "password": password, "provider": "db", "refresh": True})
        r.raise_for_status()
        self.s.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        csrf = self.s.get(f"{self.url}/api/v1/security/csrf_token/")
        csrf.raise_for_status()
        self.s.headers.update({"X-CSRFToken": csrf.json()["result"], "Referer": self.url})

    def _req(self, method: str, path: str, **kw) -> dict:
        r = self.s.request(method, f"{self.url}/api/v1/{path}", **kw)
        if not r.ok:
            raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:300]}")
        return r.json() if r.content else {}

    def find(self, kind: str, col: str, value: str) -> int | None:
        q = json.dumps({"filters": [{"col": col, "opr": "eq", "value": value}]})
        res = self._req("GET", f"{kind}/", params={"q": q}).get("result", [])
        return res[0]["id"] if res else None

    def upsert(self, kind: str, col: str, value: str, body: dict) -> int:
        existing = self.find(kind, col, value)
        if existing:
            self._req("PUT", f"{kind}/{existing}", json=body)
            return existing
        return self._req("POST", f"{kind}/", json=body)["id"]

    def sql(self, database_id: int, sql: str) -> list[dict]:
        return self._req("POST", "sqllab/execute/", json={"database_id": database_id, "sql": sql,
                                                          "runAsync": False, "schema": "main"}).get("data", [])


def build(api: Superset | None = None) -> dict:
    api = api or Superset()
    db_id = api.upsert("database", "database_name", DB_NAME, {
        "database_name": DB_NAME, "sqlalchemy_uri": DB_URI, "expose_in_sqllab": True, "allow_run_async": False})
    datasets = {}
    for name in DATASETS:
        ds = api.find("dataset", "table_name", name)
        if ds is None:
            ds = api._req("POST", "dataset/", json={"database": db_id, "schema": "main", "table_name": name})["id"]
        api._req("PUT", f"dataset/{ds}/refresh")
        datasets[name] = ds

    dash_id = api.upsert("dashboard", "dashboard_title", DASHBOARD, {"dashboard_title": DASHBOARD, "published": True})
    charts = {}
    for c in CHARTS:
        ds = datasets[c["dataset"]]
        params = {"datasource": f"{ds}__table", "viz_type": c["viz_type"], **c["params"]}
        charts[c["name"]] = api.upsert("chart", "slice_name", c["name"], {
            "slice_name": c["name"], "viz_type": c["viz_type"], "datasource_id": ds, "datasource_type": "table",
            "params": json.dumps(params), "dashboards": [dash_id]})
    _layout(api, dash_id, list(charts.values()))
    return {"database": db_id, "datasets": datasets, "charts": charts, "dashboard": dash_id,
            "url": f"{api.url}/superset/dashboard/{dash_id}/"}


def _layout(api: Superset, dash_id: int, chart_ids: list[int]) -> None:
    """Two charts per row (the big number shares the first row with the monthly bars)."""
    pos = {"DASHBOARD_VERSION_KEY": "v2",
           "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
           "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]}}
    for i in range(0, len(chart_ids), 2):
        row = f"ROW-{i}"
        pos["GRID_ID"]["children"].append(row)
        pos[row] = {"type": "ROW", "id": row, "children": [], "parents": ["ROOT_ID", "GRID_ID"],
                    "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        for cid in chart_ids[i:i + 2]:
            key = f"CHART-{cid}"
            pos[row]["children"].append(key)
            pos[key] = {"type": "CHART", "id": key, "children": [], "parents": ["ROOT_ID", "GRID_ID", row],
                        "meta": {"chartId": cid, "width": 6, "height": 50}}
    api._req("PUT", f"dashboard/{dash_id}", json={"position_json": json.dumps(pos)})


def main() -> None:
    r = build()
    print(f"database id={r['database']}, datasets={r['datasets']}")
    for name, cid in r["charts"].items():
        print(f"  chart {cid}: {name}")
    print(f"dashboard: {r['url']}  (login: admin / SUPERSET_ADMIN_PASSWORD from .env)")


if __name__ == "__main__":
    main()
