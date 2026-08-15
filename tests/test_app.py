import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

import app as flask_app_module
import ledger
from seed_catalog import seed
from sheets_client import InMemoryStore


@pytest.fixture
def client():
    """Flask test client wired to a freshly-seeded InMemoryStore, never a
    real Google Sheet - keeps this test offline like test_parser/test_ledger."""
    store = InMemoryStore()
    seed(store)
    flask_app_module.store = store
    flask_app_module.app.config.update(TESTING=True)
    with flask_app_module.app.test_client() as test_client:
        yield test_client


def test_index_returns_200(client):
    response = client.get("/")
    assert response.status_code == 200


def test_message_sell_with_sufficient_stock_returns_confirmation(client):
    flask_app_module.store.update_stock("Velvet", "Navy", "Shop A", 10)

    response = client.post(
        "/message",
        json={"text": "sell 5m navy velvet, Shop A"},
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert "New balance" in data["reply"]
    assert flask_app_module.store.get_stock("Velvet", "Navy")["Shop A"] == 5
