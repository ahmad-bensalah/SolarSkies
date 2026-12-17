"""T1: the monthly batch files, their schemas, and a typed reader.

Batches 2026-01..06 are read from the before-AYS files (schema v1).
Batches 2026-07..08 are read from the after-AYS files (schema v2 adds PV_imputed).
The values for Jan-Jun are identical in both versions, so this split loses nothing
and gives demo 1 (schema evolution) a real arrival of a new column.
The August .xlsx is never used: Excel turned ~1,800 decimals into dates.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from solarskies.config import ROOT

# SOLARSKIES_RAW_DIR points at another copy, e.g. the synthetic data of scripts/make_synthetic_data.py
RAW = Path(os.environ.get("SOLARSKIES_RAW_DIR") or ROOT / "data" / "raw")
# The files carry no plant id: each batch says which plant it belongs to (iSolarCloud ps_id).
DEFAULT_SITE_ID = os.environ.get("SOLARSKIES_SITE_ID", "1730443")
TIMEZONE = "Africa/Tunis"  # UTC+1, no DST; source timestamps are naive local time (assumed)

MEASURES = [
    "PV1_Current_A", "PV2_Current_A", "PV1_Voltage_V", "PV2_Voltage_V",
    "PV1_Power_W", "PV2_Power_W", "PV_Total_Power_W",
    "Solar_Radiation_Wm2", "Outdoor_Temp_C", "Dew_Point_C", "Wind_Speed_ms",
    "Wind_Dir_deg", "Pressure_hPa", "Humidity_pct", "UV_Index", "Wind_Gust_ms",
    "Rain_mm", "AQI_US", "PM25_ugm3", "PM10_ugm3", "PM1_ugm3",
    "Indoor_Temp_C", "Indoor_Humidity_pct", "Indoor_Pressure_Pa",
]

SCHEMA_V1 = pa.schema(
    [pa.field("Timestamp", pa.timestamp("s"), nullable=False)]
    + [pa.field(name, pa.float64()) for name in MEASURES]
)
SCHEMA_V2 = SCHEMA_V1.append(pa.field("PV_imputed", pa.int8()))


class ContractError(ValueError):
    """A source file does not match its contract: columns, types, or one row per hour of its month."""


@dataclass(frozen=True)
class Batch:
    batch_id: str          # "2026-01"
    path: Path
    schema: pa.Schema
    site_id: str = DEFAULT_SITE_ID

    @property
    def schema_version(self) -> int:
        return 2 if "PV_imputed" in self.schema.names else 1

    @property
    def source_file(self) -> str:
        return str(self.path.relative_to(RAW)) if self.path.is_relative_to(RAW) else self.path.name


def _batch(month: int) -> Batch:
    batch_id = f"2026-{month:02d}"
    if month <= 6:
        return Batch(batch_id, RAW / "before_ays" / f"merged_{batch_id}.csv", SCHEMA_V1)
    return Batch(batch_id, RAW / "after_ays" / f"merged_{batch_id}.csv", SCHEMA_V2)


BATCHES: list[Batch] = [_batch(m) for m in range(1, 9)]


def batch(batch_id: str) -> Batch:
    for b in BATCHES:
        if b.batch_id == batch_id:
            return b
    raise KeyError(f"unknown batch {batch_id!r}; known: {[b.batch_id for b in BATCHES]}")


def read_batch(b: Batch) -> pa.Table:
    """Read one monthly file with the declared schema. Fails on any extra or missing column."""
    table = pacsv.read_csv(
        b.path,
        convert_options=pacsv.ConvertOptions(
            column_types={f.name: f.type for f in b.schema},
            include_columns=b.schema.names,
            strings_can_be_null=True,
        ),
    )
    header = pacsv.read_csv(b.path, read_options=pacsv.ReadOptions(skip_rows_after_names=10**9)).schema.names
    if header != b.schema.names:
        raise ContractError(f"{b.source_file}: header {header} != expected {b.schema.names}")
    table = table.cast(b.schema)
    check_hours(b, table)
    return table


def check_hours(b: Batch, table: pa.Table) -> None:
    """Contract on rows: every hour of the batch's month exactly once, and nothing outside it."""
    year, month = map(int, b.batch_id.split("-"))
    start = datetime(year, month, 1)
    end = datetime(year + month // 12, month % 12 + 1, 1)
    expected = int((end - start).total_seconds() // 3600)
    ts = table.column("Timestamp")
    problems = []
    if table.num_rows != expected:
        problems.append(f"{table.num_rows} rows, expected {expected} (one per hour)")
    if pc.count_distinct(ts).as_py() != table.num_rows:
        problems.append("duplicate timestamps")
    outside = pc.sum(pc.or_(pc.less(ts, pa.scalar(start, ts.type)), pc.greater_equal(ts, pa.scalar(end, ts.type))))
    if outside.as_py():
        problems.append(f"{outside.as_py()} timestamp(s) outside {b.batch_id}")
    if problems:
        raise ContractError(f"{b.source_file}: " + "; ".join(problems))
