import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

import analytics
import app as flask_app_module
import bulk_entry
import ledger
from seed_catalog import seed
from sheets_client import InMemoryStore


@pytest.fixture
def client():
    """Flask test client wired to a fresh, empty InMemoryStore, never a real
    Google Sheet - keeps this test offline like test_parser/test_ledger. The
    real catalog starts empty; tests seed only the specific items they need."""
    store = InMemoryStore()
    seed(store)
    flask_app_module.store = store
    flask_app_module.app.config.update(TESTING=True)
    # Reset the module-level per-IP contact rate limiter between tests -
    # otherwise two tests that both POST valid /contact data (the test
    # client always uses the same remote_addr) would have the second one
    # spuriously 429 if run within CONTACT_RATE_LIMIT_SECONDS of each other.
    flask_app_module._contact_last_submission.clear()
    with flask_app_module.app.test_client() as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# GET / (public About page) and GET /chat (moved chat UI)
# ---------------------------------------------------------------------------


def test_root_renders_about_page_with_no_auth(client):
    response = client.get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Rohan Fabrics Pvt. Ltd." in html
    assert "1989" in html
    assert "2209/65, Abdul Aziz Rd" in html
    assert "9899316016" in html
    assert "Login" in html
    assert 'href="/chat"' in html


def test_root_does_not_render_chat_ui(client):
    """/ must show the About page, not the old chat UI that used to live
    here - a regression here would mean the route swap didn't happen."""
    response = client.get("/")

    html = response.get_data(as_text=True)
    assert "Type a message..." not in html


def test_chat_route_renders_same_chat_ui_as_before(client):
    """/chat must behave exactly as / did before this change (same template,
    same behavior) - per spec Acceptance Criteria."""
    response = client.get("/chat")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Stock Ledger" in html
    assert 'id="chat-form"' in html


def test_chat_route_message_endpoint_still_works_unchanged(client):
    """The /message endpoint the chat UI posts to is untouched by the route
    move - same behavior as before."""
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")
    flask_app_module.store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 10)

    response = client.post(
        "/message",
        json={"text": "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"},
    )

    assert response.status_code == 200
    assert response.get_json()["ok"] is True


# ---------------------------------------------------------------------------
# POST /contact
# ---------------------------------------------------------------------------


def test_contact_happy_path_records_lead_and_confirms(client):
    response = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9999999999", "requirements": "Seat covers"},
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True

    contacts = flask_app_module.store.list_contacts()
    assert len(contacts) == 1
    assert contacts[0]["name"] == "Ramesh Kumar"
    assert contacts[0]["phone"] == "9999999999"
    assert contacts[0]["requirements"] == "Seat covers"
    assert contacts[0]["timestamp"]


def test_contact_requirements_optional(client):
    response = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9999999999"},
    )

    assert response.status_code == 200
    assert response.get_json()["ok"] is True
    assert flask_app_module.store.list_contacts()[0]["requirements"] == ""


