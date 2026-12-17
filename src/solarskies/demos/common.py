"""Shared helpers: each demo works on its own fresh table under demo/<name>."""

from __future__ import annotations

from dataclasses import dataclass, field

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import DeltaTable

from solarskies.bronze import bronze_uri
from solarskies.config import S3Settings, s3_settings
from solarskies.silver import SILVER_TABLE
from solarskies.storage import delete_prefix, ensure_bucket


@dataclass
class DemoContext:
    settings: S3Settings = field(default_factory=s3_settings)
    prefix: tuple[str, ...] = ("demo",)
    bronze: str | None = None
    silver: str | None = None

    def __post_init__(self) -> None:
        ensure_bucket(settings=self.settings)
        self.bronze = self.bronze or bronze_uri(self.settings)
        self.silver = self.silver or self.settings.table_uri(*SILVER_TABLE)

    @property
    def opts(self) -> dict:
        return self.settings.storage_options

    def fresh(self, name: str) -> str:
        """URI of an empty demo table (anything left from an earlier run is deleted)."""
        delete_prefix("/".join([*self.prefix, name]), self.settings)
        return self.settings.table_uri(*self.prefix, name)

    def table(self, uri: str, version: int | None = None) -> DeltaTable:
        return DeltaTable(uri, version=version, storage_options=self.opts)

    def silver_month(self, month: str) -> pa.Table:
        if not DeltaTable.is_deltatable(self.silver, storage_options=self.opts):
            raise SystemExit("Silver is empty: run solarskies.bronze then solarskies.silver first.")
        t = self.table(self.silver).to_pyarrow_table()
        return t.filter(pc.equal(t.column("month"), month))


    def bronze_batch(self, batch_id: str) -> pa.Table:
        t = self.table(self.bronze).to_pyarrow_table()
        return t.filter(pc.equal(t.column("_batch_id"), batch_id))

    def sibling(self, name: str) -> str:
        """URI of a demo table that is kept between runs (for example a register)."""
        return self.settings.table_uri(*self.prefix, name)


def say(text: str) -> None:
    print(f"  {text}")
