"""Flask entrypoint: serves the chat UI and routes messages through
parser.py + ledger.py.

This file is intentionally thin - all the actual command parsing and stock
rules live in parser.py / ledger.py, which know nothing about Flask or HTTP.
That split is what lets a future real WhatsApp webhook replace this file
without touching the logic underneath (see README.md / spec Design Notes).
"""

import functools
import hashlib
import hmac
import json
import os
import secrets
import time

from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from pathlib import Path
from urllib.parse import urlparse
from werkzeug.middleware.proxy_fix import ProxyFix

import analytics
import bulk_entry
import ledger
import parser as msg_parser
from sheets_client import GoogleSheetsStore, InMemoryStore

load_dotenv()

app = Flask(__name__)

# This app is deployed behind Render's reverse proxy. Without ProxyFix,
# request.remote_addr sees Render's proxy IP for every visitor rather than
# the real client IP, which would make the /login and /contact per-IP
# throttles below effectively global (one burst from anyone would lock out
# everyone). x_for=1 trusts exactly one proxy hop, matching Render's setup.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)

# Whether this process is running in local debug mode - computed here (not
# just in the __main__ block below) so other startup config, like
# SESSION_COOKIE_SECURE, can key off the same flag consistently.
FLASK_DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"

# Session cookie signing key. Falls back to a random value generated at
# startup if SECRET_KEY isn't set - deliberately pilot-friendly (works
# immediately with no setup), but that means every session is invalidated
# on restart until it's set explicitly in the environment. See README.md.
_secret_key = os.environ.get("SECRET_KEY")
if not _secret_key:
    app.logger.warning(
        "SECRET_KEY env var not set - falling back to a randomly generated "
        "key for this run. Sessions (including logins) will NOT survive a "
        "restart until SECRET_KEY is set. See README.md."
    )
    _secret_key = secrets.token_hex(32)
app.secret_key = _secret_key

