"""Flask entrypoint: serves the chat UI and routes messages through
parser.py + ledger.py.

This file is intentionally thin - all the actual command parsing and stock
rules live in parser.py / ledger.py, which know nothing about Flask or HTTP.
That split is what lets a future real WhatsApp webhook replace this file
without touching the logic underneath (see README.md / spec Design Notes).
"""

import os

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

import bulk_entry
import ledger
import parser as msg_parser
from sheets_client import GoogleSheetsStore, InMemoryStore

load_dotenv()

app = Flask(__name__)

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
    seed(store)
    return store


store = _build_store()


@app.route("/")
def index():
    return render_template("chat.html")


@app.route("/message", methods=["POST"])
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
        )

    low_stock_keys = {
        (row["product"], row["colour"])
        for row in stock
        if (row["Shop A"] + row["Shop B"]) < LOW_STOCK_THRESHOLD
    }
    stock_sorted = sorted(stock, key=lambda row: (row["product"], row["colour"]))
    return render_template(
        "dashboard.html",
        store_error=False,
        empty_catalog=not stock,
        stock=stock_sorted,
        low_stock_keys=low_stock_keys,
        threshold=LOW_STOCK_THRESHOLD,
    )


@app.route("/stock-in")
def stock_in():
    return render_template("stock_in.html")


@app.route("/api/stock-in", methods=["POST"])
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
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=debug, port=port)
