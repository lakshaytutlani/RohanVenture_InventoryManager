import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

import app as flask_app_module
import bulk_entry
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


# ---------------------------------------------------------------------------
# /dashboard
# ---------------------------------------------------------------------------


def test_dashboard_returns_200_and_renders_without_error(client):
    response = client.get("/dashboard")

    assert response.status_code == 200
    assert b"Stock Dashboard" in response.data


def test_dashboard_does_not_trigger_list_low_stock_side_effect(client, monkeypatch):
    """GET /dashboard must compute low-stock in-memory from get_all_stock()
    and never call store.list_low_stock() (which side-effects a Reorder-tab
    rewrite on GoogleSheetsStore) - see spec/fix 7."""

    def _boom(*args, **kwargs):
        raise AssertionError("list_low_stock() must not be called from GET /dashboard")

    monkeypatch.setattr(flask_app_module.store, "list_low_stock", _boom)

    response = client.get("/dashboard")

    assert response.status_code == 200


# ---------------------------------------------------------------------------
# /stock-in
# ---------------------------------------------------------------------------


def test_stock_in_page_returns_200(client):
    response = client.get("/stock-in")

    assert response.status_code == 200
    assert b"Bulk Stock-In" in response.data


# ---------------------------------------------------------------------------
# POST /api/stock-in
# ---------------------------------------------------------------------------


def test_api_stock_in_happy_path_applies_valid_rows(client):
    response = client.post(
        "/api/stock-in",
        json={
            "rows": [
                {"product": "Velvet", "colour": "Navy", "quantity": "10", "shop": "Shop A"},
                {"product": "Chenille", "colour": "Red", "quantity": "5", "shop": "Shop B"},
            ]
        },
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert data["applied_count"] == 2
    assert data["rejected_count"] == 0
    assert flask_app_module.store.get_stock("Velvet", "Navy")["Shop A"] == 10
    assert flask_app_module.store.get_stock("Chenille", "Red")["Shop B"] == 5


def test_api_stock_in_no_rows_submitted_returns_400(client):
    response = client.post("/api/stock-in", json={"rows": []})

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False


def test_api_stock_in_malformed_csv_returns_400(client, monkeypatch):
    data = {"csv_file": (io.BytesIO(b"wrong,headers\nx,y\n"), "invoice.csv")}

    response = client.post(
        "/api/stock-in",
        data=data,
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    payload = response.get_json()
    assert payload["ok"] is False


def test_api_stock_in_unexpected_exception_returns_500(client, monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(bulk_entry, "apply_batch", _boom)

    response = client.post(
        "/api/stock-in",
        json={"rows": [{"product": "Velvet", "colour": "Navy", "quantity": "10", "shop": "Shop A"}]},
    )

    assert response.status_code == 500
    data = response.get_json()
    assert data["ok"] is False


# ---------------------------------------------------------------------------
# Integration: bulk stock-in -> dashboard reflects low-stock
# ---------------------------------------------------------------------------


def test_bulk_stock_in_then_dashboard_reflects_low_stock_item(client, monkeypatch):
    """Bulk stock-in an item so its total sits below the configured
    threshold, then confirm GET /dashboard flags it as low-stock - without
    relying on list_low_stock()'s side-effecting Reorder-tab write."""

    def _boom(*args, **kwargs):
        raise AssertionError("list_low_stock() must not be called from GET /dashboard")

    monkeypatch.setattr(flask_app_module.store, "list_low_stock", _boom)

    threshold = flask_app_module.LOW_STOCK_THRESHOLD
    below_threshold_qty = max(threshold - 5, 1)

    response = client.post(
        "/api/stock-in",
        json={
            "rows": [
                {
                    "product": "Velvet",
                    "colour": "Navy",
                    "quantity": str(below_threshold_qty),
                    "shop": "Shop A",
                }
            ]
        },
    )
    assert response.status_code == 200
    assert response.get_json()["applied_count"] == 1

    dashboard_response = client.get("/dashboard")
    assert dashboard_response.status_code == 200
    html = dashboard_response.get_data(as_text=True)
    assert "low-stock" in html
    assert "Velvet" in html
