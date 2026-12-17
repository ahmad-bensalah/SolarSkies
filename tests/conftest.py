"""Shared test setup.

- `infra` tests are skipped (not errored) when .env has no S3 keys or SeaweedFS is not reachable.
- `realdata` tests are skipped when SOLARSKIES_SYNTHETIC=1 (CI runs on scripts/make_synthetic_data.py).
- Throwaway tables written under s3://<bucket>/_test/ are removed at the end of the session.
"""

import os
import socket
from functools import cache
from urllib.parse import urlparse

import pytest


@cache
def _infra_problem() -> str | None:
    try:
        from solarskies.config import s3_settings
        from solarskies.storage import s3_client

        s = s3_settings()
        url = urlparse(s.endpoint)
        socket.create_connection((url.hostname, url.port or 80), timeout=2).close()
        s3_client(s).list_buckets()
    except RuntimeError as e:            # a key missing from .env
        return str(e)
    except Exception as e:
        return f"SeaweedFS not reachable: {type(e).__name__}"
    return None


def pytest_collection_modifyitems(config, items):
    synthetic = os.environ.get("SOLARSKIES_SYNTHETIC") == "1"
    for item in items:
        if "realdata" in item.keywords and synthetic:
            item.add_marker(pytest.mark.skip(reason="checks real-data values; running on synthetic data"))
        if "infra" in item.keywords and (problem := _infra_problem()):
            item.add_marker(pytest.mark.skip(reason=problem))


@pytest.fixture(scope="session", autouse=True)
def _cleanup_test_tables():
    yield
    if _infra_problem() is None:
        from solarskies.storage import delete_prefix

        delete_prefix("_test")
