"""Run the whole pipeline: Bronze -> Silver (+ Quarantine) -> Gold, then live Silver and live Gold -> catalog.

    uv run python -m solarskies.pipeline            # incremental: only new batches do work
    uv run python -m solarskies.pipeline --reset    # delete bronze/silver/gold/governance and rebuild
    uv run python -m solarskies.pipeline --until 2026-06   # only the batches up to this month (demo of a new batch)

Quality gate: a batch whose quarantine rate is above --max-quarantine-pct (default 20, or
SOLARSKIES_MAX_QUARANTINE_PCT) still reaches Silver, but its month is not published to Gold and the run
exits with code 2. A later run publishes every Silver month that Gold is missing, so re-running with a
higher limit (once the batch has been checked) publishes it.
"""

from __future__ import annotations

import argparse
import os
from collections import Counter

from deltalake import DeltaTable

from solarskies import bronze, gold, silver, silver_live
from solarskies.config import ROOT, S3Settings, s3_settings
from solarskies.governance import Governance, build_catalog, catalog_markdown
from solarskies.sources import BATCHES
from solarskies.storage import delete_prefix, ensure_bucket

LAYERS = ("bronze/pv_hourly", "silver", "gold", "governance")
EXIT_GATE = 2


def quality_gate(stats: dict[str, tuple[int, int]], max_pct: float) -> dict[str, float]:
    """Batches whose quarantine rate is above max_pct, with their rate in %. stats: batch -> (checked, quarantined)."""
    rates = {b: 100 * q / n for b, (n, q) in stats.items() if n}
    return {b: round(r, 2) for b, r in rates.items() if r > max_pct}


def _batch_counts(uri: str, opts: dict) -> dict[str, int]:
    if not DeltaTable.is_deltatable(uri, storage_options=opts):
        return {}
    ids = DeltaTable(uri, storage_options=opts).to_pyarrow_table(columns=["_batch_id"]).column("_batch_id")
    return dict(Counter(ids.to_pylist()))


def gold_candidates(settings: S3Settings) -> tuple[list[str], dict[str, tuple[int, int]]]:
    """Silver months that Gold does not have yet, with their (checked, quarantined) counts."""
    opts = settings.storage_options
    good = _batch_counts(settings.table_uri(*silver.SILVER_TABLE), opts)
    bad = _batch_counts(settings.table_uri(*silver.QUARANTINE_TABLE), opts)
    daily = settings.table_uri("gold", "daily_yield")
    published = ({p["month"] for p in DeltaTable(daily, storage_options=opts).partitions()}
                 if DeltaTable.is_deltatable(daily, storage_options=opts) else set())
    months = sorted(set(good) - published)
    return months, {m: (good.get(m, 0) + bad.get(m, 0), bad.get(m, 0)) for m in months}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="delete the batch tables first (not bronze/pv_live)")
    ap.add_argument("--until", metavar="YYYY-MM", help="load only the batches up to this month")
    ap.add_argument("--max-quarantine-pct", type=float,
                    default=float(os.environ.get("SOLARSKIES_MAX_QUARANTINE_PCT", "20")),
                    help="block a batch's month from Gold above this quarantine rate (default 20)")
    args = ap.parse_args()

    ensure_bucket()
    if args.reset:
        for prefix in LAYERS:
            print(f"reset {prefix}: {delete_prefix(prefix)} objects deleted")

    settings = s3_settings()
    gov = Governance(settings=settings)
    print(f"run {gov.run_id}")
    for r in bronze.load_all([b for b in BATCHES if not args.until or b.batch_id <= args.until], gov=gov):
        print(f"  bronze  {r.batch_id} {r.action:<8} rows={r.rows:<4} v{r.version}")
    s = silver.run(gov=gov)
    print(f"  silver  batches={len(s.batches)} +{s.silver_rows} rows, quarantine +{s.quarantine_rows}, v{s.silver_version}")
    # new batches, plus months a previous run held back: each batch is one month
    pending, stats = gold_candidates(settings)
    stats = {**stats, **s.batch_stats}
    blocked = quality_gate(stats, args.max_quarantine_pct)
    for b, pct in blocked.items():
        print(f"  GATE    {b}: {pct} % quarantined > {args.max_quarantine_pct} %: not published to Gold")
    months = sorted({*s.batches, *pending} - set(blocked))
    if months:
        for name, version in gold.run(months=months, gov=gov).items():
            print(f"  gold    {name:<18} v{version} ({len(months)} month(s))")
    else:
        print("  gold    nothing new")
    live = silver_live.run(gov=gov)
    if live.batches:
        print(f"  live    micro-batches={len(live.batches)} +{live.silver_rows} rows, quarantine +{live.quarantine_rows}")
    if live.batches or s.batches:
        for name, version in gold.run_live(gov=gov).items():
            print(f"  gold    {name:<18} v{version}")
    catalog = build_catalog()
    (ROOT / "docs" / "catalog.md").write_text(catalog_markdown(catalog))
    print(f"  catalog {catalog.num_rows} tables -> docs/catalog.md")
    if blocked:
        raise SystemExit(EXIT_GATE)


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