def test_contact_missing_name_rejected_with_nothing_recorded(client):
    response = client.post(
        "/contact",
        json={"name": "", "phone": "9999999999"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert data["error"]
    assert flask_app_module.store.list_contacts() == []


def test_contact_missing_phone_rejected_with_nothing_recorded(client):
    response = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": ""},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_missing_both_fields_rejected(client):
    response = client.post("/contact", json={})

    assert response.status_code == 400
    assert response.get_json()["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_store_unreachable_returns_clear_error_not_blank_page(client, monkeypatch):
    """Per spec I/O matrix: if store.log_contact raises, the visitor sees a
    clear error, not a blank/broken page - this must NOT be fire-and-forget
    like the stock movement log."""

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated store outage")

    monkeypatch.setattr(flask_app_module.store, "log_contact", _boom)

    response = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9999999999"},
    )

    assert response.status_code == 500
    data = response.get_json()
    assert data["ok"] is False
    assert data["error"]


def test_contact_whitespace_only_name_treated_as_blank(client):
    """Whitespace-only input must be caught by the server's .strip() logic,
    not just literal empty-string input."""
    response = client.post(
        "/contact",
        json={"name": "   ", "phone": "9999999999"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_whitespace_only_phone_treated_as_blank(client):
    response = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "   "},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_malformed_json_array_body_returns_400_not_crash(client):
    """A syntactically valid JSON body that isn't an object (e.g. a bare
    array) has no fields to read via .get() - must be handled gracefully as
    a 400, not raise an unhandled AttributeError."""
    response = client.post(
        "/contact",
        data="[1, 2, 3]",
        content_type="application/json",
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_non_json_content_type_body_returns_400_not_crash(client):
    """A body that isn't valid JSON and isn't form-encoded either must still
    be handled gracefully."""
    response = client.post(
        "/contact",
        data="not even json",
        content_type="text/plain",
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False


def test_contact_honeypot_filled_silently_ignored(client):
    """A bot that fills the hidden 'website' honeypot field gets a
    success-looking response, but nothing is actually recorded."""
    response = client.post(
        "/contact",
        json={
            "name": "Ramesh Kumar",
            "phone": "9999999999",
            "requirements": "",
            "website": "http://spam.example.com",
        },
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert flask_app_module.store.list_contacts() == []


def test_contact_rate_limit_rejects_rapid_resubmission_from_same_ip(client):
    first = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9999999999"},
    )
    assert first.status_code == 200
    assert first.get_json()["ok"] is True

    second = client.post(
        "/contact",
        json={"name": "Suresh Kumar", "phone": "8888888888"},
    )

    assert second.status_code == 429
    data = second.get_json()
    assert data["ok"] is False
    assert data["error"]
    # only the first submission was recorded
    assert len(flask_app_module.store.list_contacts()) == 1


def test_contact_name_too_long_rejected(client):
    response = client.post(
        "/contact",
        json={"name": "x" * (flask_app_module.MAX_NAME_LENGTH + 1), "phone": "9999999999"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_phone_too_long_rejected(client):
    response = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9" * (flask_app_module.MAX_PHONE_LENGTH + 1)},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_requirements_too_long_rejected(client):
    response = client.post(
        "/contact",
        json={
            "name": "Ramesh Kumar",
            "phone": "9999999999",
            "requirements": "x" * (flask_app_module.MAX_REQUIREMENTS_LENGTH + 1),
        },
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_phone_without_enough_digits_rejected(client):
    response = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "12-34"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_phone_with_formatting_characters_but_enough_digits_accepted(client):
    """Phone check should be lenient about format - spaces/dashes/parens/plus
    shouldn't count against the digit total, and a well-formed number should
    still be accepted."""
    response = client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "+91 (98) 993-16016"},
    )

    assert response.status_code == 200
    assert response.get_json()["ok"] is True


# ---------------------------------------------------------------------------
# GET /robots.txt
# ---------------------------------------------------------------------------


def test_robots_txt_disallows_internal_routes_but_allows_root(client):
    response = client.get("/robots.txt")

    assert response.status_code == 200
    assert response.content_type.startswith("text/plain")
    body = response.get_data(as_text=True)
    assert "Disallow: /chat" in body
    assert "Disallow: /dashboard" in body
    assert "Disallow: /catalog" in body
    assert "Disallow: /stock-in" in body
    assert "Disallow: /analytics" in body
    assert "Disallow: /api/" in body
    assert "Allow: /" in body


def test_internal_templates_have_noindex_meta_tag(client):
    for path in ("/chat", "/dashboard", "/catalog", "/stock-in", "/analytics"):
        response = client.get(path)
        html = response.get_data(as_text=True)
        assert 'name="robots" content="noindex, nofollow"' in html, path


def test_about_page_has_no_noindex_meta_tag(client):
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert "noindex" not in html


def test_message_sell_with_sufficient_stock_returns_confirmation(client):
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")
    flask_app_module.store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 10)

    response = client.post(
        "/message",
        json={"text": "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"},
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert "New balance" in data["reply"]
    assert flask_app_module.store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 5


def test_message_sell_item_not_in_catalog_rejected(client):
    response = client.post(
        "/message",
        json={"text": "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"},
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is False
    assert "isn't in our catalog" in data["reply"]


def test_message_old_shop_code_rejected_with_valid_shop_list(client):
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")

    response = client.post(
        "/message",
        json={"text": "sell 5m Royal Blue Phoenix 0.8, Shop A"},
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is False
    assert "valid shop" in data["reply"]
    for shop in ledger.SHOPS:
        assert shop in data["reply"]


# ---------------------------------------------------------------------------
# /catalog
# ---------------------------------------------------------------------------


def test_catalog_page_returns_200(client):
    response = client.get("/catalog")

    assert response.status_code == 200
    assert b"Catalog" in response.data


def test_catalog_page_empty_state_when_no_items(client):
    response = client.get("/catalog")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "No catalog items yet" in html


def test_api_catalog_add_creates_item_at_zero_stock_across_all_shops(client):
    response = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": "Royal Blue"},
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert data["product"] == "Phoenix 0.8"
    assert data["variant"] == "Royal Blue"

    row = flask_app_module.store.get_stock("Phoenix 0.8", "Royal Blue")
    assert row is not None
    for shop in ledger.SHOPS:
        assert row[shop] == 0


def test_api_catalog_add_duplicate_rejected_with_no_change(client):
    first = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": "Royal Blue"},
    )
    assert first.status_code == 200
    assert first.get_json()["ok"] is True

    flask_app_module.store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 5)

    second = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": "Royal Blue"},
    )

    assert second.status_code == 400
    data = second.get_json()
    assert data["ok"] is False
    assert "already exists" in data["error"]
    # no change to the existing row's stock
    assert flask_app_module.store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 5


def test_api_catalog_add_unknown_product_rejected(client):
    response = client.post(
        "/api/catalog/add",
        json={"product": "Not A Real Product", "variant": "Royal Blue"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False


def test_api_catalog_add_case_insensitive_duplicate_names_existing_casing(client):
    first = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": "Royal Blue"},
    )
    assert first.get_json()["ok"] is True

    second = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": "royal blue"},
    )

    assert second.status_code == 400
    data = second.get_json()
    assert data["ok"] is False
    assert "already exists" in data["error"]
    # names the *existing* stored casing, not what the submitter just typed
    assert "Royal Blue" in data["error"]
    # no second row created
    assert len(flask_app_module.store.get_all_stock()) == 1


def test_api_catalog_add_case_insensitive_product_match_normalizes_casing(client):
    response = client.post(
        "/api/catalog/add",
        json={"product": "phoenix 0.8", "variant": "Royal Blue"},
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert data["product"] == "Phoenix 0.8"
    assert flask_app_module.store.get_stock("Phoenix 0.8", "Royal Blue") is not None


def test_api_catalog_add_variant_too_long_rejected(client):
    response = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": "x" * 201},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert "too long" in data["error"].lower()


def test_api_catalog_add_variant_at_max_length_accepted(client):
    response = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": "x" * 200},
    )

    assert response.status_code == 200
    assert response.get_json()["ok"] is True


def test_api_catalog_add_missing_variant_rejected(client):
    response = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": ""},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert "variant" in data["error"].lower()


def test_catalog_page_product_select_has_placeholder_and_is_required(client):
    """The product <select> must default to an empty/placeholder option
    rather than silently defaulting to the first product in the list -
    staff must explicitly choose one."""
    response = client.get("/catalog")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="product-select"' in html
    assert "required" in html
    assert '<option value="" selected disabled>Choose a product...</option>' in html


def test_api_catalog_add_then_sell_via_chat_then_dashboard_reflects_it(client):
    """End-to-end: add an item via /api/catalog/add, sell some via /message,
    and confirm /dashboard reflects the new balance - the core new-feature
    flow from the spec's Acceptance Criteria."""
    add_response = client.post(
        "/api/catalog/add",
        json={"product": "Phoenix 0.8", "variant": "Royal Blue"},
    )
    assert add_response.get_json()["ok"] is True

    restock_response = client.post(
        "/message",
        json={"text": "add 20m Royal Blue Phoenix 0.8, R1-KELTRON"},
    )
    assert restock_response.get_json()["ok"] is True

    sell_response = client.post(
        "/message",
        json={"text": "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"},
    )
    sell_data = sell_response.get_json()
    assert sell_data["ok"] is True
    assert "New balance" in sell_data["reply"]

    dashboard_response = client.get("/dashboard")
    assert dashboard_response.status_code == 200
    html = dashboard_response.get_data(as_text=True)
    assert "Phoenix 0.8" in html
    assert "Royal Blue" in html


# ---------------------------------------------------------------------------
# /dashboard
# ---------------------------------------------------------------------------


def test_dashboard_returns_200_and_renders_without_error(client):
    response = client.get("/dashboard")

    assert response.status_code == 200
    assert b"Stock Dashboard" in response.data


def test_dashboard_shows_distinct_empty_state_for_empty_catalog(client):
    response = client.get("/dashboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "No catalog items yet" in html


def test_dashboard_store_unreachable_is_a_distinct_state_from_empty_catalog(client, monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("simulated store outage")

    monkeypatch.setattr(flask_app_module.store, "get_all_stock", _boom)

    response = client.get("/dashboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "couldn't reach the stock sheet" in html
    assert "No catalog items yet" not in html


def test_dashboard_shows_only_added_items_across_3_shop_columns(client):
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")

    response = client.get("/dashboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Phoenix 0.8" in html
    assert "Royal Blue" in html
    for shop in ledger.SHOPS:
        assert shop in html
    # only the real 3 shops - no leftover "Shop A"/"Shop B" columns
    assert "Shop A" not in html
    assert "Shop B" not in html


def test_dashboard_does_not_trigger_list_low_stock_side_effect(client, monkeypatch):
    """GET /dashboard must compute low-stock in-memory from get_all_stock()
    and never call store.list_low_stock() (which side-effects a Reorder-tab
    rewrite on GoogleSheetsStore)."""

    def _boom(*args, **kwargs):
        raise AssertionError("list_low_stock() must not be called from GET /dashboard")

    monkeypatch.setattr(flask_app_module.store, "list_low_stock", _boom)

    response = client.get("/dashboard")

    assert response.status_code == 200


# ---------------------------------------------------------------------------
# /analytics
# ---------------------------------------------------------------------------


def test_analytics_returns_200_and_renders_without_error(client):
    response = client.get("/analytics")

    assert response.status_code == 200
    assert b"Analytics" in response.data


def test_analytics_shows_no_data_yet_state_when_no_movement_history(client):
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")

    response = client.get("/analytics")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "No data yet" in html


def test_analytics_store_unreachable_shows_error_banner(client, monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("simulated store outage")

    monkeypatch.setattr(flask_app_module.store, "list_movements", _boom)

    response = client.get("/analytics")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "couldn't reach the stock sheet" in html
    assert "No data yet" not in html


def test_analytics_get_all_stock_failure_shows_error_banner(client, monkeypatch):
    """Inverse of the above: list_movements() succeeds but get_all_stock()
    raises. The route's try block has to cover both store calls (and the
    analytics.py calls that depend on them) for this to degrade to the same
    error banner instead of an unhandled 500."""
    def _boom(*args, **kwargs):
        raise RuntimeError("simulated store outage")

    monkeypatch.setattr(flask_app_module.store, "get_all_stock", _boom)

    response = client.get("/analytics")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "couldn't reach the stock sheet" in html
    assert "No data yet" not in html


def test_analytics_reflects_rankings_after_sell_and_restock(client):
    """End-to-end: add an item, restock it (add) then sell some of it via
    /message, and confirm /analytics shows it in Most Received, Fastest
    Selling, and Longest In Stock (it still has stock left) - and, more
    precisely, that the *correct total* is shown next to the item in the
    *correct panel*, not just that the product name appears somewhere on
    the page."""
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")

    restock = client.post(
        "/message",
        json={"text": "add 20m Royal Blue Phoenix 0.8, R1-KELTRON"},
    )
    assert restock.get_json()["ok"] is True

    sell = client.post(
        "/message",
        json={"text": "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"},
    )
    assert sell.get_json()["ok"] is True

    response = client.get("/analytics")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Phoenix 0.8" in html
    assert "Royal Blue" in html
    assert "No data yet" not in html

    # Most Received panel: the restocked total (20) must appear on the same
    # table row as the item, not merely somewhere in the page.
    received_panel = html.split("Most Received", 1)[1].split("Fastest Selling", 1)[0]
    assert re.search(
        r'<td>Phoenix 0\.8</td>\s*<td>Royal Blue</td>\s*<td class="numeric">20\.0</td>',
        received_panel,
    ), received_panel

    # Fastest Selling panel: the sold total (5) must appear on the same row.
    selling_panel = html.split("Fastest Selling", 1)[1].split("Longest In Stock", 1)[0]
    assert re.search(
        r'<td>Phoenix 0\.8</td>\s*<td>Royal Blue</td>\s*<td class="numeric">5\.0</td>',
        selling_panel,
    ), selling_panel


def test_analytics_excludes_fully_sold_out_item_from_longest_in_stock(client):
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")
    flask_app_module.store.seed_item("Mayur E60 0.8", "Design 12")

    client.post("/message", json={"text": "add 10m Royal Blue Phoenix 0.8, R1-KELTRON"})
    client.post("/message", json={"text": "sell 10m Royal Blue Phoenix 0.8, R1-KELTRON"})
    client.post("/message", json={"text": "add 5m Design 12 Mayur E60 0.8, R1-KELTRON"})

    response = client.get("/analytics")

    assert response.status_code == 200
    movements = flask_app_module.store.list_movements()
    stock = flask_app_module.store.get_all_stock()
    result = analytics.longest_in_stock(stock, movements)
    products = [(r["product"], r["variant"]) for r in result]
    assert ("Phoenix 0.8", "Royal Blue") not in products
    assert ("Mayur E60 0.8", "Design 12") in products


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
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")
    flask_app_module.store.seed_item("Mayur E60 0.8", "Design 12")

    response = client.post(
        "/api/stock-in",
        json={
            "rows": [
                {"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "10", "shop": "R1-KELTRON"},
                {"product": "Mayur E60 0.8", "variant": "Design 12", "quantity": "5", "shop": "R2-ALAM"},
            ]
        },
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert data["applied_count"] == 2
    assert data["rejected_count"] == 0
    assert flask_app_module.store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 10
    assert flask_app_module.store.get_stock("Mayur E60 0.8", "Design 12")["R2-ALAM"] == 5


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
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(bulk_entry, "apply_batch", _boom)

    response = client.post(
        "/api/stock-in",
        json={"rows": [{"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "10", "shop": "R1-KELTRON"}]},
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
    flask_app_module.store.seed_item("Phoenix 0.8", "Royal Blue")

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
                    "product": "Phoenix 0.8",
                    "variant": "Royal Blue",
                    "quantity": str(below_threshold_qty),
                    "shop": "R1-KELTRON",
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
    assert "Phoenix 0.8" in html
