import io
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# app.py refuses to start without APP_PASSWORD set (the login gate has
# nothing to check against otherwise) - must be set before `import app`
# below. Tests reference this exact value via TEST_APP_PASSWORD.
TEST_APP_PASSWORD = "test-password-for-pytest"
os.environ.setdefault("APP_PASSWORD", TEST_APP_PASSWORD)

import pytest

import analytics
import app as flask_app_module
import bulk_entry
import ledger
from seed_catalog import seed
from sheets_client import InMemoryStore


def _reset_store_and_rate_limits():
    store = InMemoryStore()
    seed(store)
    flask_app_module.store = store
    flask_app_module.app.config.update(TESTING=True)
    # Reset the module-level per-IP rate limiters between tests - otherwise
    # two tests that both hit the same throttled endpoint (the test client
    # always uses the same remote_addr) would have the second one
    # spuriously throttled if run within the rate-limit window of each
    # other.
    flask_app_module._contact_last_submission.clear()
    flask_app_module._login_last_failed_attempt.clear()
    return store


@pytest.fixture
def client():
    """Flask test client wired to a fresh, empty InMemoryStore, never a real
    Google Sheet - keeps this test offline like test_parser/test_ledger. The
    real catalog starts empty; tests seed only the specific items they need.

    Pre-authenticated (session set directly, bypassing the actual /login
    POST) so existing tests that exercise the gated routes' own behavior
    don't have to additionally deal with the login gate - the gate itself is
    covered separately via `anon_client` below."""
    _reset_store_and_rate_limits()
    with flask_app_module.app.test_client() as test_client:
        with test_client.session_transaction() as sess:
            sess["authenticated"] = True
            sess["pw_hash"] = flask_app_module._password_hash(TEST_APP_PASSWORD)
        yield test_client


@pytest.fixture
def anon_client():
    """Same as `client`, but with no session set - for exercising the login
    gate itself (redirects when unauthenticated, /login, /logout, and
    confirming the public routes stay reachable with no session)."""
    _reset_store_and_rate_limits()
    with flask_app_module.app.test_client() as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# GET / (public About page) and GET /chat (moved chat UI)
# ---------------------------------------------------------------------------


