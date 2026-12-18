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
import logging
import os
from collections import Counter

from deltalake import DeltaTable

from solarskies import bronze, gold, logs, silver, silver_live
from solarskies.config import ROOT, S3Settings, s3_settings
from solarskies.governance import Governance, build_catalog, catalog_markdown
from solarskies.lock import batch_lock
from solarskies.sources import BATCHES
from solarskies.storage import check_commit_guard, delete_prefix, ensure_bucket

LAYERS = ("bronze/pv_hourly", "silver", "gold", "governance")
EXIT_GATE = 2
log = logging.getLogger("pipeline")


def quality_gate(stats: dict[str, tuple[int, int]], max_pct: float) -> dict[str, float]:
    """Months (or batches) whose quarantine rate is above max_pct, with the rate in %. stats: key -> (checked, quarantined)."""
    rates = {b: 100 * q / n for b, (n, q) in stats.items() if n}
    return {b: round(r, 2) for b, r in rates.items() if r > max_pct}


def _month_counts(uri: str, opts: dict) -> dict[str, int]:
    if not DeltaTable.is_deltatable(uri, storage_options=opts):
        return {}
    return dict(Counter(DeltaTable(uri, storage_options=opts).to_pyarrow_table(columns=["month"])
                        .column("month").to_pylist()))


def month_stats(settings: S3Settings, months: list[str]) -> dict[str, tuple[int, int]]:
    """(rows checked, rows quarantined) per month, from the Silver and Quarantine tables."""
    opts = settings.storage_options
    good = _month_counts(settings.table_uri(*silver.SILVER_TABLE), opts)
    bad = _month_counts(settings.table_uri(*silver.QUARANTINE_TABLE), opts)
    return {m: (good.get(m, 0) + bad.get(m, 0), bad.get(m, 0)) for m in months}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="delete the batch tables first (not bronze/pv_live)")
    ap.add_argument("--until", metavar="YYYY-MM", help="load only the batches up to this month")
    ap.add_argument("--max-quarantine-pct", type=float,
                    default=float(os.environ.get("SOLARSKIES_MAX_QUARANTINE_PCT", "20")),
                    help="block a batch's month from Gold above this quarantine rate (default 20)")
    args = ap.parse_args()
    logs.setup()
    with batch_lock():          # never at the same time as the maintenance job
        _run(args)


def _run(args) -> None:

    ensure_bucket()
    check_commit_guard()
    if args.reset:
        for prefix in LAYERS:
            log.info(f"reset {prefix}: {delete_prefix(prefix)} objects deleted")

    settings = s3_settings()
    gov = Governance(settings=settings, run_id=logs.RUN_ID)   # the same id in the logs and in lineage
    log.info(f"run {gov.run_id}")
    for r in bronze.load_all([b for b in BATCHES if not args.until or b.batch_id <= args.until], gov=gov):
        log.info(f"  bronze  {r.batch_id} {r.action:<8} rows={r.rows:<4} v{r.version}")
    s = silver.run(gov=gov)
    log.info(f"  silver  batches={len(s.batches)} +{s.silver_rows} rows, quarantine +{s.quarantine_rows}, v{s.silver_version}")
    # every month whose Silver rows changed since Gold was built (new batch, correction, erasure),
    # plus months a previous run held back
    candidates = gold.months_to_refresh(settings=settings)
    blocked = quality_gate(month_stats(settings, candidates), args.max_quarantine_pct)
    for b, pct in blocked.items():
        log.info(f"  GATE    {b}: {pct} % quarantined > {args.max_quarantine_pct} %: month not published to Gold")
    months = sorted(set(candidates) - set(blocked))
    if months:
        for name, version in gold.run(months=months, gov=gov).items():
            log.info(f"  gold    {name:<18} v{version} ({len(months)} month(s))")
    else:
        log.info("  gold    nothing new")
    live = silver_live.run(gov=gov)
    if live.batches:
        log.info(f"  live    micro-batches={len(live.batches)} +{live.silver_rows} rows, quarantine +{live.quarantine_rows}")
    if live.batches or months:
        for name, version in gold.run_live(gov=gov).items():
            log.info(f"  gold    {name:<18} v{version}")
    catalog = build_catalog()
    (ROOT / "docs" / "catalog.md").write_text(catalog_markdown(catalog))
    log.info(f"  catalog {catalog.num_rows} tables -> docs/catalog.md")
    if blocked:
        raise SystemExit(EXIT_GATE)


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
