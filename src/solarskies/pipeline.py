"""Run the whole batch pipeline: Bronze -> Silver (+ Quarantine) -> Gold -> catalog.

    uv run python -m solarskies.pipeline            # incremental: only new batches do work
    uv run python -m solarskies.pipeline --reset    # delete bronze/silver/gold/governance and rebuild
    uv run python -m solarskies.pipeline --until 2026-06   # only the batches up to this month (demo of a new batch)
"""

from __future__ import annotations

import argparse

from solarskies import bronze, gold, silver
from solarskies.config import ROOT
from solarskies.sources import BATCHES
from solarskies.governance import Governance, build_catalog, catalog_markdown
from solarskies.storage import delete_prefix, ensure_bucket

LAYERS = ("bronze/pv_hourly", "silver", "gold", "governance")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="delete the batch tables first (not bronze/pv_live)")
    ap.add_argument("--until", metavar="YYYY-MM", help="load only the batches up to this month")
    args = ap.parse_args()

    ensure_bucket()
    if args.reset:
        for prefix in LAYERS:
            print(f"reset {prefix}: {delete_prefix(prefix)} objects deleted")

    gov = Governance()
    print(f"run {gov.run_id}")
    for r in bronze.load_all([b for b in BATCHES if not args.until or b.batch_id <= args.until], gov=gov):
        print(f"  bronze  {r.batch_id} {r.action:<8} rows={r.rows:<4} v{r.version}")
    s = silver.run(gov=gov)
    print(f"  silver  batches={len(s.batches)} +{s.silver_rows} rows, quarantine +{s.quarantine_rows}, v{s.silver_version}")
    if s.batches:
        for name, version in gold.run(months=None, gov=gov).items():
            print(f"  gold    {name:<18} v{version}")
    else:
        print("  gold    nothing new")
    catalog = build_catalog()
    (ROOT / "docs" / "catalog.md").write_text(catalog_markdown(catalog))
    print(f"  catalog {catalog.num_rows} tables -> docs/catalog.md")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
