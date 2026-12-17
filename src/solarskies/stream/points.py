"""iSolarCloud measuring points: id -> name, unit, Silver column.

getPVInverterRealTimeData returns each requested point as "p<id>" (for example "p51303"). Sources: the
public iSolarCloud measuring-point catalogs (as mapped by the sungrow-hass integration) and the
gosungrow project. The plant is a Sungrow microinverter, whose own output point is 51303.

13003 and 13119 are the points the poller has requested so far. In the public catalogs they belong to
hybrid inverters (total DC power, load power), so for this device they may come back empty: run
`scripts/sungrow_probe.py --ps-key <ps_key> --points 51303,51346,13003,13119` once and keep the ids
that answer. Unknown points are kept in bronze/pv_live.points_json either way.
"""

from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    point_id: str
    name: str
    unit: str
    column: str | None        # Silver column it feeds, if any
    device: str


POINTS: dict[str, Point] = {p.point_id: p for p in [
    Point("51303", "Microinverter active power", "W", "pv_total_w", "microinverter"),
    Point("51346", "Microinverter yield today", "kWh", "yield_today_kwh", "microinverter"),
    Point("51302", "Microinverter total yield", "kWh", "yield_total_kwh", "microinverter"),
    Point("13003", "Total DC power", "W", "pv_total_w", "hybrid inverter"),
    Point("13119", "Load power", "W", None, "hybrid inverter"),
    Point("24", "Total active power", "W", "pv_total_w", "string inverter"),
]}

# When several points can feed the same column, the first one present wins.
POWER_PRIORITY = ["51303", "13003", "24"]


def _number(value) -> float | None:
    try:
        return None if value in (None, "", "--") else float(value)
    except (TypeError, ValueError):
        return None


def columns(points_json: str) -> dict:
    """Bronze points_json -> Silver values, plus which point gave the power reading."""
    raw = json.loads(points_json or "{}")
    values = {pid[1:]: _number(v) for pid, v in raw.items() if pid.startswith("p")}
    out: dict = {"pv_total_w": None, "power_point": None, "yield_today_kwh": None, "yield_total_kwh": None}
    for pid in POWER_PRIORITY:
        if values.get(pid) is not None:
            out["pv_total_w"], out["power_point"] = values[pid], pid
            break
    for pid in ("51346", "51302"):
        if values.get(pid) is not None:
            out[POINTS[pid].column] = values[pid]
    return out
