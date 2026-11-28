import pytest
from fastapi.testclient import TestClient

from phishscale import config, db

ADMIN_KEY = "test-admin-key"


@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("PHISHSCALE_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("PHISHSCALE_ADMIN_KEYS", ADMIN_KEY)
    monkeypatch.setenv("PHISHSCALE_SIGNING_KEY", "")
    monkeypatch.setenv("PHISHSCALE_EGRESS_ALLOWLIST", "")
    monkeypatch.setenv("PHISHSCALE_APPROVAL_REQUIRED_FOR", "mailbox")
    monkeypatch.setenv("PHISHSCALE_MAX_MAILBOX_DELIVERIES_PER_RUN", "2000")
    config.get_settings.cache_clear()
    db.reset_engine()
    db.init_db()
    yield
    db.reset_engine()
    config.get_settings.cache_clear()


@pytest.fixture()
def client(app_env):
    from phishscale.api.app import create_app

    with TestClient(create_app(), headers={"X-API-Key": ADMIN_KEY}) as test_client:
        yield test_client
