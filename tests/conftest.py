"""Remove the throwaway tables that infra tests write under s3://<bucket>/_test/."""

import pytest


@pytest.fixture(scope="session", autouse=True)
def _cleanup_test_tables():
    yield
    try:
        from solarskies.storage import delete_prefix

        delete_prefix("_test")
    except Exception:  # noqa: BLE001 - SeaweedFS down or no .env: nothing to clean
        pass