def test_root_renders_about_page_with_no_auth(anon_client):
    response = anon_client.get("/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Rohan Fabrics Pvt. Ltd." in html
    assert "1989" in html
    assert "2209/65, Abdul Aziz Road" in html
    assert "18/7-8, Basement, Keltron Chamber" in html
    assert "9899316016" in html
    assert "Login" in html
    assert 'href="/login"' in html


def test_root_does_not_render_chat_ui(anon_client):
    """/ must show the About page, not the old chat UI that used to live
    here - a regression here would mean the route swap didn't happen."""
    response = anon_client.get("/")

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


def test_contact_happy_path_records_lead_and_confirms(anon_client):
    response = anon_client.post(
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


def test_contact_requirements_optional(anon_client):
    response = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9999999999"},
    )

    assert response.status_code == 200
    assert response.get_json()["ok"] is True
    assert flask_app_module.store.list_contacts()[0]["requirements"] == ""


def test_contact_missing_name_rejected_with_nothing_recorded(anon_client):
    response = anon_client.post(
        "/contact",
        json={"name": "", "phone": "9999999999"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert data["error"]
    assert flask_app_module.store.list_contacts() == []


def test_contact_missing_phone_rejected_with_nothing_recorded(anon_client):
    response = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": ""},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_missing_both_fields_rejected(anon_client):
    response = anon_client.post("/contact", json={})

    assert response.status_code == 400
    assert response.get_json()["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_store_unreachable_returns_clear_error_not_blank_page(anon_client, monkeypatch):
    """Per spec I/O matrix: if store.log_contact raises, the visitor sees a
    clear error, not a blank/broken page - this must NOT be fire-and-forget
    like the stock movement log."""

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated store outage")

    monkeypatch.setattr(flask_app_module.store, "log_contact", _boom)

    response = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9999999999"},
    )

    assert response.status_code == 500
    data = response.get_json()
    assert data["ok"] is False
    assert data["error"]


def test_contact_whitespace_only_name_treated_as_blank(anon_client):
    """Whitespace-only input must be caught by the server's .strip() logic,
    not just literal empty-string input."""
    response = anon_client.post(
        "/contact",
        json={"name": "   ", "phone": "9999999999"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_whitespace_only_phone_treated_as_blank(anon_client):
    response = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "   "},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_malformed_json_array_body_returns_400_not_crash(anon_client):
    """A syntactically valid JSON body that isn't an object (e.g. a bare
    array) has no fields to read via .get() - must be handled gracefully as
    a 400, not raise an unhandled AttributeError."""
    response = anon_client.post(
        "/contact",
        data="[1, 2, 3]",
        content_type="application/json",
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_non_json_content_type_body_returns_400_not_crash(anon_client):
    """A body that isn't valid JSON and isn't form-encoded either must still
    be handled gracefully."""
    response = anon_client.post(
        "/contact",
        data="not even json",
        content_type="text/plain",
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False


def test_contact_honeypot_filled_silently_ignored(anon_client):
    """A bot that fills the hidden 'website' honeypot field gets a
    success-looking response, but nothing is actually recorded."""
    response = anon_client.post(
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


def test_contact_rate_limit_rejects_rapid_resubmission_from_same_ip(anon_client):
    first = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9999999999"},
    )
    assert first.status_code == 200
    assert first.get_json()["ok"] is True

    second = anon_client.post(
        "/contact",
        json={"name": "Suresh Kumar", "phone": "8888888888"},
    )

    assert second.status_code == 429
    data = second.get_json()
    assert data["ok"] is False
    assert data["error"]
    # only the first submission was recorded
    assert len(flask_app_module.store.list_contacts()) == 1


def test_contact_name_too_long_rejected(anon_client):
    response = anon_client.post(
        "/contact",
        json={"name": "x" * (flask_app_module.MAX_NAME_LENGTH + 1), "phone": "9999999999"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_phone_too_long_rejected(anon_client):
    response = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9" * (flask_app_module.MAX_PHONE_LENGTH + 1)},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_requirements_too_long_rejected(anon_client):
    response = anon_client.post(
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


def test_contact_phone_without_enough_digits_rejected(anon_client):
    response = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "12-34"},
    )

    assert response.status_code == 400
    data = response.get_json()
    assert data["ok"] is False
    assert flask_app_module.store.list_contacts() == []


def test_contact_phone_with_formatting_characters_but_enough_digits_accepted(anon_client):
    """Phone check should be lenient about format - spaces/dashes/parens/plus
    shouldn't count against the digit total, and a well-formed number should
    still be accepted."""
    response = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "+91 (98) 993-16016"},
    )

    assert response.status_code == 200
    assert response.get_json()["ok"] is True


# ---------------------------------------------------------------------------
# GET /robots.txt
# ---------------------------------------------------------------------------


def test_robots_txt_disallows_internal_routes_but_allows_root(anon_client):
    response = anon_client.get("/robots.txt")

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


def test_about_page_has_no_noindex_meta_tag(anon_client):
    response = anon_client.get("/")
    html = response.get_data(as_text=True)
    assert "noindex" not in html


def test_about_page_catalogue_downloads_work_with_no_auth(anon_client):
    """Every PDF catalogue is linked from the public page and downloadable
    without a login, and its cover image exists."""
    html = anon_client.get("/").get_data(as_text=True)
    assert flask_app_module.PDF_CATALOGUES
    for catalogue in flask_app_module.PDF_CATALOGUES:
        pdf_path = f"/static/catalogues/{catalogue['file']}"
        assert f'href="{pdf_path}" download' in html
        pdf = anon_client.get(pdf_path)
        assert pdf.status_code == 200
        assert pdf.content_type == "application/pdf"
        assert pdf.data.startswith(b"%PDF-")
        assert anon_client.get(f"/static/catalogues/{catalogue['cover']}").status_code == 200


def test_catalogue_viewer_shows_every_page_with_no_auth(anon_client):
    home = anon_client.get("/").get_data(as_text=True)
    for catalogue in flask_app_module.PDF_CATALOGUES:
        path = f"/view/{catalogue['slug']}"
        assert f'href="{path}"' in home
        response = anon_client.get(path)
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert f'/static/catalogues/{catalogue["file"]}" download' in html
        for number in range(1, catalogue["pages"] + 1):
            page = f"/static/catalogues/pages/{catalogue['slug']}/{number:02d}.webp"
            assert page in html
            assert anon_client.get(page).status_code == 200


def test_shade_finder_links_each_shade_to_a_real_catalogue_page(anon_client):
    pages = {c["slug"]: c["pages"] for c in flask_app_module.PDF_CATALOGUES}
    shades = flask_app_module.SHADES["shades"]
    html = anon_client.get("/").get_data(as_text=True)
    assert shades
    for shade in shades:
        assert 1 < shade["page"] < pages[shade["slug"]]
        assert f'/view/{shade["slug"]}#page-{shade["page"]}' in html
        assert anon_client.get(f"/static/catalogues/web/shades/{shade['file']}").status_code == 200


def test_about_page_renders_without_shades(anon_client, monkeypatch):
    monkeypatch.setattr(flask_app_module, "SHADES", {"families": [], "shades": []})
    response = anon_client.get("/")
    assert response.status_code == 200
    assert "Find your shade" not in response.get_data(as_text=True)


def test_car_studio_opens_with_no_auth_and_sits_next_to_login(anon_client):
    for page in ("/", "/studio"):
        response = anon_client.get(page)
        assert response.status_code == 200
        nav = re.search(r"<nav.*?</nav>", response.get_data(as_text=True), re.S).group()
        assert re.findall(r">([^<>]+)</a>", nav)[-2:] == ["Car Studio", "Login"]


def test_car_studio_has_a_cabin_for_every_car(anon_client):
    page = anon_client.get("/studio").get_data(as_text=True)
    for script in ("cabin.js", "studio.js"):
        assert f"studio/{script}" in page
        assert anon_client.get(f"/static/studio/{script}").status_code == 200
    cars = anon_client.get("/static/studio/studio.js").get_data(as_text=True).split("const COLOURS")[0]
    drawn = dict(re.findall(r'(\w+): "(\w+)"', anon_client.get("/static/studio/cabin.js").get_data(as_text=True).split("const W")[0]))
    bodies = re.findall(r'\["[^"]+", "(\w+)", "[^"]+"\]', cars)
    assert len(bodies) == 12
    seams = anon_client.get("/static/studio/cabins/cabins.json").get_json()
    for body in set(bodies):
        photo = drawn[body]
        assert photo in seams
        for name in (f"{photo}.webp", f"{photo}-mask.webp"):
            assert anon_client.get(f"/static/studio/cabins/{name}").status_code == 200


def test_car_studio_lists_every_fabric_with_its_photo(anon_client):
    page = anon_client.get("/studio").get_data(as_text=True)
    fabrics = json.loads(re.search(r'id="fabrics"[^>]*>(.*?)</script>', page, re.S).group(1))
    assert len(fabrics) == len(flask_app_module.SHADES["shades"]) > 150
    ids = {f"{f['range']}/{f['code']}" for f in fabrics}
    assert len(ids) == len(fabrics)
    for f in fabrics:
        assert re.fullmatch(r"#[0-9a-f]{6}", f["hex"])
        for folder in ("tiles", "shades"):
            assert (Path(flask_app_module.app.static_folder) / "catalogues" / "web" / folder / f["file"]).is_file()
    # The ready themes must name fabrics that still exist.
    themes = anon_client.get("/static/studio/studio.js").get_data(as_text=True).split("const PRESETS")[1].split("const DEFAULT")[0]
    used = re.findall(r'(?:seat|side|roof|floor): "([^"]+)"', themes)
    assert len(used) == 16 and set(used) <= ids


def test_car_studio_3d_files_are_there_and_versioned(anon_client):
    page = anon_client.get("/studio").get_data(as_text=True)
    assert re.search(r"cabin3d\.js\?v=[0-9a-f]{10}", page)
    models = anon_client.get("/static/studio/studio.js").get_data(as_text=True).split("const MODELS_3D")[1].split(";")[0]
    for model in re.findall(r'"(\w+\.glb)"', models):
        assert anon_client.get(f"/static/studio/{model}").data[:4] == b"glTF"
    for name in ("cabin3d.js", "grain.webp"):
        assert anon_client.get(f"/static/studio/{name}").status_code == 200


@pytest.mark.parametrize("path", ["/view/nappa-stanley", "/static/catalogues/rohan-fabrics-car-furnishing-fabrics.pdf"])
def test_links_to_the_old_combined_catalogues_still_lead_somewhere(anon_client, path):
    response = anon_client.get(path)
    assert response.status_code == 302 and response.headers["Location"].endswith("/#catalogues")


def test_every_catalogue_except_the_full_range_has_one_range(anon_client):
    for c in flask_app_module.PDF_CATALOGUES:
        assert c["slug"] == "full-range" or len(c["sections"]) == 1


def test_catalogue_viewer_unknown_slug_is_404(anon_client):
    assert anon_client.get("/view/no-such-catalogue").status_code == 404


def test_about_page_renders_without_catalogues(anon_client, monkeypatch):
    monkeypatch.setattr(flask_app_module, "PDF_CATALOGUES", [])
    response = anon_client.get("/")
    assert response.status_code == 200
    assert "Our catalogues" not in response.get_data(as_text=True)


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


# ---------------------------------------------------------------------------
# Login gate: /login, /logout, and the before_request check that guards
# every internal route - see spec-internal-login-gate.md
# ---------------------------------------------------------------------------

GATED_PAGE_ROUTES = ["/chat", "/dashboard", "/catalog", "/stock-in", "/analytics"]


@pytest.mark.parametrize("path", GATED_PAGE_ROUTES)
def test_unauthenticated_get_to_gated_page_route_redirects_to_login(anon_client, path):
    response = anon_client.get(path)

    assert response.status_code in (301, 302, 303, 307, 308)
    location = response.headers["Location"]
    assert location.startswith("/login")
    assert f"next={path}" in location or f"next=%2F{path.lstrip('/')}" in location


@pytest.mark.parametrize(
    "path,json_body",
    [
        ("/message", {"text": "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"}),
        ("/api/catalog/add", {"product": "Phoenix 0.8", "variant": "Royal Blue"}),
        ("/api/stock-in", {"rows": [{"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "1", "shop": "R1-KELTRON"}]}),
    ],
)
def test_unauthenticated_post_to_gated_json_api_returns_401_not_redirect(anon_client, path, json_body):
    """These 3 endpoints are fetch()-called from JS (chat.html, catalog.html,
    stock_in.html), not full-page navigations - a redirect response body
    wouldn't be handled by the calling JS as a page navigation, so they must
    reject with a JSON 401 instead."""
    response = anon_client.post(path, json=json_body)

    assert response.status_code == 401
    data = response.get_json()
    assert data["ok"] is False
    assert data["error"]


def test_get_login_renders_password_form(anon_client):
    response = anon_client.get("/login")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'type="password"' in html
    assert "<form" in html


def test_login_correct_password_sets_session_and_redirects_to_chat_by_default(anon_client):
    response = anon_client.post(
        "/login",
        data={"password": TEST_APP_PASSWORD},
    )

    assert response.status_code in (301, 302, 303, 307, 308)
    assert response.headers["Location"] == "/chat"

    # session now grants access to a previously-gated route
    follow_up = anon_client.get("/dashboard")
    assert follow_up.status_code == 200


def test_login_correct_password_redirects_to_next_page_when_present(anon_client):
    response = anon_client.post(
        "/login",
        data={"password": TEST_APP_PASSWORD, "next": "/dashboard"},
    )

    assert response.status_code in (301, 302, 303, 307, 308)
    assert response.headers["Location"] == "/dashboard"


def test_login_next_pointing_to_external_url_is_rejected_defaults_to_chat(anon_client):
    """`next` must be validated as a relative in-app path - an external URL
    would otherwise be an open redirect."""
    response = anon_client.post(
        "/login",
        data={"password": TEST_APP_PASSWORD, "next": "https://evil.example.com/steal"},
    )

    assert response.status_code in (301, 302, 303, 307, 308)
    assert response.headers["Location"] == "/chat"


def test_login_next_pointing_to_protocol_relative_url_is_rejected(anon_client):
    """A protocol-relative "//evil.example.com" URL must also be rejected -
    browsers treat it as external despite the missing scheme."""
    response = anon_client.post(
        "/login",
        data={"password": TEST_APP_PASSWORD, "next": "//evil.example.com"},
    )

    assert response.status_code in (301, 302, 303, 307, 308)
    assert response.headers["Location"] == "/chat"


def test_login_wrong_password_rejected_with_clear_error_and_no_session(anon_client):
    response = anon_client.post(
        "/login",
        data={"password": "definitely-wrong"},
    )

    assert response.status_code == 401
    html = response.get_data(as_text=True)
    assert "ncorrect password" in html

    # no session was set - a gated route still redirects
    follow_up = anon_client.get("/dashboard")
    assert follow_up.status_code in (301, 302, 303, 307, 308)
    assert follow_up.headers["Location"].startswith("/login")


def test_login_repeated_wrong_attempts_from_same_ip_throttled(anon_client):
    first = anon_client.post("/login", data={"password": "wrong-one"})
    assert first.status_code == 401

    second = anon_client.post("/login", data={"password": "wrong-two"})

    assert second.status_code == 429
    html = second.get_data(as_text=True)
    assert "try again" in html.lower() or "too many" in html.lower()


def test_logout_clears_session_and_subsequent_access_redirects_to_login(client):
    """`client` starts pre-authenticated - confirm /logout actually revokes
    that access rather than just redirecting once and leaving the session
    intact."""
    still_in = client.get("/dashboard")
    assert still_in.status_code == 200

    logout_response = client.post("/logout")
    assert logout_response.status_code in (301, 302, 303, 307, 308)
    assert logout_response.headers["Location"] in ("/", "http://localhost/")

    after_logout = client.get("/dashboard")
    assert after_logout.status_code in (301, 302, 303, 307, 308)
    assert after_logout.headers["Location"].startswith("/login")


def test_logout_get_is_rejected_not_allowed(client):
    """/logout is a state-changing action - it must not be reachable via a
    plain GET (which could be triggered by a third-party page/link), only
    POST."""
    response = client.get("/logout")

    assert response.status_code == 405

    # session must still be intact - GET must not have logged anything out
    still_in = client.get("/dashboard")
    assert still_in.status_code == 200


def test_public_routes_remain_reachable_with_no_session_throughout(anon_client):
    """Sanity sweep across the whole login-gate feature: /, /contact,
    /robots.txt must never be gated, regardless of anything else in this
    file."""
    assert anon_client.get("/").status_code == 200
    assert anon_client.get("/robots.txt").status_code == 200
    contact_response = anon_client.post(
        "/contact",
        json={"name": "Ramesh Kumar", "phone": "9999999999"},
    )
    assert contact_response.status_code == 200


# ---------------------------------------------------------------------------
# Login gate hardening: route-completeness, session invalidation on password
# rotation, Secure cookie, throttle-vs-correct-password ordering, backslash
# open-redirect, already-authenticated /login redirect, HEAD handling.
# ---------------------------------------------------------------------------

KNOWN_PUBLIC_PATHS = {
    "/", "/studio", "/view/<slug>", "/contact", "/robots.txt", "/login", "/logout",
    # Old links to the two combined catalogues; they only redirect to "/".
    "/view/nappa-stanley", "/view/car-furnishing-fabrics",
    "/static/catalogues/rohan-fabrics-nappa-stanley.pdf", "/static/catalogues/rohan-fabrics-car-furnishing-fabrics.pdf",
}


def test_every_route_is_login_gated_or_explicitly_public():
    """Walk every registered route and assert it's either wrapped by the
    login_required decorator (see app.py) or explicitly listed as public
    here. This is the safety net for the fail-safe this refactor is meant
    to provide: a future route that's neither decorated nor added to
    KNOWN_PUBLIC_PATHS fails this test loudly, rather than silently serving
    unprotected - the exact "someone forgot to gate it" scenario a
    before_request-with-a-path-set approach was vulnerable to."""
    ungated_and_not_public = []
    for rule in flask_app_module.app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        view_func = flask_app_module.app.view_functions[rule.endpoint]
        if getattr(view_func, "__login_required__", False):
            continue
        if rule.rule in KNOWN_PUBLIC_PATHS:
            continue
        ungated_and_not_public.append(rule.rule)

    assert ungated_and_not_public == [], (
        f"Route(s) neither login-gated nor explicitly public: "
        f"{ungated_and_not_public}"
    )


def test_session_invalidated_when_app_password_changes(client, monkeypatch):
    """A session established under one APP_PASSWORD value must stop working
    once APP_PASSWORD is rotated (e.g. a redeploy with a new password) -
    even though the session cookie itself is still validly signed."""
    still_in = client.get("/dashboard")
    assert still_in.status_code == 200

    monkeypatch.setattr(flask_app_module, "APP_PASSWORD", "a-brand-new-rotated-password")

    after_rotation = client.get("/dashboard")
    assert after_rotation.status_code in (301, 302, 303, 307, 308)
    assert after_rotation.headers["Location"].startswith("/login")


def test_session_cookie_secure_flag_set_when_not_in_debug_mode():
    """SESSION_COOKIE_SECURE must be True outside of local debug mode, so
    production (Render, HTTPS) gets a Secure cookie."""
    assert flask_app_module.FLASK_DEBUG is False
    assert flask_app_module.app.config["SESSION_COOKIE_SECURE"] is True


def test_login_correct_password_after_one_typo_within_throttle_window_succeeds(anon_client):
    """A user who mistypes once and immediately retries with the correct
    password must succeed - the throttle must never block a submission that
    is itself correct, regardless of a very recent failure from the same
    IP."""
    typo = anon_client.post("/login", data={"password": "wrong-password"})
    assert typo.status_code == 401

    retry = anon_client.post("/login", data={"password": TEST_APP_PASSWORD})

    assert retry.status_code in (301, 302, 303, 307, 308)
    assert retry.headers["Location"] == "/chat"

    follow_up = anon_client.get("/dashboard")
    assert follow_up.status_code == 200


def test_login_next_with_backslash_is_rejected(anon_client):
    """A `next` value containing a backslash (e.g. "/\\evil.com") must be
    rejected even though it starts with "/" and urlparse sees no scheme or
    netloc - some browsers normalize a leading backslash into a
    protocol-relative "//evil.com", which would be an open redirect."""
    response = anon_client.post(
        "/login",
        data={"password": TEST_APP_PASSWORD, "next": "/\\evil.com"},
    )

    assert response.status_code in (301, 302, 303, 307, 308)
    assert response.headers["Location"] == "/chat"


def test_get_login_already_authenticated_redirects_to_chat(client):
    """A user who is already logged in and re-visits GET /login shouldn't
    see the password form again - they should be sent straight to /chat."""
    response = client.get("/login")

    assert response.status_code in (301, 302, 303, 307, 308)
    assert response.headers["Location"] == "/chat"


def test_get_login_already_authenticated_redirects_to_next_when_present(client):
    response = client.get("/login?next=/dashboard")

    assert response.status_code in (301, 302, 303, 307, 308)
    assert response.headers["Location"] == "/dashboard"


def test_head_login_treated_same_as_get_not_as_post(anon_client):
    """A HEAD request to /login must be handled like GET (render/redirect),
    never fall through to the POST-handling/throttle-consuming logic - and
    it must not itself consume/trip the login throttle."""
    response = anon_client.head("/login")

    assert response.status_code == 200

    # A HEAD request must not have registered as a failed attempt - a
    # genuine wrong-password POST right after should get the normal 401,
    # not an immediate 429 from a throttle the HEAD request shouldn't have
    # touched.
    wrong = anon_client.post("/login", data={"password": "wrong-password"})
    assert wrong.status_code == 401


def test_rate_limit_dicts_are_bounded():
    """Both the /login and /contact per-IP rate-limit dicts must be capped -
    simulate them growing past the bound and confirm the helper clears
    rather than growing unboundedly."""
    store_dict = {}
    for i in range(flask_app_module._MAX_RATE_LIMIT_ENTRIES):
        flask_app_module._record_rate_limit_entry(store_dict, f"ip-{i}", i)
    assert len(store_dict) == flask_app_module._MAX_RATE_LIMIT_ENTRIES

    # one more entry once at the bound triggers a clear-and-set, not
    # unbounded growth
    flask_app_module._record_rate_limit_entry(store_dict, "ip-new", 999)
    assert len(store_dict) == 1
    assert store_dict == {"ip-new": 999}
