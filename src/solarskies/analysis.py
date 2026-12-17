"""T8: answer the business questions on Gold with DuckDB, and publish Gold to a DuckDB file for Superset.

    uv run python -m solarskies.analysis           # refresh data/solarskies.duckdb, run sql/questions/*.sql,
                                                   # write docs/questions.md

The DuckDB file is a read-only snapshot of the Gold tables (plus Silver for hourly charts).
Superset opens it through duckdb-engine; the pipeline never writes to it while Superset reads.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pyarrow as pa
from deltalake import DeltaTable

from solarskies.config import ROOT, S3Settings, s3_settings
from solarskies.gold import MARTS
from solarskies.silver import SILVER_TABLE

QUESTIONS_DIR = ROOT / "sql" / "questions"
DUCKDB_FILE = ROOT / "data" / "solarskies.duckdb"
STORAGE_VERSION = "v1.1.0"


@dataclass(frozen=True)
class Question:
    name: str
    title: str
    sql: str


def questions() -> list[Question]:
    out = []
    for path in sorted(QUESTIONS_DIR.glob("q*.sql")):
        text = path.read_text()
        title = next((line[2:].strip() for line in text.splitlines() if line.startswith("--")), path.stem)
        out.append(Question(path.stem, title.split(":", 1)[-1].strip(), text))
    return out


def gold_tables(settings: S3Settings | None = None, gold_prefix: tuple[str, ...] = ("gold",)) -> dict[str, pa.Table]:
    s = settings or s3_settings()
    return {name: DeltaTable(s.table_uri(*gold_prefix, name), storage_options=s.storage_options).to_pyarrow_table()
            for name in MARTS}


def live_tables(settings: S3Settings | None = None, gold_prefix: tuple[str, ...] = ("gold",)) -> dict[str, pa.Table]:
    """The live Gold marts. Before any live data: live_hourly is empty (with its columns, so the Superset
    dataset exists) and energy_daily holds the history days only."""
    from solarskies import gold, silver_live
    from solarskies.stream.writer import LIVE_SCHEMA
    s = settings or s3_settings()
    daily = s.table_uri(*gold_prefix, "daily_yield")
    history = (DeltaTable(daily, storage_options=s.storage_options).to_pyarrow_table()
               if DeltaTable.is_deltatable(daily, storage_options=s.storage_options) else None)
    empty = gold.compute_live(silver_live.transform(LIVE_SCHEMA.empty_table())[0], history)
    out = {}
    for name in gold.LIVE_MARTS:
        uri = s.table_uri(*gold_prefix, name)
        out[name] = (DeltaTable(uri, storage_options=s.storage_options).to_pyarrow_table()
                     if DeltaTable.is_deltatable(uri, storage_options=s.storage_options) else empty[name])
    return out


def connect(tables: dict[str, pa.Table]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for name, table in tables.items():
        con.register(name, table)
    return con


def run_questions(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[Question, pa.Table]]:
    return {q.name: (q, con.sql(q.sql).to_arrow_table()) for q in questions()}


def publish_duckdb(tables: dict[str, pa.Table], path: Path = DUCKDB_FILE) -> Path:
    """Write the tables into a fresh DuckDB file (atomic swap, so a reader never sees half a file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.duckdb")
    tmp.unlink(missing_ok=True)
    # v1.1 storage format: readable by Superset's DuckDB 1.x client (its image runs Python 3.10).
    con = duckdb.connect(str(tmp), config={"storage_compatibility_version": STORAGE_VERSION})
    for name, table in tables.items():
        con.register("_src", table)
        con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM _src')
        con.unregister("_src")
    con.close()
    os.replace(tmp, path)
    return path


def to_markdown(results: dict[str, tuple[Question, pa.Table]]) -> str:
    lines = ["# SolarSkies: business questions", "",
             "Answered with DuckDB on the Gold tables. Regenerate: `uv run python -m solarskies.analysis`.", ""]
    for name, (q, t) in results.items():
        lines += [f"## {name.split('_')[0].upper()}. {q.title}", "",
                  f"SQL: [`sql/questions/{name}.sql`](../sql/questions/{name}.sql)", ""]
        if t.num_rows == 0:
            lines += ["_No rows._", ""]
            continue
        lines.append("| " + " | ".join(t.column_names) + " |")
        lines.append("|" + "---|" * len(t.column_names))
        for row in t.to_pylist():
            lines.append("| " + " | ".join("" if v is None else str(v) for v in row.values()) + " |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    s = s3_settings()
    tables = gold_tables(s)
    sv = DeltaTable(s.table_uri(*SILVER_TABLE), storage_options=s.storage_options).to_pyarrow_table()
    published = {**tables, **live_tables(s), "silver_pv_hourly": sv}
    path = publish_duckdb(published)
    results = run_questions(connect(tables))
    (ROOT / "docs" / "questions.md").write_text(to_markdown(results))
    print(f"DuckDB snapshot: {path.relative_to(ROOT)} ({', '.join(published)})")
    for name, (q, t) in results.items():
        print(f"\n{name}: {q.title}")
        print(duckdb.sql("SELECT * FROM t").fetchall() if t.num_rows <= 12 else f"{t.num_rows} rows")
    print("\n-> docs/questions.md")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