# The single shared password gating every internal route. Unlike
# GOOGLE_SHEET_ID (which has an in-memory fallback for local pilot use),
# there's no sensible fallback for a login gate with no password - refuse to
# start rather than silently running unprotected or with a guessable default.
APP_PASSWORD = os.environ.get("APP_PASSWORD")
if not APP_PASSWORD:
    raise SystemExit(
        "APP_PASSWORD env var is not set. The login gate has no password to "
        "check against, so refusing to start rather than serving the "
        "internal tool unprotected. Set APP_PASSWORD in your environment "
        "(see .env.example) and restart."
    )

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Secure cookies require HTTPS - true in production (Render terminates TLS
# in front of this app), but would break the login cookie when testing
# locally over plain http://localhost. Skip only in local debug mode, using
# the same FLASK_DEBUG check the rest of the app already relies on.
app.config["SESSION_COOKIE_SECURE"] = not FLASK_DEBUG
# Long-lived sessions so the accountant isn't logged out constantly - see
# spec Design Notes.
app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * 30  # 30 days

# Same lightweight, module-level in-memory per-IP throttle pattern as
# POST /contact's _contact_last_submission - maps IP -> timestamp of its
# last *failed* login attempt. Not shared across processes/workers, not
# meant to be bulletproof - fine for a low-traffic internal pilot.
LOGIN_RATE_LIMIT_SECONDS = 30
_login_last_failed_attempt: dict = {}

# Upper bound on the per-IP rate-limit dicts below (this one and
# _contact_last_submission) - each holds one entry per distinct IP ever
# seen, forever, so without a cap they'd grow unboundedly over the life of
# a long-running process. Not a real LRU, just "stop it from growing
# forever" - fine for a low-traffic internal pilot.
_MAX_RATE_LIMIT_ENTRIES = 1000


def _record_rate_limit_entry(store_dict, key, value):
    """Set store_dict[key] = value, first clearing the whole dict if it's
    grown past _MAX_RATE_LIMIT_ENTRIES. Simplest possible bound - not a real
    LRU - but enough to stop unbounded growth from distinct IPs over time."""
    if len(store_dict) >= _MAX_RATE_LIMIT_ENTRIES:
        store_dict.clear()
    store_dict[key] = value


def _password_hash(password):
    """Hash of a password value, used to tie a session to the specific
    APP_PASSWORD that was active when it was created (see
    _is_session_valid) - not for storing/comparing the submitted login
    password itself (that uses hmac.compare_digest directly against
    APP_PASSWORD, see login())."""
    return hashlib.sha256(password.encode()).hexdigest()


def _is_session_valid():
    """True only if this session was authenticated AND against the
    APP_PASSWORD value currently configured. If APP_PASSWORD has been
    rotated since this session was created (e.g. redeployed with a new env
    var value), the stored pw_hash won't match the current one, and the
    session is treated as invalid - same as never having logged in."""
    return bool(session.get("authenticated")) and session.get("pw_hash") == _password_hash(
        APP_PASSWORD
    )


def _is_safe_next_path(path):
    """A `next` redirect target must be a relative path within this app, not
    an open-redirect to an external URL - reject anything with a scheme or
    network location (e.g. "https://evil.example.com", "//evil.example.com"),
    and reject any backslash too: some browsers normalize a leading
    backslash (e.g. "/\\evil.com") into a protocol-relative "//evil.com",
    which would otherwise slip past the startswith("/")/urlparse checks
    below."""
    if not path or not path.startswith("/") or "\\" in path:
        return False
    parsed = urlparse(path)
    return not parsed.scheme and not parsed.netloc


def login_required(view=None, *, api=False):
    """Gate a view function behind a valid session (see _is_session_valid).
    Applied directly to each gated route's function (rather than a
    before_request check against a set of path strings) so gating is
    visible at the point of each route definition, and operates on the
    actually-dispatched view rather than a raw request path - a future
    route either has this decorator or it doesn't, not "did someone
    remember to add it to a set somewhere else" (see
    test_every_route_is_gated_or_explicitly_public in tests/test_app.py).

    Page routes (api=False, the default) redirect to /login?next=<path>.
    The three JSON API routes (api=True) return a 401 JSON body instead,
    since they're fetch()-called from JS (chat.html, catalog.html,
    stock_in.html) rather than full-page navigations, and a redirect body
    wouldn't be handled by the calling JS as a page navigation."""

    def decorator(f):
        @functools.wraps(f)
        def wrapped(*args, **kwargs):
            if not _is_session_valid():
                if api:
                    return jsonify(
                        {"ok": False, "error": "Not authenticated. Please log in."}
                    ), 401
                return redirect(url_for("login", next=request.path))
            return f(*args, **kwargs)

        # Marks this view as gated, for the route-completeness test to find
        # via app.view_functions - see login_required's docstring above.
        wrapped.__login_required__ = True
        return wrapped

    if view is not None:
        return decorator(view)
    return decorator

# Upper bound on the free-text variant field in /api/catalog/add, consistent
# with bulk_entry.MAX_ROWS bounding CSV row counts - guards against
# unbounded input rather than accepting arbitrarily long text.
MAX_VARIANT_LENGTH = 200

# Same "guard against unbounded input" precedent as MAX_VARIANT_LENGTH, applied
# to the public contact form's fields.
MAX_NAME_LENGTH = 100
MAX_PHONE_LENGTH = 20
MAX_REQUIREMENTS_LENGTH = 1000

# Minimum count of digit characters (after stripping spaces/dashes/parens/
# plus-signs) for a phone value to be considered plausible. Deliberately
# loose - not tied to any specific country-code format, just "looks like it
# has a real number's worth of digits in it".
MIN_PHONE_DIGITS = 7

# Best-effort, in-memory per-IP rate limit for POST /contact: maps IP address
# -> timestamp of its last accepted submission attempt. Module-level (not
# per-request) so it persists across requests within this process. This is
# intentionally simple (no external dependency, not shared across multiple
# app processes/workers) - fine for a low-traffic pilot, not meant to be
# bulletproof spam protection.
CONTACT_RATE_LIMIT_SECONDS = 30
_contact_last_submission: dict = {}

try:
    LOW_STOCK_THRESHOLD = int(
        os.environ.get("LOW_STOCK_THRESHOLD", ledger.DEFAULT_LOW_STOCK_THRESHOLD)
    )
except ValueError:
    app.logger.warning(
        "LOW_STOCK_THRESHOLD env var is not a valid number - falling back to "
        "the default (%s).",
        ledger.DEFAULT_LOW_STOCK_THRESHOLD,
    )
    LOW_STOCK_THRESHOLD = ledger.DEFAULT_LOW_STOCK_THRESHOLD


def _build_store():
    """Use the real Google Sheet if credentials are configured, otherwise fall
    back to a seeded in-memory store so the pilot can still be clicked through
    locally without setup. Real deployments should always set both env vars -
    see README.md."""
    sheet_id = os.environ.get("GOOGLE_SHEET_ID")
    credentials_path = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON_PATH")
    if sheet_id and credentials_path:
        try:
            return GoogleSheetsStore(sheet_id=sheet_id, credentials_path=credentials_path)
        except Exception as exc:
            raise SystemExit(
                "Could not connect to the Google Sheet with the configured "
                "GOOGLE_SHEET_ID / GOOGLE_SERVICE_ACCOUNT_JSON_PATH "
                f"({exc}). Double-check the setup steps in README.md - "
                "section 1 (service account + Sheet sharing) and section 2 "
                "(.env values) are the usual culprits."
            ) from exc

    app.logger.warning(
        "GOOGLE_SHEET_ID / GOOGLE_SERVICE_ACCOUNT_JSON_PATH not set - using an "
        "in-memory store for this run. Data will NOT persist. See README.md to "
        "connect a real Google Sheet."
    )
    from seed_catalog import seed

    store = InMemoryStore()
    seed(store)  # no-op bootstrap - catalog starts empty, add items via /catalog
    return store


store = _build_store()


def _load_catalogues():
    """The downloadable PDF catalogues, as listed by catalogues/build.py.
    These are marketing files, unrelated to the stock catalog in the store.
    A missing or broken manifest just hides the section on the public page."""
    try:
        path = Path(app.static_folder) / "catalogues" / "manifest.json"
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        app.logger.exception("Could not load the PDF catalogue manifest")
        return []


PDF_CATALOGUES = _load_catalogues()


def _load_shades():
    """Every shade in the catalogues, for the shade finder on the public page.
    Without the file the page simply leaves that section out."""
    try:
        path = Path(app.static_folder) / "catalogues" / "web" / "shades.json"
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        app.logger.exception("Could not load the shade list")
        return {"families": [], "shades": []}


SHADES = _load_shades()


@app.route("/")
def about():
    """Public About page - real business info, no auth required. Replaces
    the old root (the internal chat tool moved to /chat - see index() below).
    Per spec Boundaries: this route itself never touches the store; only the
    contact form's POST /contact does."""
    return render_template("about.html", catalogues=PDF_CATALOGUES, **SHADES)


# Changes when the Studio's files change, so phones never mix old and new ones.
STUDIO_VERSION = hashlib.sha256(b"".join(
    (Path(app.static_folder) / "studio" / name).read_bytes() for name in ("cabin.js", "studio.js", "cabin3d.js", "creta.glb")
)).hexdigest()[:10]


@app.route("/studio")
def car_studio():
    """Public Car Studio: try seat, roof and mat colours in a drawn cabin.
    Everything runs in the browser (static/studio/); nothing is stored here."""
    return render_template("studio.html", catalogues=PDF_CATALOGUES, shades=SHADES["shades"], version=STUDIO_VERSION)


@app.route("/view/nappa-stanley")
@app.route("/view/car-furnishing-fabrics")
@app.route("/static/catalogues/rohan-fabrics-nappa-stanley.pdf")
@app.route("/static/catalogues/rohan-fabrics-car-furnishing-fabrics.pdf")
def split_catalogue():
    """Links to the two combined catalogues, shared before each range got its own."""
    return redirect(url_for("about", _anchor="catalogues"))


@app.route("/view/<slug>")
def view_catalogue(slug):
    """Public page-by-page viewer for one PDF catalogue, made for phones: the
    pages are images that load as the visitor scrolls. Not under /catalogues,
    because robots.txt blocks everything that starts with /catalog."""
    catalogue = next((c for c in PDF_CATALOGUES if c["slug"] == slug), None)
    if catalogue is None:
        abort(404)
    return render_template("viewer.html", c=catalogue)


@app.route("/chat")
@login_required
def index():
    return render_template("chat.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Single shared-password login gate - see spec-internal-login-gate.md.
    GET (and HEAD, which Flask auto-registers alongside GET and which must
    be handled identically - a HEAD request must never fall through into
    the POST-handling/throttle-consuming logic below) renders the form, or
    redirects straight past it if already authenticated. POST checks the
    password FIRST: a correct password always succeeds regardless of any
    recent throttle state for this IP (a correct retry after one typo
    should never be blocked); only a submission that is ALSO wrong gets
    throttled, and only if a recent failure happened within the window."""
    next_path = request.args.get("next") or request.form.get("next") or ""
    if not _is_safe_next_path(next_path):
        next_path = ""

    if request.method in ("GET", "HEAD"):
        if _is_session_valid():
            return redirect(next_path or url_for("index"))
        return render_template("login.html", error=None, next=next_path)

    ip = request.remote_addr or "unknown"
    now = time.monotonic()

    submitted_password = request.form.get("password", "")
    if submitted_password and hmac.compare_digest(submitted_password, APP_PASSWORD):
        session["authenticated"] = True
        session["pw_hash"] = _password_hash(APP_PASSWORD)
        session.permanent = True
        return redirect(next_path or url_for("index"))

    last_failed = _login_last_failed_attempt.get(ip)
    if last_failed is not None and (now - last_failed) < LOGIN_RATE_LIMIT_SECONDS:
        return render_template(
            "login.html",
            error="Too many attempts. Please wait a moment and try again.",
            next=next_path,
        ), 429

    _record_rate_limit_entry(_login_last_failed_attempt, ip, now)
    return render_template(
        "login.html",
        error="Incorrect password.",
        next=next_path,
    ), 401


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("about"))


@app.route("/contact", methods=["POST"])
def contact():
    """Public contact-form submission from the About page. Requires name and
    phone (requirements optional); rejected client- and server-side if
    either required field is blank, with nothing recorded (per spec I/O
    matrix). Unlike /message's fire-and-forget store.log_movement() calls in
    ledger.py, a store.log_contact() failure here is NOT swallowed - the
    visitor must see a clear error rather than a false confirmation (per
    spec Design Notes).

    Also carries two cheap, dependency-free anti-spam checks ahead of the
    real validation: a honeypot field (bots that blindly fill every field
    trip it; real visitors never see it) and a per-IP rate limit."""
    payload = request.get_json(silent=True)
    if payload is None:
        payload = request.form
    elif not hasattr(payload, "get"):
        # A syntactically valid JSON body that isn't an object (e.g. a bare
        # array or string) has no fields to read - treat it the same as a
        # missing payload rather than raising AttributeError on .get().
        payload = {}

    name = ""
    phone = ""
    requirements = ""
    honeypot = ""
    if payload:
        raw_name = payload.get("name") if hasattr(payload, "get") else None
        raw_phone = payload.get("phone") if hasattr(payload, "get") else None
        raw_requirements = payload.get("requirements") if hasattr(payload, "get") else None
        # "website"/"company" honeypot field: styled off-screen in
        # about.html, so a real visitor never sees or fills it in.
        raw_honeypot = payload.get("website") if hasattr(payload, "get") else None
        if isinstance(raw_name, str):
            name = raw_name.strip()
        if isinstance(raw_phone, str):
            phone = raw_phone.strip()
        if isinstance(raw_requirements, str):
            requirements = raw_requirements.strip()
        if isinstance(raw_honeypot, str):
            honeypot = raw_honeypot.strip()

    if honeypot:
        # Bot filled a field real visitors never see. Respond as if it
        # succeeded (so the bot doesn't learn anything useful and adjust),
        # but never actually call store.log_contact().
        return jsonify({"ok": True, "message": "Thanks - we'll be in touch shortly."})

    ip = request.remote_addr or "unknown"
    now = time.monotonic()
    last_submission = _contact_last_submission.get(ip)
    if last_submission is not None and (now - last_submission) < CONTACT_RATE_LIMIT_SECONDS:
        return jsonify(
            {
                "ok": False,
                "error": "Please wait a moment before submitting again.",
            }
        ), 429

    if not name or not phone:
        return jsonify(
            {"ok": False, "error": "Name and phone are both required."}
        ), 400

    if len(name) > MAX_NAME_LENGTH:
        return jsonify(
            {
                "ok": False,
                "error": f"Name is too long (max {MAX_NAME_LENGTH} characters).",
            }
        ), 400
    if len(phone) > MAX_PHONE_LENGTH:
        return jsonify(
            {
                "ok": False,
                "error": f"Phone is too long (max {MAX_PHONE_LENGTH} characters).",
            }
        ), 400
    if len(requirements) > MAX_REQUIREMENTS_LENGTH:
        return jsonify(
            {
                "ok": False,
                "error": f"Requirements text is too long (max {MAX_REQUIREMENTS_LENGTH} characters).",
            }
        ), 400

    # Light phone sanity check: count digit characters only (spaces, dashes,
    # parens, and plus-signs don't count either way), without requiring any
    # specific country-code pattern - just "looks like it has a real
    # number's worth of digits".
    digit_count = sum(1 for ch in phone if ch.isdigit())
    if digit_count < MIN_PHONE_DIGITS:
        return jsonify(
            {
                "ok": False,
                "error": "Phone number doesn't look valid - please include enough digits.",
            }
        ), 400

    # Record the submission attempt against the rate limit only once we know
    # it's a genuine (non-honeypot) attempt reaching this point - so retries
    # after a validation error don't get penalized before they've even had a
    # chance to fix their input... but still count immediately before the
    # store call, so a burst of otherwise-valid requests is throttled.
    _record_rate_limit_entry(_contact_last_submission, ip, now)

    try:
        store.log_contact(name, phone, requirements)
    except Exception:
        app.logger.exception("Unexpected error handling /contact")
        return jsonify(
            {
                "ok": False,
                "error": "Sorry, we couldn't submit that just now. Please try again.",
            }
        ), 500

    return jsonify({"ok": True, "message": "Thanks - we'll be in touch shortly."})


@app.route("/robots.txt")
def robots_txt():
    """Interim mitigation while /chat and the other internal tool routes have
    no auth gate (a real password gate is a separate upcoming spec): tell
    well-behaved crawlers not to index the internal pages, while still
    allowing the public About page (`/`) to be indexed."""
    lines = [
        "User-agent: *",
        "Allow: /$",
        "Disallow: /chat",
        "Disallow: /dashboard",
        "Disallow: /catalog",
        "Disallow: /stock-in",
        "Disallow: /analytics",
        "Disallow: /api/",
    ]
    return Response("\n".join(lines) + "\n", mimetype="text/plain")


@app.route("/message", methods=["POST"])
@login_required(api=True)
def message():
    payload = request.get_json(silent=True) or request.form
    text = ""
    if payload:
        raw_text = payload.get("text") if hasattr(payload, "get") else None
        if isinstance(raw_text, str):
            text = raw_text.strip()
    try:
        command = msg_parser.parse_message(text)
        result = ledger.apply_command(command, store, threshold=LOW_STOCK_THRESHOLD)
    except Exception:
        app.logger.exception("Unexpected error handling /message")
        return jsonify(
            {
                "reply": "Sorry, something went wrong on our end. Please try again.",
                "ok": False,
            }
        ), 200
    return jsonify({"reply": result.message, "ok": result.ok})


@app.route("/dashboard")
@login_required
def dashboard():
    """Full stock balance across every catalog item, with low-stock rows
    flagged. Reuses store.get_all_stock() as-is - no stock-reading logic
    duplicated here (per spec Boundaries). Deliberately does NOT call
    store.list_low_stock(): on GoogleSheetsStore that method has a side
    effect of clearing and rewriting the whole Reorder tab, which would turn
    a plain page view into a live write on every load/refresh. The low-stock
    set is computed here in-memory from the same stock rows the table
    already renders, for the same visual flagging outcome with no extra
    Sheets writes."""
    try:
        stock = store.get_all_stock()
    except Exception:
        app.logger.exception("Unexpected error loading /dashboard")
        return render_template(
            "dashboard.html",
            store_error=True,
            empty_catalog=False,
            stock=[],
            low_stock_keys=set(),
            threshold=LOW_STOCK_THRESHOLD,
            shops=ledger.SHOPS,
        )

    low_stock_keys = {
        (row["product"], row["variant"])
        for row in stock
        if sum(row[shop] for shop in ledger.SHOPS) < LOW_STOCK_THRESHOLD
    }
    stock_sorted = sorted(stock, key=lambda row: (row["product"], row["variant"]))
    return render_template(
        "dashboard.html",
        store_error=False,
        empty_catalog=not stock,
        stock=stock_sorted,
        low_stock_keys=low_stock_keys,
        threshold=LOW_STOCK_THRESHOLD,
        shops=ledger.SHOPS,
    )


@app.route("/analytics")
@login_required
def analytics_page():
    """Three all-time ranked lists (most received / fastest selling / longest
    in stock) computed from store.list_movements() + store.get_all_stock() -
    no new storage, no stock-mutation logic touched (per spec Boundaries).
    Both store calls happen once here and are handed to analytics.py's pure
    functions, same "fetch once, pass down" pattern as apply_command() in
    ledger.py. Reuses /dashboard's error-banner pattern for a store outage.
    The three analytics.py calls are computed inside the same try block as
    the store calls - a failure anywhere in the analytics pipeline (not just
    in the store calls) should degrade to the same error-banner state rather
    than an unhandled 500."""
    try:
        movements = store.list_movements()
        stock = store.get_all_stock()
        top_received = analytics.top_received(movements)
        top_selling = analytics.top_selling(movements)
        longest_in_stock = analytics.longest_in_stock(stock, movements)
    except Exception:
        app.logger.exception("Unexpected error loading /analytics")
        return render_template(
            "analytics.html",
            store_error=True,
            top_received=[],
            top_selling=[],
            longest_in_stock=[],
        )

    return render_template(
        "analytics.html",
        store_error=False,
        top_received=top_received,
        top_selling=top_selling,
        longest_in_stock=longest_in_stock,
    )


@app.route("/catalog")
@login_required
def catalog():
    """Catalog list + "Add Item" form. Catalog membership is whatever rows
    exist in the store right now (per spec Boundaries: "Catalog/variant
    validity read from the store at call time, never hardcoded") - there is
    no pre-seeded list to fall back on."""
    try:
        items = store.get_all_stock()
    except Exception:
        app.logger.exception("Unexpected error loading /catalog")
        return render_template(
            "catalog.html",
            store_error=True,
            empty_catalog=False,
            items=[],
            products=ledger.PRODUCTS,
            shops=ledger.SHOPS,
        )

    items_sorted = sorted(items, key=lambda row: (row["product"], row["variant"]))
    return render_template(
        "catalog.html",
        store_error=False,
        empty_catalog=not items,
        items=items_sorted,
        products=ledger.PRODUCTS,
        shops=ledger.SHOPS,
    )


@app.route("/api/catalog/add", methods=["POST"])
@login_required(api=True)
def api_catalog_add():
    """Add one (product, variant) pair to the catalog at 0 stock across all
    shops. `product` must be one of the 5 known names; `variant` is free
    text (not all products have "colours" - e.g. BUS Print has "designs").
    Duplicates ((product, variant) already exists) are rejected with no
    change - this pass is add-only, per spec Boundaries: "Never: Renaming/
    editing existing items"."""
    payload = request.get_json(silent=True) or request.form
    product = ""
    variant = ""
    if payload:
        raw_product = payload.get("product") if hasattr(payload, "get") else None
        raw_variant = payload.get("variant") if hasattr(payload, "get") else None
        if isinstance(raw_product, str):
            product = raw_product.strip()
        if isinstance(raw_variant, str):
            variant = raw_variant.strip()

    # Case-insensitive product match, consistent with resolve_item() elsewhere
    # in the app - normalize to the canonical stored casing before touching
    # the store, so "phoenix 0.8" and "Phoenix 0.8" behave identically.
    _product_lookup = {p.lower(): p for p in ledger.PRODUCTS}
    canonical_product = _product_lookup.get(product.lower())
    if canonical_product is None:
        return jsonify(
            {
                "ok": False,
                "error": f"Unknown product. Choose one of: {', '.join(ledger.PRODUCTS)}.",
            }
        ), 400
    product = canonical_product

    if not variant:
        return jsonify({"ok": False, "error": "Variant is required."}), 400
    if len(variant) > MAX_VARIANT_LENGTH:
        return jsonify(
            {
                "ok": False,
                "error": f"Variant text is too long (max {MAX_VARIANT_LENGTH} characters).",
            }
        ), 400

    try:
        created = store.seed_item(product, variant)
    except Exception:
        app.logger.exception("Unexpected error handling /api/catalog/add")
        return jsonify(
            {
                "ok": False,
                "error": "Sorry, something went wrong adding that item. Please try again.",
            }
        ), 500

    if not created:
        # Name the *existing* variant's actual stored casing in the message
        # (duplicate detection itself is case-insensitive - see
        # sheets_client.py's seed_item), rather than echoing back whatever
        # casing the submitter just typed.
        existing_variant = variant
        try:
            for item in store.get_all_stock():
                if item["product"] == product and item["variant"].strip().lower() == variant.strip().lower():
                    existing_variant = item["variant"]
                    break
        except Exception:
            pass
        return jsonify(
            {
                "ok": False,
                "error": f'"{product} — {existing_variant}" already exists in the catalog.',
            }
        ), 400

    return jsonify({"ok": True, "product": product, "variant": variant, "shops": ledger.SHOPS})


@app.route("/stock-in")
@login_required
def stock_in():
    return render_template("stock_in.html", shops=ledger.SHOPS)


@app.route("/api/stock-in", methods=["POST"])
@login_required(api=True)
def api_stock_in():
    """Accepts either a CSV file upload (field "csv_file") or a JSON body of
    `{"rows": [...]}`, applies the batch via bulk_entry.apply_batch, and
    returns a per-row applied/rejected summary. A malformed CSV is rejected
    before any row is applied (bulk_entry.parse_csv never returns a partial
    row list)."""
    uploaded = request.files.get("csv_file")
    if uploaded and uploaded.filename:
        rows, error = bulk_entry.parse_csv(uploaded)
        if error:
            return jsonify({"ok": False, "error": error, "results": []}), 400
    else:
        payload = request.get_json(silent=True) or {}
        rows = payload.get("rows") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or not rows:
            return jsonify({"ok": False, "error": "No rows submitted.", "results": []}), 400

    try:
        results = bulk_entry.apply_batch(rows, store, threshold=LOW_STOCK_THRESHOLD)
    except Exception:
        app.logger.exception("Unexpected error handling /api/stock-in")
        return jsonify(
            {
                "ok": False,
                "error": "Sorry, something went wrong applying the batch. Please try again.",
                "results": [],
            }
        ), 500

    applied_count = sum(1 for r in results if r.ok)
    rejected_count = len(results) - applied_count
    return jsonify(
        {
            "ok": True,
            "applied_count": applied_count,
            "rejected_count": rejected_count,
            "results": [
                {"index": r.index, "ok": r.ok, "message": r.message, "row": r.row}
                for r in results
            ],
        }
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=FLASK_DEBUG, port=port)
