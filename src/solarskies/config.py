"""Settings read from .env. Secrets are never printed or logged."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return value


@dataclass(frozen=True)
class S3Settings:
    endpoint: str
    access_key: str
    secret_key: str
    bucket: str

    def __repr__(self) -> str:  # keep keys out of logs and tracebacks
        return f"S3Settings(endpoint={self.endpoint!r}, bucket={self.bucket!r})"

    @property
    def storage_options(self) -> dict[str, str]:
        """Options for deltalake (delta-rs) on SeaweedFS."""
        return {
            "AWS_ENDPOINT_URL": self.endpoint,
            "AWS_ACCESS_KEY_ID": self.access_key,
            "AWS_SECRET_ACCESS_KEY": self.secret_key,
            "AWS_REGION": "us-east-1",
            "AWS_ALLOW_HTTP": "true",
            # No locking option: delta-rs writes each commit file with If-None-Match: *, so two writers
            # can never both take the same version. storage.check_commit_guard() verifies the store
            # honours it.
        }

    def table_uri(self, *parts: str) -> str:
        return "s3://" + "/".join([self.bucket, *parts])


def s3_settings() -> S3Settings:
    return S3Settings(
        endpoint=os.environ.get("S3_ENDPOINT", "http://127.0.0.1:8333"),
        access_key=_required("S3_ACCESS_KEY"),
        secret_key=_required("S3_SECRET_KEY"),
        bucket=os.environ.get("S3_BUCKET", "solarskies"),
    )
